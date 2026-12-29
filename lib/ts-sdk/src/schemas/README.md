# Schemas

The `@common-grants/sdk/schemas` module provides [Zod](https://zod.dev/) schemas for validating and parsing CommonGrants data. Use these schemas to validate JSON from APIs, files, or any external source and convert it into typed TypeScript objects.

The `@common-grants/sdk/types` and `@common-grants/sdk/constants` modules complement the schemas by exporting inferred TypeScript types and runtime enum constants, respectively.

## Table of contents <!-- omit in toc -->

- [Quick start](#quick-start)
- [Usage](#usage)
  - [Validation](#validation)
  - [Type safety](#type-safety)
  - [Opportunity model](#opportunity-model)
  - [Award contracts](#award-contracts)
  - [Opportunity base vs detail](#opportunity-base-vs-detail)
  - [Generic response schemas](#generic-response-schemas)
  - [Version discovery](#version-discovery)
  - [Experimental versioned opportunity schemas](#experimental-versioned-opportunity-schemas)
- [API reference](#api-reference)
  - [Base schemas](#base-schemas)
  - [Types](#types)
  - [Constants](#constants)

## Quick start

```ts
import { OpportunityBaseSchema } from "@common-grants/sdk/schemas";

const opportunity = OpportunityBaseSchema.parse({
  id: "ac201443-5480-4e36-9799-a39765225153",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: "open" },
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
});

console.log(opportunity.title); // "Test Opportunity"
console.log(opportunity.createdAt.getFullYear()); // 2025
```

## Usage

### Validation

#### Strict validation with `parse()` <!-- omit in toc -->

`parse()` returns a fully typed object on success or throws a `ZodError` on failure:

```ts
import * as Schemas from "@common-grants/sdk/schemas";
import * as Types from "@common-grants/sdk/types";

const oppData = {
  id: "ac201443-5480-4e36-9799-a39765225153",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: "open" },
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
};

const opportunity: Types.OpportunityBase = Schemas.OpportunityBaseSchema.parse(oppData);
console.log(opportunity.title);
console.log(opportunity.createdAt.getFullYear());
```

Which prints:

```
Test Opportunity
2025
```

#### Graceful error handling with `safeParse()` <!-- omit in toc -->

`safeParse()` returns a result object instead of throwing, making it easier to handle validation errors:

```ts
import * as Schemas from "@common-grants/sdk/schemas";

const invalidOppData = {
  id: "invalid-id",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: "invalid-status" },
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
};

const result = Schemas.OpportunityBaseSchema.safeParse(invalidOppData);
if (!result.success) {
  console.error(result.error.message);
} else {
  console.log("Validation successful");
}
```

Which prints:

```json
[
  {
    "validation": "uuid",
    "code": "invalid_string",
    "message": "Invalid uuid",
    "path": ["id"]
  },
  {
    "received": "invalid-status",
    "code": "invalid_enum_value",
    "options": ["forecasted", "open", "closed", "custom"],
    "path": ["status", "value"],
    "message": "Invalid enum value. Expected 'forecasted' | 'open' | 'closed' | 'custom', received 'invalid-status'"
  }
]
```

### Type safety

Import TypeScript types from `@common-grants/sdk/types` for type annotations, and runtime constants from `@common-grants/sdk/constants` for type-safe comparisons instead of magic strings:

```ts
import type { OpportunityBase, OppStatus } from "@common-grants/sdk/types";
import { OppStatusOptions } from "@common-grants/sdk/constants";

function processOpportunity(opp: OpportunityBase): void {
  console.log(opp.title);

  // Use constants instead of magic strings for better type safety
  if (opp.status.value === OppStatusOptions.open) {
    console.log("Opportunity is open");
  }

  // Type-safe status handling
  const statusLabel = getStatusLabel(opp.status);
  console.log(statusLabel);
}

function getStatusLabel(status: OppStatus): string {
  switch (status.value) {
    case OppStatusOptions.open:
      return "Currently accepting applications";
    case OppStatusOptions.closed:
      return "Not accepting applications";
    case OppStatusOptions.forecasted:
      return "Coming soon";
    default:
      return "Unknown status";
  }
}

// Example usage
const opp: OpportunityBase = {
  id: "123",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: OppStatusOptions.open },
  createdAt: new Date(),
  lastModifiedAt: new Date(),
};
processOpportunity(opp);
```

Which prints:

```
Test Opportunity
Opportunity is open
Currently accepting applications
```

### Opportunity model

`OpportunityBaseSchema` carries two Core v0.5 fields backed by the shared
reference schemas: `funders`, an `OrgRefCollectionSchema` with one required
`primary` organization plus any others keyed by role, and `identifiers`, an
`OppIdsSchema` sealed to the opportunity's base registries (`opp:us:fon`,
`opp:us:aln`) alongside `systemId` and `otherIds`:

```ts
import { OpportunityBaseSchema } from "@common-grants/sdk/schemas";

const opportunity = OpportunityBaseSchema.parse({
  id: "123e4567-e89b-12d3-a456-426614174000",
  title: "Sample Grant Opportunity",
  status: { value: "open" },
  description: "A sample grant opportunity for testing",
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
  funders: {
    primary: { id: "123e4567-e89b-12d3-a456-426614174000", name: "Primary Organization" },
    otherOrgs: {
      fiscalSponsor: { id: "123e4567-e89b-12d3-a456-426614174000", name: "Fiscal Sponsor" },
    },
  },
  identifiers: {
    "opp:us:fon": { registry: { code: "opp:us:fon" }, id: "FON-0001" },
    "opp:us:aln": { registry: {}, id: "93.123" },
  },
});

console.log(opportunity.funders?.primary.name); // "Primary Organization"
console.log(opportunity.identifiers?.["opp:us:fon"]?.id); // "FON-0001"
```

Unlike the model's other optional fields, which stay `.nullish()` pending
[#1192](https://github.com/HHS/simpler-grants-protocol/issues/1192), `funders`
and `identifiers` are `.optional()`: they may be omitted, but `null` is
rejected. A `funders` object without `primary`, or an `identifiers` object with
a top-level key outside the registered registries, is also rejected.

### Award contracts

The SDK exports runtime validators for Core v0.5 award models and the list,
read, and search route contracts. These are schemas and types only; an awards
client resource is not available yet.

The canonical award model is `AwardBaseSchema`. The `AwardBase` type is inferred
from it, and `Award` is a convenience alias for the same type:

```ts
import { AwardBaseSchema } from "@common-grants/sdk/schemas";
import { AwdStatusOptions } from "@common-grants/sdk/constants";
import type { Award } from "@common-grants/sdk/types";

const award: Award = AwardBaseSchema.parse({
  id: "123e4567-e89b-42d3-a456-426614174000",
  title: "Community Health Center Grant",
  description: "Supports community health center improvements.",
  status: { value: AwdStatusOptions.awarded },
  createdAt: "2026-03-01T00:00:00Z",
  lastModifiedAt: "2026-06-01T00:00:00Z",
  identifiers: {
    "awd:us:fain": {
      registry: { code: "awd:us:fain" },
      id: "FAIN-001",
    },
  },
  opportunity: {
    id: "018f2e77-3a4b-4c1d-9e2f-abcdef123456",
    title: "Health Center Capital Improvement Program",
  },
  recipientIndividual: {
    name: { firstName: "Taylor", lastName: "Grant" },
    customFields: {
      programArea: {
        name: "programArea",
        fieldType: "string",
        value: "Healthcare Innovation",
      },
    },
  },
});

console.log(award.createdAt.toISOString()); // "2026-03-01T00:00:00.000Z"
console.log(JSON.stringify(award)); // Dates return to protocol wire strings
```

`createdAt` and `lastModifiedAt` accept UTC date-time strings or valid `Date`
objects and parse to `Date`. Event date fields such as
`keyDates.awardDate.date` accept `YYYY-MM-DD` strings or valid `Date` objects,
parse to `Date`, and serialize back to `YYYY-MM-DD`. Award-date filter values
remain protocol strings: either `YYYY-MM-DD` or an ISO date-time with an offset.
Invalid `Date` objects are rejected.

For award-specific schemas, an optional property may be omitted; `null` is not
a substitute for omission unless the referenced schema explicitly permits it.
Award objects are sealed, and custom fields are supported on
`recipientIndividual.customFields`, not at the award root. That record may use
arbitrary keys, but every value must satisfy `CustomFieldSchema`. The recipient
schema is also registered with `withCustomFields()` and the plugin extension
framework as `AwdRecipientIndividual`.

The award schemas currently inherit two shared-model parity dependencies tracked
by [#1192](https://github.com/HHS/simpler-grants-protocol/issues/1192): event
variants and `CustomFieldSchema` accept `null` for some optional metadata and do
not yet reject every unknown nested key that the emitted Core contract rejects.
The award-specific route envelopes avoid the analogous shared pagination and
sorting differences by using protocol-exact concrete validators.

Award filters have two intentionally different object policies:

- `AwdDefaultFiltersSchema` is open. Alongside its named fields, it accepts and
  preserves additional root keys whose values satisfy `DefaultFilterSchema`.
- `AwdFiltersSchema` is sealed. Its root accepts only the named award filters
  and `customFilters`; implementation-defined filters belong inside the open
  `customFilters` record.

Use the concrete route schemas when validating award API traffic:

```ts
import {
  AwardsListRequestSchema,
  AwardGetRequestSchema,
  AwdSearchRequestSchema,
  AwardResponseSchema,
  AwardsListResponseSchema,
  AwardsSortedResponseSchema,
  AwardsFilteredResponseSchema,
} from "@common-grants/sdk/schemas";

AwardsListRequestSchema.parse({}); // { page: 1, pageSize: 100 }
AwardGetRequestSchema.parse({
  awdId: "123e4567-e89b-42d3-a456-426614174000",
});
AwdSearchRequestSchema.parse({
  filters: {
    status: { operator: "in", value: ["awarded"] },
    customFilters: {
      serviceArea: { operator: "eq", value: "rural" },
    },
  },
  sorting: { sortBy: "lastModifiedAt", sortOrder: "desc" },
  pagination: {}, // defaults to page 1 with 100 items
});
```

The response schemas above require status `200` and validate embedded awards
plus pagination, sorting, and filtering metadata. `NotFoundSchema` validates
the read route's not-found response.

### Opportunity base vs detail

`OpportunityBaseSchema` validates list/search rows. `OpportunityDetailsSchema`
additionally validates the fields only a single-item read returns: `awards`
(validated against `AwdRefSchema`) and `competitions`.

```ts
import { OpportunityDetailsSchema } from "@common-grants/sdk/schemas";

const opportunity = OpportunityDetailsSchema.parse({
  id: "ac201443-5480-4e36-9799-a39765225153",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: "open" },
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
  awards: [{ id: "018f2e77-3a4b-4c1d-9e2f-abcdef123456", title: "Community Health Center Grant" }],
});
```

`awards` entries are validated; an omitted `awards` key means the implementation
does not publish the link for this record, while an empty array means the link
is published with no awards yet. `null` is rejected: only omission or an array
are valid. Entries carry no ordering guarantee, and a reference is not
dereferenceable through this API.

`competitions` is preserved on the parsed result but not deeply validated:
`CompetitionBase` is not yet modeled in the SDK, so entries pass through as
opaque values rather than being dropped. Full validation is deferred to a
dedicated competitions ticket.

`OpportunityDetailsSchema` is built as `OpportunityBaseSchema.and(...)`, an
intersection rather than an extended object, so it is not an independently
extensible unit: custom fields are declared once, on the base, and flow
through the intersection automatically.

### Generic response schemas

The SDK provides generic (parameterized) schemas for validating common API response shapes. Pass any item schema to create a typed response validator:

```ts
import { PaginatedSchema, OpportunityBaseSchema } from "@common-grants/sdk/schemas";

// Create a paginated response schema for opportunities
const PaginatedOpportunitiesSchema = PaginatedSchema(OpportunityBaseSchema);

// Validate a paginated API response
const paginatedResponse = PaginatedOpportunitiesSchema.parse({
  status: 200,
  message: "Success",
  items: [
    {
      id: "ac201443-5480-4e36-9799-a39765225153",
      title: "Test Opportunity 1",
      description: "This is a test opportunity",
      status: { value: "open" },
      createdAt: "2025-01-01T00:00:00Z",
      lastModifiedAt: "2025-01-01T00:00:00Z",
    },
    {
      id: "bc201443-5480-4e36-9799-a39765225154",
      title: "Test Opportunity 2",
      description: "Another test opportunity",
      status: { value: "open" },
      createdAt: "2025-01-02T00:00:00Z",
      lastModifiedAt: "2025-01-02T00:00:00Z",
    },
  ],
  paginationInfo: {
    page: 1,
    pageSize: 20,
    totalItems: 100,
    totalPages: 5,
  },
});

console.log(
  `Page ${paginatedResponse.paginationInfo.page} of ${paginatedResponse.paginationInfo.totalPages}`
);
console.log(`Found ${paginatedResponse.items.length} opportunities`);
```

Which prints:

```
Page 1 of 5
Found 2 opportunities
```

Other generic response schemas include `OkSchema(T)`, `SortedSchema(T)`, `FilteredSchema(T, F)`, `CreatedSchema(T)`, and error schemas like `ErrorSchema`, `UnauthorizedSchema`, and `NotFoundSchema`. See the [responses source](./zod/responses.ts) for the full list.

### Version discovery

Protocol v0.6.0 adds `GET /common-grants/versions`, which lists the protocol versions an API serves. A client usually calls it first, before it knows which version to request. The response carries the discovery model under `data`, so parse the full body with `OkSchema(VersionDiscoverySchema)`, or its `data` with `VersionDiscoverySchema`:

```ts
import { VersionDiscoverySchema } from "@common-grants/sdk/schemas";

const discovery = VersionDiscoverySchema.parse({
  versions: ["0.3.0", "0.4.0", "0.5.0"],
  defaultVersion: "0.4.0",
  upcomingDefault: { version: "0.5.0", date: "2027-03-01T00:00:00Z" },
  deprecated: {
    "0.3.0": { deprecation: "2026-12-01T00:00:00Z", sunset: "2027-06-01T00:00:00Z" },
  },
});

console.log(discovery.defaultVersion); // "0.4.0"
console.log(discovery.deprecated?.["0.3.0"].sunset?.getUTCFullYear()); // 2027
```

Unlike other core models, the discovery models accept fields they don't declare, so a server can add discovery fields without breaking older clients. `VersionDiscoverySchema`, `OperationVersionsSchema`, `UpcomingDefaultSchema` and `VersionRetirementSchema` keep those fields on the parsed output instead of rejecting them. The protocol requires each key of `deprecated` to be one of `versions`, written exactly as it appears there; the schema checks only that each key is a well-formed protocol version (`ProtocolVersionSchema`, such as `0.3.0`). Likewise, `defaultVersion` and `upcomingDefault.version` should be one of `versions`, but the schemas don't enforce it. Datetime fields accept any RFC 3339 form, including offsets such as `+00:00`, and parse to a `Date`. To check whether the version you request is deprecated, compare only the major and minor: a client requesting `0.3.0` from a server hosting `0.3.1` finds its entry under `0.3.1`. Routes that serve different versions from the API-wide values are listed in `operations`, keyed by method and path, such as `GET /common-grants/forms/{formId}`. To fetch and parse the document from an API, use [`client.getVersions()`](../client/README.md#protocol-versions).

### Experimental versioned opportunity schemas

> [!WARNING]
> Anything under `@common-grants/sdk/experimental/*` is experimental and may change in any minor release.

The unversioned `@common-grants/sdk/schemas` track the latest protocol version. To validate an opportunity against the exact protocol version that served it, import that version's schemas:

| Import path                                    | Protocol version |
| ---------------------------------------------- | ---------------- |
| `@common-grants/sdk/experimental/schemas/v0.3` | `0.3.0`          |
| `@common-grants/sdk/experimental/schemas/v0.4` | `0.4.0`          |
| `@common-grants/sdk/experimental/schemas/v0.5` | `0.5.0`          |
| `@common-grants/sdk/experimental/schemas/v0.6` | `0.6.0`          |

Each path is backed by generated schemas from Core (`0.3.0`–`0.6.0`) in `src/schemas/generated/` and exports `OpportunityBaseSchema`, `OpportunityDetailsSchema`, `OppRefSchema`, the field and reference schemas they use, and an inferred type for each. Version boundaries follow the protocol: `v0.3` and `v0.4` have no opportunity `identifiers`, `funders`, or `awards`, and drop unknown properties (including `identifiers` on `OppRef`); `v0.5` adds them; `v0.6` adds version discovery models while keeping the same opportunity shapes.

How the generated schemas behave:

- **`null` on optional properties** reads as unset: it parses to `undefined` and is omitted on write (per [ADR 0033](https://commongrants.org/governance/adr/0033-sdk-versioning/)). The exceptions are optional properties with a default (`page` and `pageSize` on `PaginatedBodyParams`, `isMobile` on `Phone`), which still reject `null`.
- **Unknown keys** are stripped by closed models. `OppDefaultFilters` and `AwdDefaultFilters` keep those whose value is a valid filter and reject the rest. In `v0.6`, any unknown key is kept by the version discovery models (`VersionDiscovery`, `OperationVersions`, `UpcomingDefault`, `VersionRetirement`) and version error details (`VersionMalformedDetail`, `VersionConflictDetail`, `VersionUnsupportedDetail`, `VersionRetiredDetail`).
- **`competitions`** is stripped from `OpportunityDetails`, because Core's `sdkgen.tsp` excludes it.

The hand-written experimental schemas in `0.10.0` differed:

- Reference, identifier, money, funding, applicant-type and timeline models rejected unknown keys.
- Most optional fields kept `null`, and `identifiers`, `funders` and `awards` rejected it.
- `OpportunityDetails` kept `competitions`, unvalidated.
- Some exports had other names: `ISODateSchema`, `ISOTimeSchema` and `SamUeiSchema` are now `IsoDateSchema`, `IsoTimeSchema` and `SamUEISchema`, and enums end in `Schema` instead of `Enum`. `OpportunityDetailFieldsSchema` and `UTCDateTimeSchema` are gone; timestamps use inline `z.iso.datetime({ offset: true })`.

Unlike the unversioned schemas, the versioned schemas keep dates and times as validated ISO 8601 strings instead of `Date` objects, so parsed values stay plain JSON:

- dates (`YYYY-MM-DD`) use `z.iso.date()`
- times are plain clock times (`HH:MM[:SS[.fff]]`, no UTC offset) and use `z.iso.time()`
- timestamps must carry an offset (`Z` or `+05:00`) and use `z.iso.datetime({ offset: true })`, preserving the input offset verbatim rather than normalizing to `Z` (parse as instants when comparing or sorting)

```ts
import {
  OpportunityBaseSchema,
  type OpportunityBase,
} from "@common-grants/sdk/experimental/schemas/v0.5";

const opportunity: OpportunityBase = OpportunityBaseSchema.parse({
  id: "ac201443-5480-4e36-9799-a39765225153",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: "open" },
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
});

console.log(typeof opportunity.createdAt); // "string"
```

## API reference

### Base schemas

All Zod schemas are exported from `@common-grants/sdk/schemas`. See the [schemas index](./zod/index.ts) for the full list, organized by module:

- [**Fields**](./zod/fields.ts): `EventSchema`, `MoneySchema`, `CustomFieldSchema`, `SystemMetadataSchema`
- [**Identifiers**](./zod/identifiers.ts): `IdentifierSchema`, `SystemIdSchema`, `IdentifierCollectionSchema`, `IdentifierStatusEnum`
- [**References**](./zod/references.ts): `AppRefSchema`; organization EIN, UEI, and DUNS identifier schemas; organization collections; opportunity FON and ALN identifier schemas; `OppRefSchema`
- [**Awards**](./zod/awards.ts): `AwardBaseSchema`, award status, funding, timeline, FAIN identifier, reference, individual-recipient, filter, and sorting schemas
- [**Award routes**](./zod/award-routes.ts): `AwardsListRequestSchema`, `AwardGetRequestSchema`, `AwdSearchRequestSchema`, `AwardResponseSchema`, `AwardsListResponseSchema`, `AwardsSortedResponseSchema`, `AwardsFilteredResponseSchema`
- [**Models**](./zod/models.ts): `OpportunityBaseSchema`, `OpportunityDetailsSchema`, `OpportunityDetailFieldsSchema`, `OppStatusSchema`, `OppFundingSchema`, `OppTimelineSchema`, `ApplicantTypeSchema`, `OppSortingSchema`, `OppFiltersSchema`
- [**Filters**](./zod/filters.ts): String, number, date, and money comparison/range/array filters
- [**Responses**](./zod/responses.ts): `OkSchema`, `PaginatedSchema`, `SortedSchema`, `FilteredSchema`, `CreatedSchema`, `ErrorSchema`, `UnauthorizedSchema`, `NotFoundSchema`
- [**Pagination**](./zod/pagination.ts): `PaginatedBodyParamsSchema`, `PaginatedResultsInfoSchema`
- [**Sorting**](./zod/sorting.ts): `SortedResultsInfoSchema`
- [**Discovery**](./zod/discovery.ts): `VersionDiscoverySchema`, `OperationVersionsSchema`, `UpcomingDefaultSchema`, `VersionRetirementSchema`
- [**Version errors**](./zod/version-errors.ts): `VersionErrorDetailSchema`, `VersionErrorResponseSchema`, the four per-code detail schemas, `VersionErrorScopeEnum`
- [**Types**](./zod/types.ts): scalar schemas, including `ProtocolVersionSchema`, `UuidSchema` and the date and time schemas

### Types

All TypeScript types are inferred from schemas using `z.infer<>` and exported from `@common-grants/sdk/types`. See [types.ts](../types.ts) for the full list, including:

- Model types: `OpportunityBase`, `OpportunityDetails`, `OppStatus`, `OppFunding`, `OppTimeline`
- Award model types: `AwardBase` (`Award` is an alias), `AwdStatus`, `AwdFunding`, `AwdTimeline`, `AwdRecipientIndividual`, `AwdSorting`, `AwdDefaultFilters`, `AwdFilters`
- Identifier and reference types: `Identifier`, `SystemId`, `IdentifierCollection`, `AwdIdFain`, `AwdIds`, `AwdRef`, `AppRef`, organization identifiers/references, and opportunity identifiers/references
- Field types: `Event`, `Money`, `CustomField`
- Response types: `Ok<T>`, `Paginated<T>`, `Sorted<T>`, `Filtered<T, F>`
- Award route types: `AwardsListRequest`, `AwardGetRequest`, `AwdSearchRequest`, `AwardResponse`, `AwardsListResponse`, `AwardsSortedResponse`, `AwardsFilteredResponse`
- Opportunity request types: `OppFilters`, `OppSearchRequest`
- Version discovery types: `VersionDiscovery`, `OperationVersions`, `UpcomingDefault`, `VersionRetirement`, `ProtocolVersion`
- Version error types: `VersionErrorDetail`, `VersionErrorResponse`, `VersionErrorScope`

### Constants

Runtime enum constants are exported from `@common-grants/sdk/constants`. See [constants.ts](../constants.ts) for the full list, including:

- `OppStatusOptions`: `open`, `closed`, `forecasted`, `custom`
- `AwdStatusOptions`: `awarded`, `completed`, `cancelled`, `custom`
- `AwdSortBy`: award sort field values
- `IdentifierStatus`: `active`, `archived`
- `ApplicantTypeOptions`: applicant type values
- `OppSortBy`: sort field values
- Filter operators: `EquivalenceOperator`, `ComparisonOperator`, `ArrayOperator`, `StringOperator`, `RangeOperator`
