"""Opportunity schemas for CommonGrants protocol version ``0.3.0``.

Experimental: these schemas may change in any minor release.
Backed by the TypeSpec-generated ``common_grants_sdk.schemas.generated.v0_3_0`` models.
"""

from common_grants_sdk.schemas.generated.v0_3_0 import (
    ApplicantType,
    ApplicantTypeOptions,
    DateRangeEvent,
    DecimalString,
    Event,
    EventBase,
    EventType,
    IsoDate as ISODate,
    Money,
    OppFunding,
    OpportunityBase,
    OpportunityDetails,
    OppRef,
    OppStatus,
    OppStatusOptions,
    OppTimeline,
    OtherEvent,
    SingleDateEvent,
    SystemMetadata,
)
from common_grants_sdk.schemas.pydantic.fields.custom import (
    CustomField,
    CustomFieldType,
)
from common_grants_sdk.schemas.pydantic.types import ISOTime, UTCDateTime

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
