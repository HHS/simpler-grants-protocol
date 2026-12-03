"""Opportunity schemas for CommonGrants protocol version ``0.5.0``.

Experimental: these schemas may change in any minor release.

The unversioned ``common_grants_sdk.schemas.pydantic`` opportunity models already
match Core ``0.5.0``, so this module re-exports them, along with the identifier
and reference models ``0.5.0`` added:

- ``OppRef`` accepts optional ``identifiers``.
- ``OpportunityBase`` adds optional ``identifiers`` and ``funders``.
- ``OpportunityDetails`` adds optional ``awards`` (``competitions`` is still
  ignored like any other unknown property).

Dates stay native Python types: ``date``, offset-free ``time`` and UTC-aware
``datetime``.
"""

from common_grants_sdk.schemas.pydantic import (
    ApplicantType,
    ApplicantTypeOptions,
    AwdIdFain,
    AwdIds,
    AwdRef,
    CustomField,
    CustomFieldType,
    DateRangeEvent,
    DecimalString,
    Duns,
    EmployerTaxId,
    Event,
    EventBase,
    EventType,
    Identifier,
    IdentifierCollection,
    IdentifierRegistry,
    IdentifierStatus,
    IdentifierValue,
    ISODate,
    ISOTime,
    Money,
    OppFunding,
    OppIdAln,
    OppIdFon,
    OppIds,
    OppRef,
    OppStatus,
    OppStatusOptions,
    OppTimeline,
    OpportunityBase,
    OpportunityDetails,
    OrgIdDuns,
    OrgIdEin,
    OrgIdUei,
    OrgIds,
    OrgRef,
    OrgRefCollection,
    OtherEvent,
    SamUEI,
    SingleDateEvent,
    SystemId,
    SystemMetadata,
    UTCDateTime,
)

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
    # Added in 0.5.0: identifiers
    "Identifier",
    "IdentifierCollection",
    "IdentifierRegistry",
    "IdentifierStatus",
    "IdentifierValue",
    "SystemId",
    "OppIdAln",
    "OppIdFon",
    "OppIds",
    "OrgIdDuns",
    "OrgIdEin",
    "OrgIdUei",
    "OrgIds",
    "AwdIdFain",
    "AwdIds",
    "Duns",
    "EmployerTaxId",
    "SamUEI",
    # Added in 0.5.0: references
    "AwdRef",
    "OrgRef",
    "OrgRefCollection",
]
