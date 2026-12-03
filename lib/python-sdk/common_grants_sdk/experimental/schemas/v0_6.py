"""Opportunity schemas for CommonGrants protocol version ``0.6.0``.

Experimental: these schemas may change in any minor release.

Core ``0.6.0`` made no changes to ``OppRef``, ``OpportunityBase``,
``OpportunityDetails`` or the models they reference (see
https://github.com/HHS/simpler-grants-protocol/issues/1474), so this module
re-exports ``v0_5``'s models unchanged: ``v0_6.OpportunityBase is
v0_5.OpportunityBase``.
"""

from .v0_5 import (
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

# Kept equal to v0_5.__all__ (asserted by the tests).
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
