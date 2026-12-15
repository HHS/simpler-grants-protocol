from __future__ import annotations

import datetime as _dt
import json
from weakref import WeakKeyDictionary
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Optional,
    Self,
    Type,
    TypeVar,
    get_args,
    get_origin,
)

from pydantic import (
    AliasGenerator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    ModelWrapValidatorHandler,
    model_validator,
)
from pydantic.alias_generators import to_camel

from common_grants_sdk.utils.transformation import transform_from_mapping

if TYPE_CHECKING:
    from common_grants_sdk.extensions.specs import CustomFieldSpec

_V = TypeVar("_V")  # Unbound to support both BaseModel subclasses and primitives

_GENERATED_VERSION_PREFIX = "common_grants_sdk.schemas.generated.v"
# Attribute-name list of utcDateTime properties across v0.3.0-v0.6.0.
# `typespec-sdkgen-pydantic` maps both `utcDateTime` and `offsetDateTime`
# to `OffsetDateTime`; update this list if Core adds a new `utcDateTime` field.
_UTC_DATETIME_ATTRS = frozenset(
    {"created_at", "last_modified_at", "date", "deprecation", "sunset"}
)
_CROSS_VERSION_ERROR = (
    "If converting a record from another protocol version, go through the wire "
    'with model_dump(mode="json", by_alias=True, exclude_unset=True).'
)

# Generated (not field-level) aliases keep snake_case construction type-checking:
# static checkers fall back to field names when the alias comes from a generator.
# Field-level alias settings still override for irregular wire names.
CAMEL_ALIASES = AliasGenerator(
    validation_alias=to_camel,
    serialization_alias=to_camel,
)
CAMEL_WIRE_CONFIG = ConfigDict(
    populate_by_name=True,
    alias_generator=CAMEL_ALIASES,
)


_GENERATED_VERSION_CACHE: WeakKeyDictionary[type[BaseModel], Optional[str]] = (
    WeakKeyDictionary()
)
_TEMPORAL_FIELDS_CACHE: WeakKeyDictionary[
    type[BaseModel], tuple[tuple[str, ...], tuple[str, ...]]
] = WeakKeyDictionary()


def _generated_version(cls: type[BaseModel]) -> str | None:
    """Return the generated schema version tag (e.g. ``"v0_6_0"``) for ``cls``, or None."""
    if cls in _GENERATED_VERSION_CACHE:
        return _GENERATED_VERSION_CACHE[cls]
    result: str | None = None
    for base in cls.__mro__:
        mod = getattr(base, "__module__", "")
        if mod.startswith(_GENERATED_VERSION_PREFIX):
            # e.g. common_grants_sdk.schemas.generated.v0_6_0 -> "v0_6_0"
            result = mod.split(".")[3]
            break
    _GENERATED_VERSION_CACHE[cls] = result
    return result


def _annotation_contains(annotation: Any, target: Any) -> bool:
    """Return True if ``annotation`` (unwrapping Optional/Union/Annotated) contains ``target``."""
    if annotation is target:
        return True
    origin = get_origin(annotation)
    if origin is Annotated:
        args = get_args(annotation)
        return bool(args) and _annotation_contains(args[0], target)
    if origin is not None:
        return any(_annotation_contains(arg, target) for arg in get_args(annotation))
    return False


