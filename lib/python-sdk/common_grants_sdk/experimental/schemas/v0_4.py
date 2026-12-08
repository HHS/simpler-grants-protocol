"""Opportunity schemas for CommonGrants protocol version ``0.4.0``.

Experimental: these schemas may change in any minor release.

Core ``0.4.0`` predates the opportunity identifiers, funders and related awards
added in ``0.5.0``, so this module defines its own ``OppRef``, ``OpportunityBase``
and ``OpportunityDetails`` without them:

- ``OppRef`` is closed (``{id, title}``) and rejects ``identifiers``.
- ``OpportunityBase`` has no ``identifiers`` or ``funders`` field; like the
  unversioned model it ignores unknown properties, so a newer payload parses and
  those properties are dropped.
- ``OpportunityDetails`` has no ``awards`` field; ``competitions`` is ignored like
  any other unknown property.

The field and sub-models these depend on did not change between ``0.4.0`` and
``0.5.0`` and are re-exported from the stable ``common_grants_sdk.schemas.pydantic``
models. Dates stay native Python types: ``date``, offset-free ``time`` and
UTC-aware ``datetime``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Generic, Optional, Type, TypeVar
from uuid import UUID

from pydantic import (
    ConfigDict,
    Field,
    HttpUrl,
    ModelWrapValidatorHandler,
    model_validator,
)

from common_grants_sdk.schemas.pydantic import (
    ApplicantType,
    ApplicantTypeOptions,
    CommonGrantsBaseModel,
    CustomField,
    CustomFieldType,
    DateRangeEvent,
    DecimalString,
    Event,
    EventBase,
    EventType,
    ISODate,
    ISOTime,
    Money,
    OppFunding,
    OppStatus,
    OppStatusOptions,
    OppTimeline,
    OtherEvent,
    SingleDateEvent,
    SystemMetadata,
    UTCDateTime,
)
from common_grants_sdk.schemas.pydantic._contract import (
    SealedModel,
    reject_other_model,
)
from common_grants_sdk.schemas.pydantic.models.opp_base import CF
from common_grants_sdk.utils.custom_fields import (
    add_custom_fields,
    get_custom_field_value,
)

if TYPE_CHECKING:
    from common_grants_sdk.extensions.specs import CustomFieldSpec

V = TypeVar("V")  # Unbound to support both BaseModel subclasses and primitives


class OppRef(SealedModel):
    """A reference to an opportunity (Core ``0.4.0``): its id and title only.

    Closed: unknown properties, including the ``identifiers`` added in ``0.5.0``,
    are rejected.
    """

    id: UUID = Field(..., description="Globally unique id for the opportunity")
    title: str = Field(..., description="Title or name of the funding opportunity")

    @model_validator(mode="wrap")
    @classmethod
    def _reject_other_model(
        cls, data: Any, handler: ModelWrapValidatorHandler[Any]
    ) -> Any:
        reject_other_model(data, OppRef, cls)
        return handler(data)


class OpportunityBase(SystemMetadata, CommonGrantsBaseModel, Generic[CF]):
    """Base model for a funding opportunity (Core ``0.4.0``).

    Generic over its custom-fields container, like the unversioned model. Has no
    ``identifiers`` or ``funders`` field.
    """

    # Unknown properties are ignored here; only the inherited metadata closes.
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: UUID = Field(..., description="Globally unique id for the opportunity")
    title: str = Field(..., description="Title or name of the funding opportunity")
    status: OppStatus = Field(..., description="Status of the opportunity")
    description: str = Field(
        ...,
        description="Description of the opportunity's purpose and scope",
    )
    funding: Optional[OppFunding] = Field(
        default=None,
        description="Details about the funding available",
    )
    key_dates: Optional[OppTimeline] = Field(
        default=None,
        description="Key dates for the opportunity, such as when the application opens and closes",
    )
    source: Optional[HttpUrl] = Field(
        default=None,
        description="URL for the original source of the opportunity",
    )
    custom_fields: Optional[CF] = Field(
        default=None,
        description="Additional custom fields specific to this opportunity",
    )
    accepted_applicant_types: Optional[list[ApplicantType]] = Field(
        default=None,
        description="The type of applicant for the opportunity",
    )

    # Reject another SDK model (e.g. a different protocol version's model) before
    # from_attributes can turn its unset optional fields into explicit nulls.
    @model_validator(mode="wrap")
    @classmethod
    def _reject_other_model(
        cls, data: Any, handler: ModelWrapValidatorHandler[Any]
    ) -> Any:
        reject_other_model(data, OpportunityBase, cls)
        return handler(data)

    @classmethod
    def with_custom_fields(
        cls, *, custom_fields: dict[str, CustomFieldSpec], model_name
    ) -> Type[Any]:
        """Return a new Opportunity model class with the typed custom fields added"""

        return add_custom_fields(cls, fields=custom_fields, model_name=model_name)

    def get_custom_field_value(self, key: str, value_type: type[V]) -> Optional[V]:
        """Returns custom field object specified by key"""

        return get_custom_field_value(self, key=key, value_type=value_type)


class OpportunityDetails(OpportunityBase[CF], Generic[CF]):
    """A funding opportunity with its details (Core ``0.4.0``).

    Core ``0.4.0`` adds only ``competitions`` to the base model, which this model
    ignores like other unknown properties. There is no ``awards`` field.
    """

    # A valid v0_4 base record is a valid v0_4 detail record. Read another v0_4
    # opportunity model through the wire recipe: reading its attributes (or its
    # __dict__, which is what a before validator sees) would turn unset properties
    # into nulls. Models from other versions are rejected by OpportunityBase.
    @model_validator(mode="wrap")
    @classmethod
    def _from_opportunity_model(
        cls, data: Any, handler: ModelWrapValidatorHandler[Any]
    ) -> Any:
        if isinstance(data, OpportunityBase) and not isinstance(data, cls):
            data = data.model_dump(mode="json", by_alias=True, exclude_unset=True)
        return handler(data)


__all__ = [
    # Opportunity and reference models
    "OppRef",
    "OpportunityBase",
    "OpportunityDetails",
    # Opportunity sub-models
    "ApplicantType",
    "ApplicantTypeOptions",
    "OppFunding",
    "OppStatus",
    "OppStatusOptions",
    "OppTimeline",
    # Fields
    "CustomField",
    "CustomFieldType",
    "DateRangeEvent",
    "Event",
    "EventBase",
    "EventType",
    "Money",
    "OtherEvent",
    "SingleDateEvent",
    "SystemMetadata",
    # Scalar types
    "DecimalString",
    "ISODate",
    "ISOTime",
    "UTCDateTime",
]
