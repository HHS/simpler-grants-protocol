"""Schema extensions: the ``schema(...)`` factory and its building blocks.

Authors build each schema extension with the overloaded ``schema(...)`` factory,
which returns a discriminated ``SchemaWithTransforms`` or ``SchemaOnly``. The
overloads enforce, statically: mappings XOR hand-written transforms, a source when
transforms are present, and no ``to_common`` on schema-only entries. Registry
membership, custom-field consistency, and mapping output keys are validated when the
extension is built, aggregated into one error.

``CustomField[V]`` is the single source of truth for a custom field: ``field_type``
and the inspectable value type are derived from ``V``, so they cannot drift from the
typed declaration. The common models are generics over their custom-fields container
(``OpportunityBase[OpportunityFields]``), so consumers get concrete, non-optional types.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import (
    Any,
    Callable,
    Generic,
    Optional,
    TypeGuard,
    TypeVar,
    cast,
    get_args,
    get_origin,
    overload,
)

from pydantic import (
    AliasGenerator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
)
from pydantic.alias_generators import to_camel

from ..schemas.pydantic._contract import NonNullOptionals
from ..schemas.pydantic.fields.custom import CustomField, CustomFieldType
from ..schemas.pydantic.models import AwdRecipientIndividual, OpportunityBase
from .specs import PluginCustomFieldSpec
from .transforms import build_transforms
from .types import TransformError, TransformResult

__all__ = [
    "EXTENSIBLE_SCHEMA_MAP",
    "CustomField",
    "CustomFieldSet",
    "PluginDefinitionError",
    "SchemaOnly",
    "SchemaWithTransforms",
    "TransformOnlySchema",
    "resolve_custom_field_specs",
    "schema",
    "transform_schema",
    "validate_into",
]

TSource = TypeVar("TSource", bound=BaseModel)
TCommon = TypeVar("TCommon", bound=BaseModel)
T = TypeVar("T", bound=BaseModel)


class _CamelModel(BaseModel):
    """Base model that is camelCase on the wire and snake_case in code.

    Authors and consumers use snake_case field names (``field_type``); JSON I/O uses
    camelCase (``fieldType``). Construction by field name type-checks and validation
    accepts either casing.
    """

    model_config = ConfigDict(
        alias_generator=AliasGenerator(
            validation_alias=to_camel,
            serialization_alias=to_camel,
        ),
        populate_by_name=True,
    )


class CustomFieldSet(NonNullOptionals, _CamelModel):
    """Base class an author subclasses to declare a schema's custom fields.

    Each field is declared as ``Optional[CustomField[V]] = Field(default=None,
    description=...)``. ``CustomField[V]`` is the single source of truth: its value
    type ``V`` is the anchor from which ``field_type`` and the inspectable value type
    are derived, so they cannot drift.

    Entries the set does not declare are kept in ``model_extra`` under their exact
    wire key and validated as a base ``CustomField``, so each must carry its own
    ``name``, ``fieldType`` and ``value``. A declared entry may be omitted, and a
    ``null`` one reads as omitted; an entry's own ``value`` may still be ``null``.
    """

    model_config = ConfigDict(extra="allow")

    __pydantic_extra__: dict[str, CustomField] = Field(init=False)


# The extensible-schema registry: the closed set of models a plugin may extend,
# mapped to their generic base model. Add an entry when a new model gains
# custom-field support. Award custom fields live on the individual recipient, so
# the recipient (not AwardBase) is the registered award extension point.
EXTENSIBLE_SCHEMA_MAP: dict[str, type[BaseModel]] = {
    "Opportunity": OpportunityBase,
    "AwdRecipientIndividual": AwdRecipientIndividual,
}
_BASE_TO_NAME: dict[type[BaseModel], str] = {
    v: k for k, v in EXTENSIBLE_SCHEMA_MAP.items()
}


class PluginDefinitionError(Exception):
    """Raised at definition (import) time, listing every problem at once."""

    def __init__(self, cls_name: str, errors: list[str]) -> None:
        self.errors = errors
        body = "\n".join(f"  - {e}" for e in errors)
        super().__init__(f"{cls_name} is not a valid plugin definition:\n{body}")


def _is_model_class(obj: Any) -> TypeGuard[type[BaseModel]]:
    return isinstance(obj, type) and issubclass(obj, BaseModel)


def _infer_field_type(value_type: Any) -> Optional[CustomFieldType]:
    """Derive the JSON-schema ``field_type`` tag from a ``CustomField[V]`` value type.

    Returns ``None`` for value types that do not map to a ``CustomFieldType``.
    """
    origin = get_origin(value_type)
    if value_type is bool:  # before int: bool is a subclass of int
        return CustomFieldType.BOOLEAN
    if value_type is int:
        return CustomFieldType.INTEGER
    if value_type is float:
        return CustomFieldType.NUMBER
    if value_type is str:
        return CustomFieldType.STRING
    if isinstance(value_type, type) and issubclass(value_type, BaseModel):
        return CustomFieldType.OBJECT
    if value_type is dict or origin is dict:
        return CustomFieldType.OBJECT
    if value_type is list or origin is list:
        return CustomFieldType.ARRAY
    return None


def _value_type(annotation: Any) -> Any:
    """Pull ``V`` out of an ``Optional[CustomField[V]]`` annotation.

    ``CustomField[V]`` is a parameterized Pydantic generic (a concrete subclass), so
    its argument lives in ``__pydantic_generic_metadata__`` rather than via
    ``get_origin``/``get_args``.
    """
    candidates = get_args(annotation) or (annotation,)
    for cand in candidates:
        meta = getattr(cand, "__pydantic_generic_metadata__", None)
        if meta and meta.get("origin") is CustomField:
            args = meta.get("args", ())
            return args[0] if args else None
        if get_origin(cand) is CustomField:  # non-concrete fallback
            args = get_args(cand)
            return args[0] if args else None
    return None


def _check_custom_fields(container: type[BaseModel]) -> list[str]:
    """Ensure each custom field's value type ``V`` maps to a known ``field_type``.

    Nothing is reconciled: ``field_type`` and the inspectable value type are derived
    from ``CustomField[V]``, so the only failure is a ``V`` we cannot map.
    """
    errors: list[str] = []
    for name, info in container.model_fields.items():
        value_type = _value_type(info.annotation)
        if _infer_field_type(value_type) is None:
            label = getattr(value_type, "__name__", value_type)
            errors.append(
                f"custom field {name!r}: cannot derive a field_type from value type "
                f"{label}; use a supported CustomField[V]"
            )
    return errors


def resolve_custom_field_specs(
    container: Optional[type[BaseModel]],
) -> dict[str, PluginCustomFieldSpec]:
    """Build the resolved spec for each custom field, for consumer inspection.

    Everything is derived from the single source of truth, ``CustomField[V]``:
    ``field_type`` and the inspectable value type come from ``V``, ``name`` is the
    attribute name, and ``description`` is the Pydantic field description. This is
    what ``extension.custom_fields`` exposes; because nothing is authored twice, it
    cannot drift.
    """
    if not (isinstance(container, type) and issubclass(container, CustomFieldSet)):
        return {}
    out: dict[str, PluginCustomFieldSpec] = {}
    for name, info in container.model_fields.items():
        value_type = _value_type(info.annotation)
        out[name] = PluginCustomFieldSpec(
            field_type=_infer_field_type(value_type),
            value=value_type,
            name=name,
            description=info.description or "",
        )
    return out


def validate_into(model: type[T], data: Any) -> TransformResult[T]:
    """Validate ``data`` into ``model``, routing failures to ``errors``.

    The helper hand-written transform authors use so their ``to_common`` /
    ``from_common`` return the validated model on success, or the raw data alongside
    structured ``TransformError`` entries on failure.
    """
    try:
        return TransformResult(result=model.model_validate(data), errors=[])
    except ValidationError as exc:
        errors = [
            TransformError(e["msg"], path=".".join(str(loc) for loc in e["loc"]))
            for e in exc.errors()
        ]
        return TransformResult(result=data, errors=errors)


def _output_field_names(model: type[BaseModel]) -> set[str]:
    """Valid top-level output keys for a model: field names plus their aliases."""
    names: set[str] = set(model.model_fields.keys())
    for info in model.model_fields.values():
        for alias in (info.alias, info.validation_alias, info.serialization_alias):
            if isinstance(alias, str):
                names.add(alias)
    return names


def _accepts_arbitrary_keys(model: type[BaseModel]) -> bool:
    """True for permissive sources (PassthroughModel) where path checks are moot."""
    return model.model_config.get("extra") == "allow"


Mappings = dict[str, Any]


def _resolve_common(common: Any) -> tuple[Any, Any]:
    """Return ``(origin, custom_fields_model)`` for a common type.

    A parameterized Pydantic generic (``OpportunityBase[OpportunityFields]``) is a
    concrete subclass, so its origin/args live in ``__pydantic_generic_metadata__``.
    """
    pyd_meta = getattr(common, "__pydantic_generic_metadata__", None)
    if pyd_meta and pyd_meta.get("origin"):
        args = pyd_meta.get("args", ())
        return pyd_meta["origin"], (args[0] if args else None)
    return (get_origin(common) or common), (get_args(common)[:1] or (None,))[0]


@dataclass
class SchemaWithTransforms(Generic[TSource, TCommon]):
    """A schema extension with transforms. Built by ``schema(...)``, never by hand.

    ``custom_fields`` exposes the resolved specs (field_type, value, name,
    description) so consumers can inspect each declared custom field.
    """

    schema_name: str
    common_schema: type[TCommon]
    custom_fields: dict[str, PluginCustomFieldSpec]
    source_schema: type[TSource]
    to_common: Callable[[TSource], TransformResult[TCommon]]
    from_common: Callable[[TCommon], TransformResult[TSource]]

    def parse(self, data: Any) -> TCommon:
        return self.common_schema.model_validate(data)


@dataclass
class SchemaOnly(Generic[TCommon]):
    """A schema extension with custom fields but no transforms. Built by ``schema(...)``.

    It deliberately has no ``to_common`` / ``from_common``, so a consumer cannot call
    a transform on a schema-only entry -- that is a static error. ``custom_fields``
    exposes the resolved specs for consumer inspection.
    """

    schema_name: str
    common_schema: type[TCommon]
    custom_fields: dict[str, PluginCustomFieldSpec]

    def parse(self, data: Any) -> TCommon:
        return self.common_schema.model_validate(data)


@overload
def schema(
    *, source_schema: type[TSource], common_schema: type[TCommon], mappings: Mappings
) -> SchemaWithTransforms[TSource, TCommon]: ...
@overload
def schema(
    *,
    source_schema: type[TSource],
    common_schema: type[TCommon],
    to_common: Callable[[TSource], TransformResult[TCommon]],
    from_common: Callable[[TCommon], TransformResult[TSource]],
) -> SchemaWithTransforms[TSource, TCommon]: ...
@overload
def schema(*, common_schema: type[TCommon]) -> SchemaOnly[TCommon]: ...
def schema(
    *,
    source_schema: Any = None,
    common_schema: Any,
    mappings: Optional[Mappings] = None,
    to_common: Any = None,
    from_common: Any = None,
) -> Any:
    """Build a schema extension. The overloads enforce, statically:

    - ``mappings`` XOR hand-written ``to_common`` / ``from_common`` (both = no match),
    - a ``source_schema`` is required whenever transforms are present,
    - a schema-only entry (``common_schema`` only) returns a ``SchemaOnly`` whose
      type has no ``to_common`` (so consumers cannot transform it).

    Registry membership, custom-field consistency, and mapping output keys are
    validated here at call (import) time, aggregated into one ``PluginDefinitionError``.
    """
    errors: list[str] = []
    common_origin, custom_fields_model = _resolve_common(common_schema)

    schema_name = _BASE_TO_NAME.get(common_origin)
    if schema_name is None:
        base_label = getattr(common_origin, "__name__", repr(common_origin))
        raise PluginDefinitionError(
            "schema",
            [
                f"common base {base_label} is not a registered extensible schema "
                f"(expected one of {sorted(EXTENSIBLE_SCHEMA_MAP)})"
            ],
        )

    if (
        custom_fields_model is not None
        and isinstance(custom_fields_model, type)
        and issubclass(custom_fields_model, CustomFieldSet)
    ):
        errors.extend(_check_custom_fields(custom_fields_model))

    # Transform-shape guards. The overloads enforce these statically; these
    # checks repeat them at runtime so dynamically-built or un-type-checked
    # callers cannot slip through with a malformed extension.
    has_callables = to_common is not None or from_common is not None
    if mappings is not None and has_callables:
        errors.append(
            "cannot specify both `mappings` and `to_common`/`from_common`; "
            "use mappings for declarative transforms or explicit callables, not both"
        )
    if has_callables and not (to_common is not None and from_common is not None):
        errors.append(
            "both `to_common` and `from_common` are required when either is provided"
        )
    if (mappings is not None or has_callables) and source_schema is None:
        errors.append(
            "a `source_schema` is required when transforms (mappings or "
            "to_common/from_common) are declared"
        )

    if mappings is not None:
        for direction in ("to_common", "from_common"):
            if direction not in mappings:
                errors.append(f"mappings: missing `{direction}` direction")
        if "to_common" in mappings and _is_model_class(common_schema):
            unknown = set(mappings["to_common"]) - _output_field_names(common_schema)
            if unknown:
                errors.append(
                    f"mappings.to_common: unknown output field(s) {sorted(unknown)} "
                    f"for {common_schema.__name__}"
                )
        if (
            "from_common" in mappings
            and _is_model_class(source_schema)
            and not _accepts_arbitrary_keys(source_schema)
        ):
            unknown_src = set(mappings["from_common"]) - _output_field_names(
                source_schema
            )
            if unknown_src:
                errors.append(
                    f"mappings.from_common: unknown source field(s) "
                    f"{sorted(unknown_src)} for {source_schema.__name__}"
                )

    if errors:
        raise PluginDefinitionError(schema_name, errors)

    custom_fields = resolve_custom_field_specs(custom_fields_model)

    if mappings is not None:
        # Passing both schemas makes the compiled callables validate their output:
        # to_common into the common model, from_common into the source model. So
        # both directions return a validated instance (not a raw dict) on success.
        to_fn, from_fn = build_transforms(
            mappings["to_common"],
            mappings["from_common"],
            common_schema=common_schema,
            source_schema=source_schema,
        )
        # impl params are Any by design — the overloads above are the static
        # contract; cast the ctor args pyright can't reconcile with its generics.
        return SchemaWithTransforms(
            schema_name,
            common_schema,
            custom_fields,
            cast(Any, source_schema),
            to_fn,
            cast(Any, from_fn),
        )
    if to_common is not None:
        return SchemaWithTransforms(
            schema_name,
            common_schema,
            custom_fields,
            cast(Any, source_schema),
            to_common,
            cast(Any, from_common),
        )
    return SchemaOnly(schema_name, common_schema, custom_fields)


@dataclass
class TransformOnlySchema(Generic[TSource, TCommon]):
    """A transform-only slot entry. Built by ``transform_schema(...)``, never by hand.

    Fills a slot in ``TRANSFORM_SLOT_NAMES`` (``Organization``, ``Competition``):
    models with no registered extensible schema and no custom fields, so the author
    supplies ``common_schema`` alongside ``source_schema``. ``to_common`` output is
    validated against ``common_schema`` and ``from_common`` output against
    ``source_schema``; on a validation failure ``result`` holds the unvalidated output
    and ``errors`` lists each failure, as ``validate_into`` does.
    """

    source_schema: type[TSource]
    common_schema: type[TCommon]
    to_common: Callable[[TSource], TransformResult[TCommon]]
    from_common: Callable[[TCommon], TransformResult[TSource]]


def _transform_only_errors(
    source_schema: Any,
    common_schema: Any,
    to_common: Any,
    from_common: Any,
) -> list[str]:
    """Shape checks for a transform-only entry, shared with ``define_plugin``."""
    errors: list[str] = []
    if not _is_model_class(source_schema):
        errors.append("`source_schema` must be a pydantic BaseModel subclass")
    if not _is_model_class(common_schema):
        errors.append("`common_schema` must be a pydantic BaseModel subclass")
    if not callable(to_common):
        errors.append("`to_common` must be callable")
    if not callable(from_common):
        errors.append("`from_common` must be callable")
    return errors


# Marks a transform already wrapped by ``_validate_output`` with the model it
# validates into and the underlying raw callable, so ``define_plugin`` can skip
# already-matching entries and cleanly re-wrap replaced or reused ones without
# running the old model's validator first.
_VALIDATED_MODEL_ATTR = "_cg_validated_model"
_VALIDATED_RAW_ATTR = "_cg_validated_raw"


def _is_validated_for(fn: Any, model: type[BaseModel]) -> bool:
    return getattr(fn, _VALIDATED_MODEL_ATTR, None) is model


def _validate_output(
    fn: Callable[[Any], TransformResult[Any]], model: type[T]
) -> Callable[[Any], TransformResult[T]]:
    """Wrap a hand-written transform so its output is validated into ``model``.

    Errors the transform already reported are returned unchanged, without
    validation; otherwise the output goes through ``validate_into``. If ``fn``
    was already wrapped by ``_validate_output`` for a different model, the
    underlying transform is re-wrapped directly rather than stacked.
    """
    if _is_validated_for(fn, model):
        return cast(Callable[[Any], TransformResult[T]], fn)
    raw_fn = getattr(fn, _VALIDATED_RAW_ATTR, fn)

    def wrapped(record: Any) -> TransformResult[T]:
        out = raw_fn(record)
        if not isinstance(out, TransformResult):
            raise TypeError(
                f"transform {getattr(raw_fn, '__name__', raw_fn)!r} must return a "
                f"TransformResult, got {type(out).__name__}"
            )
        if out.errors:
            return cast(TransformResult[T], out)
        return validate_into(model, out.result)

    setattr(wrapped, _VALIDATED_MODEL_ATTR, model)
    setattr(wrapped, _VALIDATED_RAW_ATTR, raw_fn)
    return wrapped


def _ensure_validated(
    entry: TransformOnlySchema[Any, Any],
) -> TransformOnlySchema[Any, Any]:
    """Return ``entry`` with both transforms validating their output.

    ``transform_schema`` already wraps both, so matching entries come back
    unchanged. A hand-built ``TransformOnlySchema``, or one whose schema was
    replaced (or whose transform was reused from another entry), gets a new
    entry with mismatched directions re-wrapped against the entry's schemas;
    the caller's instance is never mutated.
    """
    to_ok = _is_validated_for(entry.to_common, entry.common_schema)
    from_ok = _is_validated_for(entry.from_common, entry.source_schema)
    if to_ok and from_ok:
        return entry
    return TransformOnlySchema(
        source_schema=entry.source_schema,
        common_schema=entry.common_schema,
        to_common=(
            entry.to_common
            if to_ok
            else _validate_output(entry.to_common, entry.common_schema)
        ),
        from_common=(
            entry.from_common
            if from_ok
            else _validate_output(entry.from_common, entry.source_schema)
        ),
    )


def transform_schema(
    *,
    source_schema: type[TSource],
    common_schema: type[TCommon],
    to_common: Callable[[TSource], TransformResult[Any]],
    from_common: Callable[[TCommon], TransformResult[Any]],
) -> TransformOnlySchema[TSource, TCommon]:
    """Build an entry for a transform-only slot (``Organization``, ``Competition``).

    All four of ``source_schema``, ``common_schema``, ``to_common`` and
    ``from_common`` are required; there are no custom fields or mappings. The
    transforms may return any ``TransformResult``: ``to_common`` output is validated
    into ``common_schema`` and ``from_common`` output into ``source_schema``, and a
    validation failure lands in ``errors`` instead of raising.

    Raises:
        PluginDefinitionError: If a schema is not a pydantic model or a transform is
            not callable.
    """
    errors = _transform_only_errors(
        source_schema, common_schema, to_common, from_common
    )
    if errors:
        raise PluginDefinitionError("transform_schema", errors)
    return TransformOnlySchema(
        source_schema=source_schema,
        common_schema=common_schema,
        to_common=_validate_output(to_common, common_schema),
        from_common=_validate_output(from_common, source_schema),
    )
