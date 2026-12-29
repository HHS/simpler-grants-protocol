# Client

The `@common-grants/sdk/client` module provides an HTTP client for interacting with CommonGrants-compatible APIs, with built-in authentication, auto-pagination, and environment variable configuration.

## Table of contents <!-- omit in toc -->

- [Quick start](#quick-start)
- [Usage](#usage)
  - [Authentication](#authentication)
  - [Configuration](#configuration)
  - [Opportunity methods](#opportunity-methods)
  - [Award methods](#award-methods)
  - [Pagination](#pagination)
  - [Errors](#errors)
  - [Protocol versions](#protocol-versions)
  - [Experimental versioned client](#experimental-versioned-client)
  - [Low-level HTTP methods](#low-level-http-methods)
- [API reference](#api-reference)
  - [Client class](#client-class)
  - [Opportunities resource](#opportunities-resource)
  - [Awards resource](#awards-resource)
  - [Auth namespace](#auth-namespace)

## Quick start

```ts
import { Client, Auth } from "@common-grants/sdk/client";

const client = new Client({
  baseUrl: "https://api.example.org",
  auth: Auth.apiKey("your-api-key"),
});

const allOpportunities = await client.opportunities.list();
for (const opp of allOpportunities.items) {
  console.log(`${opp.title} (${opp.status.value})`);
}
```

For runnable examples, see the [examples folder](../../examples/), including [list-opportunities.ts](../../examples/list-opportunities.ts), [get-opportunity.ts](../../examples/get-opportunity.ts), and [search-opportunities.ts](../../examples/search-opportunities.ts).

## Usage

### Authentication

The client supports multiple authentication methods via the `Auth` namespace:

```ts
import { Auth } from "@common-grants/sdk/client";

// API Key (default header: X-API-Key)
Auth.apiKey("your-api-key");

// API Key with a custom header name
Auth.apiKey("your-api-key", "X-Custom-Header");

// Bearer token (e.g. a JWT)
Auth.bearer("your-jwt-token");

// No authentication
Auth.none();
```

Pass the chosen method to the client constructor via the `auth` option. If omitted, the client defaults to `Auth.none()`.

### Configuration

```ts
const client = new Client({
  baseUrl: "https://api.example.org", // Required (or set CG_API_BASE_URL env var)
  auth: Auth.apiKey("key"), // Optional: authentication method
  timeout: 30000, // Optional: request timeout in ms (default: 30000)
  pageSize: 100, // Optional: default page size (default: 100)
  maxItems: 1000, // Optional: max items for auto-pagination (default: 1000)
  version: "0.6.0", // Optional: protocol version to request (default: the API's default)
  unconfirmedVersion: "warn", // Optional: "error" | "warn" | "allow" (see Protocol versions)
  onVersionLifecycle: event => {}, // Optional: deprecation and sunset signals; null silences them
});
```

#### Environment variables <!-- omit in toc -->

The config values in this table can be set via environment variables. Explicit constructor values take precedence over environment variables.

| Config     | Environment Variable      | Default    |
| ---------- | ------------------------- | ---------- |
| `baseUrl`  | `CG_API_BASE_URL`         | _required_ |
| `timeout`  | `CG_API_TIMEOUT`          | 30000      |
| `pageSize` | `CG_API_PAGE_SIZE`        | 100        |
| `maxItems` | `CG_API_LIST_ITEMS_LIMIT` | 1000       |
| `version`  | `CG_API_VERSION`          | _unset_    |

### Opportunity methods

The `client.opportunities` namespace provides methods for the CommonGrants opportunities endpoints.

#### List opportunities <!-- omit in toc -->

**`GET /common-grants/opportunities`**

Fetches opportunities with auto-pagination enabled by default:

```ts
// Auto-paginate to fetch all opportunities
const allOpportunities = await client.opportunities.list();
for (const opp of allOpportunities.items) {
  console.log(`${opp.id}: ${opp.title}`);
}

// Auto-paginate with custom limits
const limited = await client.opportunities.list({ maxItems: 500, pageSize: 50 });
```

See also: [list-opportunities.ts](../../examples/list-opportunities.ts)

#### Search opportunities <!-- omit in toc -->

**`POST /common-grants/opportunities/search`**

Searches with text queries and status filters:

```ts
// Search with a text query
const results = await client.opportunities.search({
  query: "education",
});

// Filter by status
const openOpps = await client.opportunities.search({
  statuses: ["open"],
});

// Combine query and statuses
const filtered = await client.opportunities.search({
  query: "community",
  statuses: ["open", "forecasted"],
});
```

Like `list()`, `search()` auto-paginates by default. Pass `page` to fetch a specific page.

See also: [search-opportunities.ts](../../examples/search-opportunities.ts)

#### Get a single opportunity <!-- omit in toc -->

**`GET /common-grants/opportunities/{id}`**

```ts
const opportunity = await client.opportunities.get("123e4567-e89b-12d3-a456-426614174000");
console.log(opportunity.title);
```

`get()` parses the **detail** shape by default (the base opportunity fields
plus `awards` and `competitions`), while `list()` and `search()` stay on the
base (collection) shape:

```ts
// Awards that resulted from this opportunity, as references. Omitted means
// the implementation doesn't publish this link; an empty array means the
// link is published and no awards are known.
if (opportunity.awards?.length) {
  console.log(opportunity.awards.map(award => award.title));
}
```

An award reference isn't dereferenceable through this API. To fetch the full
award record, use `GET /common-grants/awards/{id}` where the server exposes
it; otherwise join on the reference's `identifiers` against your own records.

Pass `schema` to override the default, e.g. `OpportunityBaseSchema` to parse
only the base fields:

```ts
const base = await client.opportunities.get(id, { schema: OpportunityBaseSchema });
```

See also: [get-opportunity.ts](../../examples/get-opportunity.ts)

### Award methods

The `client.awards` namespace provides typed access to the CommonGrants award get, list, and search endpoints.

#### List awards <!-- omit in toc -->

**`GET /common-grants/awards`**

`list()` auto-paginates by default and accepts the same `page`, `pageSize`, `maxItems`, `signal`, and `onParseError` controls as opportunity listing:

```ts
const awards = await client.awards.list({ pageSize: 50, maxItems: 500 });

// Passing page disables auto-pagination and fetches only that page.
const secondPage = await client.awards.list({ page: 2, pageSize: 25 });
```

Each response row is parsed separately. By default, valid rows appear in `items` and invalid rows appear in `errors` with their page-local indexes. Pass `onParseError: "throw"` to raise `BatchParseError` on the first invalid row.

#### Search awards <!-- omit in toc -->

**`POST /common-grants/awards/search`**

`search()` maps `query` to the request's text search and auto-paginates by default. Like `list()`, it parses each row separately and honors `page`, `pageSize`, `maxItems`, `signal`, and `onParseError`:

```ts
const results = await client.awards.search({ query: "research" });

// Fetch one page instead of auto-paginating.
const page2 = await client.awards.search({ query: "research", page: 2, pageSize: 25 });
```

Pass a flat `filters` bag built with the `F.*` helpers. The four standard award filters (`status`, `opportunityId`, `awardDateRange`, and `awardedAmountRange`) are validated against the award default-filter schema and sent as named fields in the request body:

```ts
import { F } from "@common-grants/sdk/extensions";

const awarded = await client.awards.search({
  query: "conservation",
  filters: {
    status: F.in(["awarded"]),
    opportunityId: F.in(["123e4567-e89b-12d3-a456-426614174000"]),
    awardDateRange: F.between("2025-01-01", "2025-12-31"),
    awardedAmountRange: F.between(
      { amount: "0", currency: "USD" },
      { amount: "1000000", currency: "USD" }
    ),
  },
});
```

Any other key is treated as a custom filter and sent under `filters.customFilters`. A plugin that declares `routes.awards.search.filters` validates those registered names against their declared types; ad-hoc and `gov.<system>@<filterName>` namespaced keys pass through with a shape-only check. Invalid standard, registered, or ad-hoc values throw before any request is sent:

```ts
const client = definePlugin({
  routes: { awards: { search: { filters: { program: { filterType: "stringArray" } } } } },
  // ...
}).getClient();

const filtered = await client.awards.search({
  filters: {
    program: F.in(["SBIR"]), // registered custom filter → customFilters
    "gov.usaspending@cfda": F.eq("47.049"), // ad-hoc namespaced key → customFilters
  },
});
```

These route-declared custom filters are distinct from the plugin schema custom fields of [#1246](https://github.com/HHS/simpler-grants-protocol/issues/1246): route filters shape the search request body, while schema custom fields extend the parsed award response.

The corresponding public option types are `AwardSearchOptions` and `AwardCustomFilterBag`.

#### Get a single award <!-- omit in toc -->

**`GET /common-grants/awards/{id}`**

```ts
const award = await client.awards.get("123e4567-e89b-12d3-a456-426614174000");
console.log(award.title);
```

All three award methods accept a compatible Zod schema per call. The schema parses the response and determines the inferred output type:

```ts
import { AwardBaseSchema } from "@common-grants/sdk/schemas";

const AwardWithLabelSchema = AwardBaseSchema.transform(award => ({
  ...award,
  label: `${award.title} (${award.status.value})`,
}));

const award = await client.awards.get(id, { schema: AwardWithLabelSchema });
const awards = await client.awards.list({ schema: AwardWithLabelSchema });
```

The corresponding public option types are `AwardGetOptions` and `AwardListOptions`.

#### Plugin-bound award calls <!-- omit in toc -->

Build a client from a plugin with `plugin.getClient()` to get award methods pre-bound to the plugin's compiled `AwdRecipientIndividual` schema, with no per-call `schema` needed. `get`, `list`, and `search` all parse the nested `recipientIndividual` through that schema by default:

```ts
import { definePlugin } from "@common-grants/sdk/extensions";

const awardPlugin = definePlugin({
  schemas: {
    AwdRecipientIndividual: {
      customFields: {
        tier: { fieldType: "string", description: "Recipient's award tier" },
      },
    },
  },
} as const);

const client = awardPlugin.getClient({ baseUrl: "https://api.example.org" });

const award = await client.awards.get(awardId);
award.recipientIndividual?.customFields?.tier?.value; // typed as string
```

When the plugin declares no `AwdRecipientIndividual` custom fields, award methods fall back to `AwardBaseSchema`. The per-call `schema` option (see [Get a single award](#get-a-single-award) above) takes precedence over the plugin-bound default for that call only. Later calls on the same client keep using the bound schema.

**Client parsing does not invoke source-system transforms.** `get`, `list`, and `search` call `.parse()` on the bound (or per-call) schema directly; they never run a plugin's `toCommon` / `fromCommon`. If a plugin declares transforms, invoke them explicitly on the raw payload. See [Plugin transformations](../extensions/README.md#plugin-transformations) in the extensions guide.

### Pagination

All list and search methods auto-paginate by default, fetching up to `maxItems` (default: 1000) across multiple pages. To control this behavior:

```ts
// Auto-paginate with custom limits
const limited = await client.opportunities.list({ maxItems: 500, pageSize: 50 });

// Fetch a specific page (disables auto-pagination)
const page2 = await client.opportunities.list({ page: 2, pageSize: 10 });

console.log(`Page ${page2.paginationInfo.page} of ${page2.paginationInfo.totalPages}`);
```

The same options work for `search()`:

```ts
const results = await client.opportunities.search({
  query: "research",
  maxItems: 100,
  pageSize: 25,
});
```

### Errors

Every resource method throws an `ApiError` when the API answers with a non-2xx status. It carries the `status`, the response `headers`, and `error`, the parsed [error body](../schemas/README.md#generic-response-schemas) when the response matched `ErrorSchema`. When `error` is present, `err.error.status` is always the HTTP status of the response, even when the body's own `status` is missing or different. A body that isn't a JSON error envelope, such as a proxy's HTML page, leaves `error` undefined and puts the raw text, or the status text, in `message`.

They also throw an `ApiError` when a 2xx response's body isn't valid JSON, such as a sign-in page or an empty body. Its `status` is the 2xx status, `error` is undefined, and `message` names the status and `Content-Type` but never includes the body. On a client pinned to `0.6.0` or later, the version check runs first, so a 2xx page without `CG-Version-Served` throws an `UnconfirmedVersionError` instead, unless `unconfirmedVersion` is `"warn"` or `"allow"` (see [Protocol versions](#protocol-versions)). A 2xx JSON body that doesn't match the schema throws a `ZodError` from `get()` and from `list()`/`search()` with `page` set; in `list()` and `search()`, individual rows that don't parse go to `errors` by default.

```ts
import { ApiError } from "@common-grants/sdk/client";

try {
  const opp = await client.opportunities.get(id);
} catch (err) {
  if (err instanceof ApiError && err.status === 404) {
    return null;
  }
  throw err;
}
```

The version errors below extend `ApiError`, so one `instanceof ApiError` check covers both.

### Protocol versions

Set `version` to pin the protocol version the API serves. The client then sends a `CG-Version` header on every route under `/common-grants/`, except the `/common-grants/versions` discovery route. Custom routes never get the header. Without `version`, no header is sent and the API serves its default version, which can change over time.

```ts
import {
  Client,
  UnconfirmedVersionError,
  VersionError,
  VersionMismatchError,
  VersionUnsupportedError,
} from "@common-grants/sdk/client";

const client = new Client({ baseUrl: "https://api.example.org", version: "0.6.0" });

try {
  const list = await client.opportunities.list({ page: 1 });
} catch (err) {
  if (err instanceof VersionUnsupportedError) {
    // Unsupported or retired: retry with one of err.supported.
    console.log(err.requested, err.scope, err.supported);
  } else if (err instanceof VersionError) {
    // Malformed or conflicting header. Branch on err.code; requested is on VersionMalformedError.
    console.log(err.code, err.supported, err.defaultVersion);
  } else if (err instanceof UnconfirmedVersionError) {
    // The API didn't confirm the version with CG-Version-Served.
    console.log(err.requested);
  } else if (err instanceof VersionMismatchError) {
    // The API answered with a different major or minor version.
    console.log(err.requested, err.served);
  }
}
```

The client checks the `CG-Version-Served` response header on every successful response to a request that sent `CG-Version`. An error response is never checked: version errors throw a `VersionError`, and for any other error resource methods throw an `ApiError` with the real status while the low-level methods return the response.

- A patch difference (`0.6.0` requested, `0.6.2` served) is accepted.
- A different major or minor version throws a `VersionMismatchError`, as does a malformed value (one that isn't `MAJOR.MINOR.PATCH` with no leading zeros, such as `0.6.01`, or is longer than 32 characters) or several values folded into one header (`0.6.0, 0.6.1`).
- A missing or blank header on a successful response to a `/common-grants/` route leaves the version unconfirmed. `unconfirmedVersion` decides what happens:
  - `"error"` throws `UnconfirmedVersionError`. This is the default from `0.6.0`.
  - `"warn"` logs one warning per base URL and version, then reads the response. This is the default before `0.6.0`, because APIs for those versions predate the header.
  - `"allow"` reads the response silently.

  A cross-origin browser request can also hide the header: the API must list `CG-Version-Served` in `Access-Control-Expose-Headers`.

When the API rejects the requested version, the client throws a `VersionError` subclass:

| Class                     | `code`                | Status | Meaning                                           | Extra fields                   |
| ------------------------- | --------------------- | ------ | ------------------------------------------------- | ------------------------------ |
| `VersionMalformedError`   | `version.malformed`   | 400    | The version isn't `MAJOR.MINOR.PATCH`             | `requested`                    |
| `VersionConflictError`    | `version.conflict`    | 400    | The request carried more than one version         | none                           |
| `VersionUnsupportedError` | `version.unsupported` | 406    | The API, or this route, doesn't serve the version | `requested`, `scope`           |
| `VersionRetiredError`     | `version.retired`     | 406    | The version has been retired                      | `requested`, `scope`, `sunset` |

Every `VersionError` is an `ApiError` and also has `code`, `detail`, `supported`, `defaultVersion`, and `discovery` when the API publishes one. The extra fields in the table live only on the subclasses (`VersionMalformedError`, `VersionUnsupportedError`, `VersionRetiredError`), so read them after an `instanceof` check on the subclass, or from `detail` after checking `detail.code`; narrowing `err.code` doesn't narrow the class. `VersionRetiredError` extends `VersionUnsupportedError`, so one check covers both: retry with a version from `supported`.

When a protocol response carries `Deprecation`, `Sunset`, or a `Link` with the `deprecation`, `sunset`, `successor-version`, or `version-history` relation, the client builds a `VersionLifecycleEvent` with the parsed dates and link targets and passes it to `onVersionLifecycle`. The callback may be async; a thrown error or rejected promise is logged and never fails the request. Without a callback, it logs one warning per base URL, served version, and actionable signal (`deprecation`, `sunset`, or `successor-version`), so paginated calls don't repeat it; a `version-history` link alone reaches only a configured callback. Pass `onVersionLifecycle: null` to turn that off. Lifecycle headers are reported for successful responses that pass the version checks above and for error responses other than version errors.

```ts
const client = new Client({
  baseUrl: "https://api.example.org",
  version: "0.5.0",
  onVersionLifecycle: event => {
    metrics.increment("cg.version.deprecated", { version: event.servedVersion });
    console.log(event.signals, event.sunset?.date, event.links["successor-version"]);
  },
});
```

To see which versions the API serves before pinning one, call `getVersions()`. It reads `GET /common-grants/versions` and returns the parsed [discovery document](../schemas/README.md#version-discovery), or `null` when the API doesn't publish one (a 404 means it serves a single version it doesn't advertise). Any other error status, or a 2xx body that isn't JSON, throws an `ApiError`.

```ts
const discovery = await client.getVersions();
if (discovery) {
  console.log(discovery.versions, discovery.defaultVersion);
}
```

### Experimental versioned client

`VersionedClient` reads opportunities with the schemas of one protocol version, so a v0.4 API returns v0.4-shaped data. Anything under experimental may change in any minor release.

```ts
import { VersionedClient } from "@common-grants/sdk/experimental/client";

const client = new VersionedClient({
  baseUrl: "https://api.example.org",
  protocolVersion: "0.4.0",
});

const opp = await client.opportunities.get("ac201443-5480-4e36-9799-a39765225153"); // typed as v0.4 OpportunityDetails
const list = await client.opportunities.list({ page: 1 });
const found = await client.opportunities.search({ query: "education" });

// Read another version through the same client
const latest = await client.forVersion("0.6.0").opportunities.get(opp.id); // typed as v0.6 OpportunityDetails
```

- `protocolVersion` accepts `"0.4"`, `"0.5"`, or `"0.6"`, with or without a patch (`"0.5"` and `"0.5.0"` match the same version). `CG_API_VERSION` is not read.
- With a `protocolVersion`, the client sends it as `CG-Version` (normalized to `MAJOR.MINOR.0`, also exposed as `client.protocolVersion`) and parses with the matching [experimental schemas](../schemas/README.md#experimental-versioned-opportunity-schemas). Return types follow the version you pass.
- Without a `protocolVersion`, the client is unpinned: it sends no `CG-Version`, `client.protocolVersion` is `null`, and it parses with the latest supported schemas, `0.6.0`. A response without `CG-Version-Served` is read silently. One served at another major or minor version is still parsed, with one warning per base URL and served version.
- As a type, `VersionedClient` with no type argument means an unpinned client, the same as `UnpinnedClient`. Write `VersionedClient<"0.6.0">` for a pinned one.
- `client.forVersion(version)` returns a client pinned to another version with the same config and auth, and leaves the original unchanged.
- `client.getVersions()` reads the discovery document, as on `Client`.
- `await client.negotiate()` reads the discovery document and returns a client for the newest version that both the SDK supports and the API lists, matched on major and minor. It throws `VersionNegotiationError` when nothing overlaps; `serverVersions` and `supportedVersions` say why. When the API has no discovery document (404), it returns an `UnpinnedClient` instead, even from a pinned client. Check `protocolVersion` on the result to narrow its types:

  ```ts
  const scoped = await client.negotiate();
  if (scoped.protocolVersion === "0.5.0") {
    const opp = await scoped.opportunities.get(id); // typed as v0.5 OpportunityDetails
  } else if (scoped.protocolVersion === null) {
    const opp = await scoped.opportunities.get(id); // latest types, version not confirmed
  }
  ```

  `negotiate()` checks only the top-level `versions` list. A route with its own entry under `operations` may not serve the negotiated version; calling it then throws `VersionUnsupportedError`, whose `supported` lists the versions that route does serve. To target such a route, read its entry from `getVersions()` and pin a literal version:

  ```ts
  const discovery = await client.getVersions();
  const search = discovery?.operations?.["POST /common-grants/opportunities/search"];
  if (search?.versions.some(v => v.startsWith("0.4."))) {
    const found = await client.forVersion("0.4.0").opportunities.search({ query: "education" });
  }
  ```

- An unsupported version throws at construction or from `forVersion`, listing the supported ones. On a pinned client, version errors, `UnconfirmedVersionError`, and `unconfirmedVersion` behave as described above. `unconfirmedVersion` has no effect while the client is unpinned, but still applies to the clients `forVersion()` and `negotiate()` pin from it. `onVersionLifecycle` applies to both.
- `get`, `list`, and `search` follow the stable resource: `get` throws on a response that doesn't parse, while `list` and `search` auto-paginate unless `page` is set and put rows that don't parse in `errors` (unless `onParseError: "throw"` is set). `search` takes the same flat `filters` bag and throws `FilterError` on an invalid value before sending the request.

### Low-level HTTP methods

For custom endpoints or advanced use cases, the client exposes low-level `get()`, `post()`, and `fetch()` methods. All three attach authentication headers automatically. They also apply the [protocol version](#protocol-versions) handling, so they can throw `VersionError`, `VersionMismatchError`, or `UnconfirmedVersionError` when the request carries `CG-Version`. Other error responses are returned unchanged: these methods don't throw `ApiError`.

```ts
// GET request with query params
const response = await client.get("/custom/endpoint", {
  params: { filter: "value" },
});
const data = await response.json();

// POST request with body
const response = await client.post("/custom/endpoint", {
  field: "value",
});

// Raw fetch for full control
const response = await client.fetch("/custom/endpoint", {
  method: "PUT",
  body: JSON.stringify({ field: "value" }),
});
```

## API reference

### Client class

| Method                                             | Description                                                                                        |
| -------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| [`new Client(config)`](./client.ts)                | Creates a new client instance. Resolves config from constructor options and environment variables. |
| [`client.get(path, options?)`](./client.ts)        | Authenticated GET request. Accepts optional query `params` and `signal`.                           |
| [`client.post(path, body, options?)`](./client.ts) | Authenticated POST request. JSON-stringifies the body automatically.                               |
| [`client.fetch(path, init?)`](./client.ts)         | Lowest-level method. Delegates to native `fetch` with auth and version headers and timeout.        |
| [`client.getVersions(options?)`](./client.ts)      | Reads `GET /common-grants/versions`. Returns the parsed discovery document, or `null` on 404.      |
| [`client.fetchMany(path, options?)`](./client.ts)  | Auto-paginating fetch. Aggregates items across pages up to `maxItems`. Supports both GET and POST. |

### Opportunities resource

| Method                                                                   | Route                                      | Description                                                                                                                                                   |
| ------------------------------------------------------------------------ | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`client.opportunities.get(id, options?)`](./resources/opportunities.ts) | `GET /common-grants/opportunities/{id}`    | Fetch a single opportunity by ID, parsed as the detail shape (base fields plus `awards`/`competitions`) by default. Accepts an optional `schema` to override. |
| [`client.opportunities.list(options?)`](./resources/opportunities.ts)    | `GET /common-grants/opportunities`         | List opportunities with auto-pagination. Pass `page` to fetch a specific page instead.                                                                        |
| [`client.opportunities.search(options?)`](./resources/opportunities.ts)  | `POST /common-grants/opportunities/search` | Search with text query, status filters, and auto-pagination.                                                                                                  |

### Awards resource

| Method                                                     | Route                               | Description                                                                                                  |
| ---------------------------------------------------------- | ----------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| [`client.awards.get(id, options?)`](./resources/awards.ts) | `GET /common-grants/awards/{id}`    | Fetch a single award by ID. Accepts an optional compatible schema that determines the parsed output type.    |
| [`client.awards.list(options?)`](./resources/awards.ts)    | `GET /common-grants/awards`         | List awards with auto-pagination. Pass `page` for one page or `onParseError: "throw"` for fail-hard parsing. |
| [`client.awards.search(options?)`](./resources/awards.ts)  | `POST /common-grants/awards/search` | Search awards with a text query, standard and custom filters, and auto-pagination.                           |

### Auth namespace

| Method                                   | Description                                          |
| ---------------------------------------- | ---------------------------------------------------- |
| [`Auth.apiKey(key, header?)`](./auth.ts) | API key authentication. Default header: `X-API-Key`. |
| [`Auth.bearer(token)`](./auth.ts)        | Bearer token authentication.                         |
| [`Auth.none()`](./auth.ts)               | No authentication.                                   |
