// Settings for generating the CommonGrants SDK schemas with `typespec-sdkgen`.
//
// Not imported by `main.tsp`, so using Core doesn't require `typespec-sdkgen`. An SDK
// imports it as `@common-grants/core/sdkgen` and sets per-SDK options (versions, output
// folder) in its own `tspconfig.yaml`.
import "./main.tsp";
import "typespec-sdkgen";

// #########################################################
// Unknown properties, null and UUID handling
// #########################################################

// Ignore properties a model doesn't declare. This matches Python's base model, and Core
// doesn't seal its models. It's the built-in default, written out so the choice is
// visible. Today's SDKs are stricter on some models: TS's `.strict()` objects and
// Python's `extra="forbid"` classes reject them.
@@SdkGen.unknownProps(CommonGrants, "drop");

// Optional-property null handling (`null-on-optional-props`: `reject` | `drop` | `keep`) is
// left to each SDK's `tspconfig.sdkgen.yaml` or CLI `--option`. Setting it on `CommonGrants`
// overrides emitter options (blocking alternate modes) and misses anonymous request bodies
// synthesized outside the namespace. Property-level `@@SdkGen.nullOnOptionalProps` remains
// available here for spec invariants (such as `"reject"` on required-on-model patch fields
// like `OrgPatchData.name` once Organizations are enabled).

// Accept any 8-4-4-4-12 hex string, as both SDKs do today (TS `z.regexes.guid`, Python
// `uuid.UUID`) and as JSON Schema's `format: uuid` does. Some source systems issue IDs
// that don't follow RFC 9562.
@@SdkGen.uuidFormat(CommonGrants, "loose");

// #########################################################
// Extensible models
// #########################################################

// SDK plugins can give these models typed custom fields. `AwdRecipientIndividual` stays
// extensible to preserve existing award-recipient plugin support; `AwardBase` joins in a
// follow-up once plugin support for it is added.
@@SdkGen.extensible(CommonGrants.Models.OpportunityBase);
@@SdkGen.extensible(CommonGrants.Models.AwdRecipientIndividual);

// #########################################################
// Not generated yet
// #########################################################

// The SDKs cover opportunities and awards. These models share `CommonGrants.Models`
// with them, so they're excluded one by one. A model that a generated one references is
// still generated.

// Applications
@@SdkGen.exclude(CommonGrants.Models.ApplicationBase);
@@SdkGen.exclude(CommonGrants.Models.AppStatus);
@@SdkGen.exclude(CommonGrants.Models.AppStatusOptions);
@@SdkGen.exclude(CommonGrants.Models.AppFormResponse);
@@SdkGen.exclude(CommonGrants.Models.AppFilters);
@@SdkGen.exclude(CommonGrants.Models.AppDefaultFilters);
@@SdkGen.exclude(CommonGrants.Models.AppSortBy);
@@SdkGen.exclude(CommonGrants.Models.AppSorting);
@@SdkGen.exclude(CommonGrants.API.Applications);

// Competitions
@@SdkGen.exclude(CommonGrants.Models.OpportunityDetails.competitions);
@@SdkGen.exclude(CommonGrants.Models.CompetitionBase);
@@SdkGen.exclude(CommonGrants.Models.CompetitionStatus);
@@SdkGen.exclude(CommonGrants.Models.CompetitionStatusOptions);
@@SdkGen.exclude(CommonGrants.Models.CompetitionForms);
@@SdkGen.exclude(CommonGrants.Models.CompetitionTimeline);
@@SdkGen.exclude(CommonGrants.API.Competitions);

// Forms, form responses and mappings
@@SdkGen.exclude(CommonGrants.Models.FormBase);
@@SdkGen.exclude(CommonGrants.Models.FormJsonSchema);
@@SdkGen.exclude(CommonGrants.Models.FormUISchema);
@@SdkGen.exclude(CommonGrants.Models.FormResponseBase);
@@SdkGen.exclude(CommonGrants.Models.FormResponseStatus);
@@SdkGen.exclude(CommonGrants.Models.FormResponseStatusOptions);
@@SdkGen.exclude(CommonGrants.Models.MappingSchema);
@@SdkGen.exclude(CommonGrants.Models.MappingFunction);
@@SdkGen.exclude(CommonGrants.Models.MappingConstantFunction);
@@SdkGen.exclude(CommonGrants.Models.MappingFieldFunction);
@@SdkGen.exclude(CommonGrants.Models.MappingSwitchFunction);
@@SdkGen.exclude(CommonGrants.API.Forms);

// Organizations and their change ledger
@@SdkGen.exclude(CommonGrants.Models.OrganizationBase);
@@SdkGen.exclude(CommonGrants.Models.OrgStatus);
@@SdkGen.exclude(CommonGrants.Models.OrgStatusOptions);
// Keep unused OrgRef out of v0.3.0 (`@added(v0_4)` awards pull OrgIds/OrgRefCollection into 0.4.0+)
@@SdkGen.exclude(CommonGrants.Models.OrgRef);
@@SdkGen.exclude(CommonGrants.Models.OrgSocialLinks);
@@SdkGen.exclude(CommonGrants.Models.OrgRelationshipStatus);
@@SdkGen.exclude(CommonGrants.Models.OrgHierarchyKindOptions);
@@SdkGen.exclude(CommonGrants.Models.OrgSuccessionKindOptions);
@@SdkGen.exclude(CommonGrants.Models.OrgRecordKindOptions);
@@SdkGen.exclude(CommonGrants.Models.OrgOtherKindOptions);
@@SdkGen.exclude(CommonGrants.Models.OrgRelationshipT);
@@SdkGen.exclude(CommonGrants.Models.OrgHierarchyRelationship);
@@SdkGen.exclude(CommonGrants.Models.OrgSuccessionRelationship);
@@SdkGen.exclude(CommonGrants.Models.OrgRecordRelationship);
@@SdkGen.exclude(CommonGrants.Models.OrgOtherRelationship);
@@SdkGen.exclude(CommonGrants.Models.OrgRelationships);
@@SdkGen.exclude(CommonGrants.Models.OrgPatchData);
@@SdkGen.exclude(CommonGrants.Models.OrgRevision);
@@SdkGen.exclude(CommonGrants.Models.RevisionStatus);
@@SdkGen.exclude(CommonGrants.Models.RevisionStatusOptions);
@@SdkGen.exclude(CommonGrants.Models.RevisionT);
@@SdkGen.exclude(CommonGrants.Models.Revision);
@@SdkGen.exclude(CommonGrants.Patch);
@@SdkGen.exclude(CommonGrants.API.Organizations);

// Proposals and people
@@SdkGen.exclude(CommonGrants.Models.ProposalBase);
@@SdkGen.exclude(CommonGrants.Models.ProposalOpportunity);
@@SdkGen.exclude(CommonGrants.Models.ProjectTimeline);
@@SdkGen.exclude(CommonGrants.Models.ProposalContacts);
@@SdkGen.exclude(CommonGrants.Models.ProposalOrgs);
@@SdkGen.exclude(CommonGrants.Models.PersonBase);

// Reusable route interfaces. The concrete routes are the `CommonGrants.API.*` namespaces.
@@SdkGen.exclude(CommonGrants.Routes);