def _temporal_fields(cls: type[BaseModel]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(time_attrs, utc_datetime_attrs)`` for generated models."""
    if cls in _TEMPORAL_FIELDS_CACHE:
        return _TEMPORAL_FIELDS_CACHE[cls]
    time_attrs: list[str] = []
    utc_attrs: list[str] = []
    for attr, field_info in cls.model_fields.items():
        ann = field_info.annotation
        if _annotation_contains(ann, _dt.time):
            time_attrs.append(attr)
        if attr in _UTC_DATETIME_ATTRS and (
            _annotation_contains(ann, _dt.datetime)
            or _annotation_contains(ann, AwareDatetime)
        ):
            utc_attrs.append(attr)
    result = (tuple(time_attrs), tuple(utc_attrs))
    _TEMPORAL_FIELDS_CACHE[cls] = result
    return result


class CommonGrantsBaseModel(BaseModel):
    """Base model with common configuration and methods for CommonGrants models."""

    model_config = ConfigDict(
        from_attributes=True,
        strict=False,  # Coerces strings to enums, datetimes, etc.
        populate_by_name=True,
        alias_generator=CAMEL_ALIASES,
    )

    def dump(self) -> dict:
        """Convert model to dictionary (alias for model_dump for backward compatibility)."""
        return self.model_dump(mode="json")

    def dump_json(self) -> str:
        """Convert model to JSON string (alias for model_dump_json for backward compatibility)."""
        return self.model_dump_json()

    def dump_with_mapping(self, mapping: dict) -> dict:
        """Convert model to dictionary with mapping."""
        return transform_from_mapping(self.model_dump(mode="json"), mapping)

    @classmethod
    def from_json(cls, json_str: str) -> Self:
        """Create model instance from JSON string (alias for model_validate_json for backward compatibility)."""
        return cls.model_validate_json(json_str)

    @classmethod
    def from_dict(cls, data: dict) -> Self:
        """Create model instance from dictionary (alias for model_validate for backward compatibility)."""
        # If the data already contains datetime objects, use model_validate directly
        try:
            return cls.model_validate(data)
        except Exception:
            # If that fails, try converting to JSON and back
            json_str = json.dumps(
                data, default=str
            )  # Use str for non-serializable objects
            return cls.model_validate_json(json_str)

    @classmethod
    def validate_with_mapping(cls, data: dict, mapping: dict) -> Self:
        """Validate model with mapping."""
        new_data = transform_from_mapping(data, mapping)
        return cls.model_validate(new_data)


class GeneratedCommonGrantsBase(CommonGrantsBaseModel):
    """Base model for TypeSpec-generated schemas.

    Keeps cross-version boundary checks and temporal normalization off
    ``CommonGrantsBaseModel`` so unversioned models incur no extra validation cost.
    """

    @model_validator(mode="wrap")
    @classmethod
    def _cg_check_model_instance(
        cls, data: Any, handler: ModelWrapValidatorHandler[Self]
    ) -> Self:
        """Enforce protocol-version boundaries and clean same-version promotion.

        - Cross-version generated model instances are rejected rather than read
          through ``from_attributes=True`` (which would silently turn unset
          optional fields into ``None`` or drop version-specific fields).
        - Same-version model instances (e.g. promoting ``OpportunityBase`` to
          ``OpportunityDetails`` or re-validating with a typed custom-fields
          container) are round-tripped through the wire representation so unset
          optional fields remain unset.
        """
        if isinstance(data, CommonGrantsBaseModel) and not isinstance(data, cls):
            target_ver = _generated_version(cls)
            if target_ver is not None:
                from common_grants_sdk.schemas.pydantic.fields.custom import (
                    CustomField as _HandwrittenCustomField,
                )

                source_ver = _generated_version(type(data))
                is_allowed_custom_field = cls.__name__ == "CustomField" and isinstance(
                    data, _HandwrittenCustomField
                )
                if (source_ver is not None and target_ver != source_ver) or (
                    source_ver is None and not is_allowed_custom_field
                ):
                    raise ValueError(
                        f"Cannot validate {type(data).__module__}.{type(data).__qualname__} "
                        f"as {cls.__module__}.{cls.__qualname__}. "
                        f"{_CROSS_VERSION_ERROR}"
                    )
                data = data.model_dump(mode="json", by_alias=True, exclude_unset=True)
        return handler(data)

    @model_validator(mode="after")
    def _cg_normalize_temporal_fields(self) -> Self:
        """Enforce ADR 0033 plain-time and UTC timestamp rules on generated models.

        - ``isoTime`` (``PlainTime``) is a plain clock time without a UTC offset;
          reject aware ``datetime.time`` values rather than dropping their offset.
        - ``utcDateTime`` fields normalize offset-aware datetimes to UTC so wire
          serialization always emits ``Z``.
        """
        time_attrs, utc_attrs = _temporal_fields(type(self))
        for attr in time_attrs:
            val = getattr(self, attr)
            if isinstance(val, _dt.time) and val.tzinfo is not None:
                raise ValueError("Time must be a plain clock time without a UTC offset")
        for attr in utc_attrs:
            val = getattr(self, attr)
            if (
                isinstance(val, _dt.datetime)
                and val.tzinfo is not None
                and val.utcoffset() != _dt.timedelta(0)
            ):
                object.__setattr__(self, attr, val.astimezone(_dt.timezone.utc))
        return self


class ExtensibleMixin:
    """Mixin for extensible models (e.g. OpportunityBase, AwdRecipientIndividual).

    Provides runtime custom-field extension and typed value lookup helpers.
    """

    @classmethod
    def with_custom_fields(
        cls, *, custom_fields: dict[str, CustomFieldSpec], model_name: str = ""
    ) -> Type[Any]:
        """Return a new model class with the typed custom fields added."""
        from common_grants_sdk.utils.custom_fields import add_custom_fields

        return add_custom_fields(cls, fields=custom_fields, model_name=model_name)  # type: ignore[arg-type]

    def get_custom_field_value(self, key: str, value_type: type[_V]) -> Optional[_V]:
        """Return custom field value specified by key."""
        from common_grants_sdk.utils.custom_fields import get_custom_field_value

        return get_custom_field_value(self, key=key, value_type=value_type)  # type: ignore[arg-type]


__all__ = [
    "AliasGenerator",
    "BaseModel",
    "CAMEL_ALIASES",
    "CAMEL_WIRE_CONFIG",
    "CommonGrantsBaseModel",
    "ConfigDict",
    "Self",
    "json",
    "model_validator",
    "to_camel",
    "transform_from_mapping",
]
