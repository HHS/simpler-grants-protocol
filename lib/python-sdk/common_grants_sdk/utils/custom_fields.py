from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING, Any, ClassVar, Optional, Self, Type, TypeVar
from pydantic import (
    AnyUrl,
    BaseModel,
    ConfigDict,
    Field,
    GetJsonSchemaHandler,
    create_model,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema
from ..schemas.generated._base import _remove_null
from ..schemas.generated._helpers import is_none
from ..schemas.pydantic.fields import CustomField, CustomFieldType
from ..schemas.pydantic._contract import NonNullOptionals
from ..schemas.pydantic.base import (
    _CROSS_VERSION_ERROR,
    CommonGrantsBaseModel,
    GeneratedCommonGrantsBase,
    _generated_version,
)
from common_grants_sdk.utils.json import snake

if TYPE_CHECKING:
    from common_grants_sdk.extensions.specs import CustomFieldSpec

T = TypeVar("T", bound=BaseModel)  # For add_custom_fields
V = TypeVar("V")  # For get_custom_field_value (unbound to support primitives)

# Map CustomFieldType to Python types
FIELD_TYPE_MAP: dict[CustomFieldType, type] = {
    CustomFieldType.STRING: str,
    CustomFieldType.NUMBER: float,
    CustomFieldType.INTEGER: int,
    CustomFieldType.BOOLEAN: bool,
    CustomFieldType.OBJECT: dict,
    CustomFieldType.ARRAY: list,
}


class _GeneratedWireSchema(BaseModel):
    """Leaves `null` out of the serialization JSON schema where it is never sent.

    Mirrors the generated models' rule for fields with ``exclude_if=is_none``.
    """

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = super().__get_pydantic_json_schema__(core_schema, handler)
        if handler.mode != "serialization":
            return json_schema
        properties = handler.resolve_ref_schema(json_schema).get("properties", {})
        for attr, field in cls.model_fields.items():
            if field.exclude_if is is_none:
                prop = properties.get(field.serialization_alias or field.alias or attr)
                if prop is not None:
                    _remove_null(prop)
        return json_schema


class _GeneratedCustomField(_GeneratedWireSchema, CustomField):
    """CustomField variant matching generated models' wire serialization rules.

    Each protocol version gets its own subclass (``_generated_custom_field_for``)
    so an entry from another version is rejected like the generated models do.
    """

    model_config = ConfigDict(
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    _cg_version: ClassVar[str | None] = None
    """The generated version tag (e.g. ``"v0_5_0"``) of the model it extends."""

    schema_url: Optional[AnyUrl] = Field(
        default=None,
        validation_alias="schema",
        serialization_alias="schema",
        exclude_if=is_none,
    )
    description: Optional[str] = Field(
        default=None,
        exclude_if=is_none,
    )

    @model_validator(mode="before")
    @classmethod
    def _from_custom_field_instance(cls, data: Any) -> Any:
        """Read a same-version or hand-written CustomField instance by its wire form.

        Attribute lookup would read pydantic's ``BaseModel.schema`` method for
        the ``schema`` alias instead of ``schema_url``, so no other model is
        read through ``from_attributes``.
        """
        if isinstance(data, BaseModel) and not isinstance(data, cls):
            if _custom_field_version(data) not in (_HANDWRITTEN, cls._cg_version):
                raise ValueError(
                    f"Cannot validate {type(data).__module__}."
                    f"{type(data).__qualname__} as a {cls._cg_version} custom "
                    f"field. {_CROSS_VERSION_ERROR}"
                )
            return data.model_dump(mode="json", by_alias=True, exclude_unset=True)
        return data

    @model_validator(mode="after")
    def _keep_required_properties(self) -> Self:
        """Count spec defaults for the properties Core requires as set.

        An entry may omit them on input, but ``exclude_unset=True`` must still
        send them, or the output (and same-version promotion) is invalid.
        """
        self.__pydantic_fields_set__.update(("name", "field_type", "value"))
        return self


_HANDWRITTEN = object()
"""Marks a hand-written CustomField, which converts into any version."""


def _custom_field_version(data: BaseModel) -> object:
    """Return the version an entry instance belongs to, or None for a foreign model."""
    if isinstance(data, _GeneratedCustomField):
        return data._cg_version
    if isinstance(data, CustomField):
        return _HANDWRITTEN
    if isinstance(data, GeneratedCommonGrantsBase) and type(data).__name__ == (
        "CustomField"
    ):
        return _generated_version(type(data))
    return None


class _CustomFieldsBase(NonNullOptionals, CommonGrantsBaseModel):
    """Unregistered entries are kept in model_extra, validated as CustomField.

    A registered entry's null reads as omitted.
    """

    model_config = ConfigDict(
        populate_by_name=True,
        extra="allow",
    )

    __pydantic_extra__: dict[str, CustomField] = Field(init=False)


class _GeneratedCustomFieldsBase(
    _GeneratedWireSchema, NonNullOptionals, CommonGrantsBaseModel
):
    """Unregistered entries are kept in model_extra, serialized by wire alias.

    Each protocol version gets its own subclass (``_generated_container_for``).
    """

    model_config = ConfigDict(
        populate_by_name=True,
        serialize_by_alias=True,
        extra="allow",
    )

    __pydantic_extra__: dict[str, _GeneratedCustomField] = Field(init=False)

    _cg_version: ClassVar[str | None] = None
    """The generated version tag (e.g. ``"v0_5_0"``) of the model it extends."""

    @model_validator(mode="before")
    @classmethod
    def _from_container_instance(cls, data: Any) -> Any:
        """Read a same-version container by its wire form; reject other models.

        Attribute lookup would drop unregistered entries kept in ``model_extra``.
        """
        if isinstance(data, BaseModel) and not isinstance(data, cls):
            if (
                not isinstance(data, _GeneratedCustomFieldsBase)
                or data._cg_version != cls._cg_version
            ):
                raise ValueError(
                    f"Cannot validate {type(data).__module__}."
                    f"{type(data).__qualname__} as {cls._cg_version} custom "
                    f"fields. {_CROSS_VERSION_ERROR}"
                )
            return data.model_dump(mode="json", by_alias=True, exclude_unset=True)
        return data


@cache
def _generated_custom_field_for(version: str | None) -> type[_GeneratedCustomField]:
    entry = type(
        f"CustomField_{version}",
        (_GeneratedCustomField,),
        {"__module__": __name__},
    )
    entry._cg_version = version
    return entry


@cache
def _generated_container_for(
    version: str | None,
) -> type[_GeneratedCustomFieldsBase]:
    entry = _generated_custom_field_for(version)
    container = type(
        f"CustomFields_{version}",
        (_GeneratedCustomFieldsBase,),
        {
            "__module__": __name__,
            "__annotations__": {"__pydantic_extra__": dict[str, entry]},
            "__pydantic_extra__": Field(init=False),
        },
    )
    container._cg_version = version
    return container


def add_custom_fields(
    cls: Type[T], model_name: str, fields: dict[str, CustomFieldSpec]
) -> Type[T]:
    """Adds custom fields to any pydantic model object.

    Args:
        cls: The base Pydantic model class to extend
        model_name: Optional name for the generated model
        fields: Dict mapping field keys to CustomFieldSpec objects defining the shape of each field

    Returns:
        A new model class extending cls with the custom field
    """
    name = model_name or f"{cls.__name__}WithCustomFields"
    is_generated = issubclass(cls, GeneratedCommonGrantsBase)
    version = _generated_version(cls) if is_generated else None

    field_defs: dict[str, Any] = create_custom_field_schema(
        name=name, fields=fields, generated_version=version
    )

    container_base: type[CommonGrantsBaseModel] = (
        _generated_container_for(version) if is_generated else _CustomFieldsBase
    )

    # Create container with ALL accumulated field definitions,
    # this will be used when we recreate the base pydantic model with the
    # newly added custom fields in the return statement of this function
    CustomFieldsContainer = create_model(
        f"{name}CustomFields",
        __base__=container_base,
        **field_defs,
    )

    # Built at runtime, so pyright can't read it as a static type form.
    custom_fields_type: Any = Optional[CustomFieldsContainer]

    # Extended opportunity model
    return create_model(
        name,
        __base__=cls,
        custom_fields=(
            custom_fields_type,
            Field(default=None, exclude_if=is_none if is_generated else None),
        ),
    )


def create_custom_field_schema(
    name: str,
    fields: dict[str, CustomFieldSpec],
    *,
    generated_version: str | None = None,
) -> dict[str, Any]:
    """Generates the needed pydantic classes from a dict of their specs that will get added to a new container.

    Args:
        name: The base pydantic class that will have custom fields added to it
        fields: Dict mapping field keys to CustomFieldSpec objects containing the shapes(schemas) of the custom fields to be added
        generated_version: Build entries for the TypeSpec-generated models of this
            version tag (e.g. ``"v0_5_0"``): they serialize by wire alias, omit
            ``None`` optionals, ignore unknown keys and reject other versions'
            instances. ``None`` builds hand-written entries.


    For each entry in the received dict the function loops through and performs the following operations
    1. Converts the field key to snake_case to be used as a python attribute name
    2. Creates a typed Pydantic model extending CustomField where:
        - 'field_type' is pinned to the spec's type(with alias 'type' for JSON)
        - 'value' is typed based on FIELD_TYPE_MAP (e.g. STRING -> str)
        - 'name' is pinned to the specs name or key as a fallback
        - 'description' is pinned to the specs description
        - returns a field definition tuple suitable for Pydantic's create_model



    Example:
        Given::

            from common_grants_sdk.extensions.specs import CustomFieldSpec
            from common_grants_sdk.schemas.pydantic.fields import CustomFieldType

            field_defs = create_custom_field_schema(
                name="Opportunity",
                fields={
                    "legacyId": CustomFieldSpec(
                        field_type=CustomFieldType.INTEGER,
                        value=int,
                        name='legacy_id',
                        description='Federal id legacy value',
                    ),
                },
            )

        The function creates an internal model per spec (e.g. ``OpportunityLegacyIdField``)
        and returns a dict like::

            {
                "legacy_id": (
                    Optional[OpportunityLegacyIdField], # Type of the field
                    Field(default=None, alias="legacyId"), # Field definition
                ),
            }

        Where the internal model looks like::

            class OpportunityLegacyIdField(CustomField):
                field_type: CustomFieldType = Field(default=CustomFieldType.INTEGER, alias="type")
                name: str = Field(default="legacy_id")
                description: Optional[str] = Field(default="Federal id legacy value")
                value: Optional[int] = None

        That dict can then be used with `create_model` to build a container
        and ultimately attached to a base model via `add_custom_fields`.
    """
    field_defs: dict[str, Any] = {}
    generated = generated_version is not None
    exclude_if = is_none if generated else None
    field_base: type[CustomField] = (
        _generated_custom_field_for(generated_version) if generated else CustomField
    )
    for key, field in fields.items():
        py_attr = snake(key)

        # Build a per-custom-field model so `.value` is typed
        value_type: Any = Any

        if field.value is not None:
            value_type = field.value
        else:
            value_type = FIELD_TYPE_MAP.get(field.field_type, Any)
        optional_value_type: Any = Optional[value_type]

        CustomFieldForAttr = create_model(
            _create_model_name(name=name, key=key),
            __base__=field_base,
            # pin expected type
            field_type=(
                CustomFieldType,
                Field(default=field.field_type),
            ),
            # pin name and description from spec
            name=(str, Field(default=field.name or key)),
            description=(
                Optional[str],
                Field(default=field.description or None, exclude_if=exclude_if),
            ),
            # typed value (Optional[...] to allow missing)
            value=(optional_value_type, None),
        )

        # Add this field's definition to the accumulator
        field_defs[py_attr] = (
            Optional[CustomFieldForAttr],
            Field(default=None, alias=key, exclude_if=exclude_if),
        )

    return field_defs


def _create_model_name(name: str, key: str) -> str:
    """Capitalizes the first letter of key and combines it with the name prefix and the "Field" suffix"""
    return f"{name}{key[:1].upper()}{key[1:]}Field"


def _declared_attr_for(model: type[BaseModel], key: str) -> Optional[str]:
    """Return the attribute name of the field ``model`` declares for ``key``, if any.

    A declared field matches when ``key`` is its attribute name or one of its
    wire aliases. Otherwise the snake_case form of ``key`` is used if it names
    a declared field.
    """
    declared = model.model_fields
    for name, info in declared.items():
        if key in (name, info.alias, info.validation_alias, info.serialization_alias):
            return name
    attr_name = snake(key)
    return attr_name if attr_name in declared else None


def get_custom_field_value(
    instance: BaseModel,
    key: str,
    value_type: Type[V],
) -> Optional[V]:
    """Retrieve custom field value from a pydantic model instance.

    Works regardless of whether custom fields were registered via
    `add_custom_fields` (Pydantic model) or are unregistered (dict). On a
    registered container, an entry it does not declare is looked up by its
    exact wire key, and that match takes precedence over a declared field.

    Args:
        instance: The model instance containing custom_fields
        key: The custom field key to retrieve
        value_type: The expected type (Pydantic BaseModel subclass or primitive)

    Returns:
        The typed value, or None if the key is not present

    Raises:
        ValueError: If the value is present but cannot be converted to value_type
    """
    fields = getattr(instance, "custom_fields", None)
    if fields is None:
        return None

    # Handle both dict (unregistered) and Pydantic model (registered) cases
    if isinstance(fields, dict):
        # Unregistered: custom_fields is dict[str, CustomField]
        if key not in fields:
            return None
        field = fields[key]
    else:
        # Registered: custom_fields is a Pydantic model. An undeclared entry is
        # matched by its exact key first, so a normalized declared name never
        # shadows it; declared fields then match by wire alias or attribute name,
        # falling back to the snake_case form of the key.
        extra = fields.model_extra or {}
        if key in extra:
            field = extra[key]
        else:
            attr_name = _declared_attr_for(type(fields), key)
            field = getattr(fields, attr_name) if attr_name is not None else None
        if field is None:
            return None

    value = field.value
    if value is None:
        return None

    try:
        # if the fetched value already matches value_type, return it
        if isinstance(value, value_type):
            return value
        # if value_type is a Pydantic model: parse dict/other into model
        if issubclass(value_type, BaseModel):
            return value_type.model_validate(value)
        # if value_type is a primitive: raise an error (no attempted coercion)
        raise TypeError(f"expected {value_type.__name__}, got {type(value).__name__}")
    except Exception as e:
        raise ValueError(
            f"Custom field '{key}' has value {value!r} which cannot be converted to "
            f"{value_type.__name__}: {e}"
        ) from e
