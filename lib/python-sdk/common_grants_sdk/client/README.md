# CommonGrants HTTP Client

The CommonGrants HTTP Client provides a type-safe, Pythonic interface for interacting with CommonGrants Protocol-compliant APIs. It handles authentication, request/response parsing, and pagination automatically.

## Table of contents <!-- omit in toc -->

- [Quick start](#quick-start)
- [Usage](#usage)
  - [Authentication](#authentication)
  - [Configuration](#configuration)
  - [Opportunity methods](#opportunity-methods)
  - [Award methods](#award-methods)
  - [Pagination](#pagination)
  - [Protocol versions](#protocol-versions)
  - [Experimental versioned client](#experimental-versioned-client)
  - [Low-level HTTP methods](#low-level-http-methods)
  - [Handling errors](#handling-errors)
- [API reference](#api-reference)
  - [Client class](#client-class)
  - [Opportunities resource](#opportunities-resource)
  - [Awards resource](#awards-resource)
  - [Auth class](#auth-class)
- [See Also](#see-also)

## Quick start

```python
from common_grants_sdk.client import Client, Auth
from common_grants_sdk.client.config import Config

config = Config(base_url="https://api.example.org", api_key="YOUR_API_KEY")
client = Client(config=config, auth=Auth.api_key("YOUR_API_KEY"))

response = client.opportunities.list()
for opp in response.items:
    print(f"{opp.title} ({opp.status.value})")
```

## Usage

### Authentication

The client supports these authentication methods via the `Auth` class:

```python
from common_grants_sdk.client import Auth

# API key (header: X-API-Key)
Auth.api_key("your-api-key")

# Bearer token (e.g. a JWT)
Auth.bearer("your-jwt-token")

# No credentials, for version discovery and public APIs
Auth.none()
```

Pass the chosen method to the `Client` constructor via the `auth` argument. If omitted, the client defaults to `Auth.api_key` using the key from `Config`, or `Auth.none()` when `Config` has no key.

### Configuration

```python
from common_grants_sdk.client import Client, Auth
from common_grants_sdk.client.config import Config

config = Config(
    base_url="https://api.example.org",  # Required (or set CG_API_BASE_URL env var)
    api_key="my-api-key",                # Optional (or set CG_API_KEY env var); omit for no credentials
    timeout=10.0,                        # Optional: request timeout in seconds (default: 10.0)
    page_size=100,                       # Optional: default page size (default: 100)
    list_items_limit=1000,               # Optional: max items for auto-pagination (default: 1000)
    version="0.6.0",                     # Optional: protocol version to request (default: the API's default)
    unconfirmed_version="warn",          # Optional: "error" | "warn" | "allow" (see Protocol versions)
    on_version_lifecycle=handle_event,   # Optional: deprecation and sunset signals; False silences them
)
client = Client(config=config, auth=Auth.api_key("my-api-key"))
```

#### Configuration Priority

Configuration values are resolved in this order (highest to lowest priority):

1. Explicit parameters passed to `Config()`
2. Environment variables
3. Default values

#### Environment variables <!-- omit in toc -->

The config values in this table can be set via environment variables. Explicit constructor values take precedence over environment variables.

| Config | Environment Variable | Default |
|---|---|---|
| `base_url` | `CG_API_BASE_URL` | _required_ |
| `api_key` | `CG_API_KEY` | _unset_ (no credentials) |
| `timeout` | `CG_API_TIMEOUT` | `10.0` |
| `page_size` | `CG_API_PAGE_SIZE` | `100` |
| `list_items_limit` | `CG_API_LIST_ITEMS_LIMIT` | `1000` |
| `version` | `CG_API_VERSION` | _unset_ |

> **Note:** "required" means the value must be provided either as a constructor argument or via the env var. If neither is set, `Config()` raises `ValueError`.

### Opportunity methods

The `client.opportunities` namespace provides methods for the CommonGrants opportunities endpoints.

#### List opportunities <!-- omit in toc -->

**`GET /common-grants/opportunities`**

```python
# Fetch all opportunities (auto-paginates)
response = client.opportunities.list()
for opp in response.items:
    print(f"{opp.id}: {opp.title}")

# Fetch a specific page
response = client.opportunities.list(page=1, page_size=20)
print(f"Page {response.pagination_info.page} of {response.pagination_info.total_pages}")
```

#### Search opportunities <!-- omit in toc -->

**`POST /common-grants/opportunities/search`**

```python
from common_grants_sdk.schemas.pydantic import OppStatusOptions

# Search with a text query and status filter
response = client.opportunities.search(
    search="community health",
    status=[OppStatusOptions.OPEN],
)
for opp in response.items:
    print(opp.title)
```

#### Get a single opportunity <!-- omit in toc -->

**`GET /common-grants/opportunities/{id}`**

```python
opportunity = client.opportunities.get("123e4567-e89b-12d3-a456-426614174000")
print(opportunity.title)
print(opportunity.status.value)
for award_ref in opportunity.awards or []:
    print(award_ref.id, award_ref.title)
```

`get` returns the detail form, `OpportunityDetails`: the opportunity plus `awards`, references to the awards it resulted in (see [Opportunity details and related awards](../schemas/README.md#opportunity-details-and-related-awards) for what omitted, empty and `null` mean). On a client from `plugin.get_client(...)` whose plugin registers `OpportunityBase[OpportunityFields]`, `get` returns `OpportunityDetails[OpportunityFields]`, so the plugin's custom fields stay typed; plugin authors register nothing extra. `list` and `search` keep returning the registered base model.

A `schema=` argument is used exactly as given and replaces the detail default. `schema=OpportunityBase[OpportunityFields]` returns the base model and drops `awards`; `schema=OpportunityDetails[OpportunityFields]` keeps them. Malformed awards raise pydantic's `ValidationError` from `get`; a `null` `awards` reads as omitted. On `list` and `search`, an explicit detail schema reports a bad row as a per-row parse error, like any other invalid row.

### Award methods

The `client.awards` namespace provides methods for the CommonGrants awards endpoints. Each call parses into, in order of precedence:

1. the per-call `schema=`, when given (any `AwardBase` model, such as one with [typed recipient custom fields](../schemas/README.md#awards));
2. otherwise the plugin's award model, for a client from `plugin.get_client()`: `AwardBase` composed with the plugin's `AwdRecipientIndividual` schema;
3. otherwise `AwardBase`, for a directly built client or a plugin that registers no recipient.

Award custom fields live on the individual recipient. A plugin that registers them gives every `get`, `list` and `search` result typed access, with no `schema=` argument:

```python
from typing import Optional

from common_grants_sdk.extensions import (
    CustomField, CustomFieldSet, PluginMeta, PluginSchemas, define_plugin, schema,
)
from common_grants_sdk.schemas.pydantic.models import AwardBase, AwdRecipientIndividual


class RecipientFields(CustomFieldSet):
    scholarship_year: Optional[CustomField[int]] = None


plugin = define_plugin(
    PluginSchemas(
        AwdRecipientIndividual=schema(
            common_schema=AwdRecipientIndividual[RecipientFields]
        )
    ),
    meta=PluginMeta(name="Example", source_system="example"),
)
client = plugin.get_client(config)

award = client.awards.get(award_id)  # AwardBase[AwdRecipientIndividual[RecipientFields]]
recipient = award.recipient_individual
if recipient is not None and recipient.custom_fields is not None:
    year = recipient.custom_fields.scholarship_year
    if year is not None:
        print(year.value)  # typed as int

base = client.awards.get(award_id, schema=AwardBase)  # override: plain AwardBase
```

The client only validates responses; it never runs a plugin's `to_common` / `from_common` transforms. Recipient custom fields (a schema extension, on the data returned) are independent of custom award filters (a route extension, on the search request sent, below). See the [extensions guide](../extensions/README.md#award-recipient-custom-fields) for registering source schemas, mappings and transforms.

#### List awards <!-- omit in toc -->

**`GET /common-grants/awards`**

```python
# Fetch all awards (auto-paginates)
response = client.awards.list()
for award in response.items:
    print(f"{award.id}: {award.title}")

# Fetch a specific page
response = client.awards.list(page=1, page_size=20)
```

#### Search awards <!-- omit in toc -->

**`POST /common-grants/awards/search`**

Pass the four standard award filters by their snake_case names; the client sends their camelCase wire names (`opportunityId`, `awardDateRange`, `awardedAmountRange`). Any other key is a custom filter, sent under `customFilters` exactly as named.

```python
from common_grants_sdk.extensions import f

response = client.awards.search(
    search="research",
    filters={
        "status": f.in_(["awarded"]),
        "opportunity_id": f.in_(["00000000-0000-4000-8000-000000000001"]),
        "award_date_range": f.between("2026-01-01", "2026-12-31"),
        "awarded_amount_range": f.between(
            {"amount": "10000", "currency": "USD"},
            {"amount": "500000", "currency": "USD"},
        ),
        "experimental_tag": f.eq("pilot"),  # ad-hoc custom filter
    },
)
for award in response.items:
    print(award.title)
```

Filters are validated before the request is sent: the standard filters against the Core award filter models (closed objects, both range bounds required, no `null` values), and custom filters against the filter models. An invalid value raises `FilterError` and sends nothing. Supplying both the snake_case and camelCase form of one standard filter also raises.

A plugin registers custom award filters on its own `awards` route, independently of any opportunity filters, and its client types `client.awards.search(filters=...)` with them:

```python
from common_grants_sdk.extensions import (
    PluginMeta, PluginRoutes, PluginSchemas, ResourceRoutes, define_plugin, f,
)
from common_grants_sdk.schemas.pydantic.filters import AwardFilters, StringArray


class AwardSearchFilters(AwardFilters, total=False):
    program_code: StringArray


plugin = define_plugin(
    PluginSchemas(),
    routes=PluginRoutes(awards=ResourceRoutes(search=AwardSearchFilters)),
    meta=PluginMeta(name="Example", source_system="example"),
)
client = plugin.get_client(config)
client.awards.search(filters={"program_code": f.in_(["RESEARCH"])})
```

A custom award filter can't use a standard filter's camelCase wire name (`opportunityId`, `awardDateRange`, `awardedAmountRange`): the client always sends that key as the standard filter, so `define_plugin` raises `FilterError` for the registration. Consumers can still pass those wire names as filter keys.

See [`examples/awards_client.py`](../../examples/awards_client.py) for a runnable version against an offline mock API.

#### Get a single award <!-- omit in toc -->

**`GET /common-grants/awards/{awdId}`**

```python
award = client.awards.get("01912a8b-7c3d-7894-abcd-ef1234567890")
print(award.title, award.status.value)
```

`get` raises if the award does not parse. `list` and `search` never fail a whole page over one bad row: rows that parse are in `.items`, rows that do not are in `.errors` (each a `ParseFailure` with its `index` and `raw` data). Filter feedback from the server is in `search(...).filter_info.errors`.

### Pagination

List and search methods accept a `page` argument to fetch a specific page. When `page` is omitted, the client fetches all pages up to `list_items_limit` (default: 1000):

```python
# Auto-paginate (fetches all pages)
response = client.opportunities.list()
print(f"Retrieved {len(response.items)} total opportunities")

# Fetch a specific page (disables auto-pagination)
page2 = client.opportunities.list(page=2, page_size=10)
print(f"Page {page2.pagination_info.page} of {page2.pagination_info.total_pages}")
```

`list` sends the page as `page`/`pageSize` query parameters; `search` sends it in the request body's `pagination`, which is where the protocol reads it.

### Protocol versions

Set `version` to pin the protocol version the API serves. The client then sends a `CG-Version` header on every route under `/common-grants/`, except the `/common-grants/versions` discovery route. Custom routes never get the header. Without `version`, no header is sent and the API serves its default version, which can change over time.

```python
from common_grants_sdk.client import (
    Client,
    Config,
    UnconfirmedVersionError,
    VersionError,
    VersionMismatchError,
    VersionUnsupportedError,
)

client = Client(config=Config(base_url="https://api.example.org", api_key="my-api-key", version="0.6.0"))

try:
    result = client.opportunities.list(page=1)
except VersionUnsupportedError as e:
    # Unsupported or retired: retry with one of e.supported.
    print(e.requested, e.scope, e.supported)
except VersionError as e:
    # Malformed or conflicting header. Branch on e.code.
    print(e.code, e.supported, e.default_version)
except UnconfirmedVersionError as e:
    # The API didn't confirm the version with CG-Version-Served.
    print(e.requested)
except VersionMismatchError as e:
    # The API answered with a different major or minor version.
    print(e.requested, e.served)
```

The client checks the `CG-Version-Served` response header on every successful response to a request that sent `CG-Version`. An error response is never checked: version errors raise a `VersionError`, and for any other error resource methods raise an `APIError` with the real status while the low-level methods return the response.

- A patch difference (`0.6.0` requested, `0.6.2` served) is accepted.
- A different major or minor version raises a `VersionMismatchError`, as does a malformed value (one that isn't `MAJOR.MINOR.PATCH` with no leading zeros, such as `0.6.01`, or is longer than 32 characters) or several values folded into one header (`0.6.0, 0.6.1`).
- A missing or blank header on a successful response to a `/common-grants/` route leaves the version unconfirmed. `unconfirmed_version` decides what happens:
  - `"error"` raises `UnconfirmedVersionError`. This is the default from `0.6.0`.
  - `"warn"` logs one warning per base URL and version to the `common_grants_sdk.client` logger, then reads the response. This is the default before `0.6.0`, because APIs for those versions predate the header.
  - `"allow"` reads the response silently.

When the API rejects the requested version, the client raises a `VersionError` subclass. `VersionError` subclasses `APIError`, so existing `except APIError` blocks still catch it:

| Class | `code` | Status | Meaning | Extra attributes |
|---|---|---|---|---|
| `VersionMalformedError` | `version.malformed` | 400 | The version isn't `MAJOR.MINOR.PATCH` | `requested` |
| `VersionConflictError` | `version.conflict` | 400 | The request carried more than one version | none |
| `VersionUnsupportedError` | `version.unsupported` | 406 | The API, or this route, doesn't serve the version | `requested`, `scope` |
| `VersionRetiredError` | `version.retired` | 406 | The version has been retired | `requested`, `scope`, `sunset` |

Every `VersionError` also has `status`, `headers`, `supported`, `default_version`, `discovery` (`None` when the API doesn't publish one), and the parsed `detail`. Attributes a code doesn't carry are `None`. `VersionRetiredError` subclasses `VersionUnsupportedError`, so one `except` covers both: retry with a version from `supported`.

When a protocol response carries `Deprecation`, `Sunset`, or a `Link` with the `deprecation`, `sunset`, `successor-version`, or `version-history` relation, the client builds a `VersionLifecycleEvent` with the parsed dates and link targets and passes it to `on_version_lifecycle`. Without a callback, it logs one warning per base URL, served version, and actionable signal (`deprecation`, `sunset`, or `successor-version`) to the `common_grants_sdk.client` logger (not `DeprecationWarning`, which Python hides by default), so paginated calls don't repeat it; a `version-history` link alone reaches only a configured callback. Pass `on_version_lifecycle=False` to turn that off. Lifecycle headers are reported for successful responses that pass the version checks above and for error responses other than version errors. The callback must be synchronous: the client doesn't await an `async def` callback, so it closes the coroutine and logs a warning instead.

```python
from common_grants_sdk.client import VersionLifecycleEvent

def handle_event(event: VersionLifecycleEvent) -> None:
    print(event.signals, event.sunset and event.sunset.date, event.links.get("successor-version"))

client = Client(config=Config(base_url="https://api.example.org", version="0.5.0", on_version_lifecycle=handle_event))
```

To see which versions the API serves before pinning one, call `get_versions()`. It reads `GET /common-grants/versions` and returns a parsed [`VersionDiscovery`](../schemas/README.md#version-discovery), or `None` when the API doesn't publish one (a 404 means it serves a single version it doesn't advertise). Any other HTTP error, or a 2xx body that isn't JSON, raises `APIError`; a JSON payload that doesn't match the model raises pydantic's `ValidationError`.

```python
discovery = client.get_versions()
if discovery is not None:
    print(discovery.versions, discovery.default_version)
```

### Experimental versioned client

`VersionedClient` reads opportunities with the models of one protocol version, so a v0.4 API returns v0.4 models. Anything under experimental may change in any minor release, and importing it emits an `ExperimentalWarning`.

```python
from common_grants_sdk.client import Config
from common_grants_sdk.experimental.client import VersionedClient

config = Config(base_url="https://api.example.org", api_key="my-api-key")

with VersionedClient(protocol_version="0.4", config=config) as client:
    opp = client.opportunities.get("ac201443-5480-4e36-9799-a39765225153")  # a v0_4.OpportunityDetails
    result = client.opportunities.list(page=1)
    found = client.opportunities.search(search="education")

    # Read another version through the same client
    latest = client.for_version("0.6").opportunities.get(opp.id)  # a v0_6.OpportunityDetails
```

- `protocol_version` accepts `"0.4"`, `"0.5"`, or `"0.6"`, with or without a patch (`"0.5"` and `"0.5.0"` match the same version). It is the only way to pin the client: a `version` set on `config` is ignored. Without `config`, the client reads the usual `CG_API_*` settings from the environment, except `CG_API_VERSION`.
- With a `protocol_version`, the client sends it as `CG-Version` (exposed as `client.protocol_version`, e.g. `"0.6.0"`) and parses with the matching [experimental models](../schemas/README.md#experimental-versioned-opportunity-schemas).
- Without a `protocol_version`, the client is unpinned: it sends no `CG-Version`, `client.protocol_version` is `None`, and it parses with the latest supported models, `v0_6`. A response without `CG-Version-Served` is read silently. One served at another major or minor version is still parsed, with one warning per base URL and served version.
- `client.for_version(version)` returns a view for another version that shares the client's config, auth and connection pool, and leaves the original unchanged. Closing a view does nothing; close the client it came from, after which its views stop working.
- `client.get_versions()` reads the discovery document, as on `Client`.
- `client.negotiate()` reads the discovery document and returns a view, like `for_version`, for the newest version that both the SDK supports and the API lists, matched on major and minor. It raises `VersionNegotiationError` when nothing overlaps; `server_versions` and `supported_versions` say why. When the API has no discovery document (404), it returns an unpinned view instead, even from a pinned client. Discovery needs no API key: `Config(base_url=...)` alone sends no credentials.

  Compare `protocol_version` on the result to narrow its types:

  ```python
  scoped = client.negotiate()
  if scoped.protocol_version is None:
      opp = scoped.opportunities.get(opp_id)  # latest models, version not confirmed
  elif scoped.protocol_version == "0.4.0":
      opp = scoped.opportunities.get(opp_id)  # a v0_4.OpportunityDetails
  ```

  `match scoped.protocol_version` narrows on versions, such as `case "0.4.0"`, but pyright doesn't narrow the client on `case None`, so check `is None` first. `UnpinnedClient` names the type of an unpinned client for annotations. It isn't a separate class, so don't use it with `isinstance`. [`examples/typed_versioned_client.py`](../../examples/typed_versioned_client.py) shows the narrowing, checked by pyright.

  `negotiate()` checks only the top-level `versions` list. A route with its own entry under `operations` may not serve the negotiated version; calling it then raises `VersionUnsupportedError`, whose `supported` lists the versions that route does serve. To target such a route, read its entry from `get_versions()` and pin a literal version:

  ```python
  discovery = client.get_versions()
  operations = (discovery.operations if discovery else None) or {}
  search = operations.get("POST /common-grants/opportunities/search")
  if search is not None and any(v.startswith("0.4.") for v in search.versions):
      found = client.for_version("0.4.0").opportunities.search("education")
  ```

- An unsupported version raises `ValueError` at construction or from `for_version`, listing the supported ones. On a pinned client, version errors, `UnconfirmedVersionError` and `unconfirmed_version` behave as described above. `unconfirmed_version` has no effect while the client is unpinned, but still applies to the views `for_version` and `negotiate` pin from it. `on_version_lifecycle` applies to both.
- `get`, `list`, and `search` follow the stable resource: `get` raises on a response that doesn't validate, while `list` and `search` auto-paginate unless `page` is set and put rows that don't validate in `errors`.
- Call `close()` or use the client as a context manager to release the HTTP connection.

### Low-level HTTP methods

For custom endpoints or advanced use cases, the client exposes `get()` and `post()` methods that attach authentication headers automatically. They also apply the [protocol version](#protocol-versions) handling, so they can raise `VersionError`, `VersionMismatchError`, or `UnconfirmedVersionError` when the request carries `CG-Version`. A `CG-Version` passed in `headers=` replaces the configured one, in any letter case:

```python
# GET request with query params
response = client.get("/custom/endpoint", params={"filter": "value"})
data = response.json()

# POST request with body
response = client.post("/custom/endpoint", json={"field": "value"})
data = response.json()
```

These return raw `httpx.Response` objects, giving you full control over response handling. Error responses other than version errors are returned unchanged.

### Handling errors

The client raises `APIError` for all API request failures, and its `VersionError` subclass when the API rejects the requested [protocol version](#protocol-versions). A served-version mismatch raises `VersionMismatchError` and an unconfirmed version raises `UnconfirmedVersionError`; neither is an `APIError`:

```python
from pydantic import ValidationError
from common_grants_sdk.client import APIError

try:
    opp = client.opportunities.get("invalid-id")
except APIError as e:
    print(f"API error ({e.status}): {e.message}")
    if e.status == 404:
        print("Opportunity not found")
    elif e.status == 401:
        print("Authentication failure")
    if e.error is not None:
        # The response was a CommonGrants error envelope
        print(f"Details: {e.error.errors}")
except ValidationError as e:
    print(f"Response validation failure: {e}")
```

`e.status` is always the HTTP status of the response, `e.message` is always a string, and `e.headers` holds the response headers. `e.error` is the parsed `Error` body when the response matched the standard `{status, message, errors}` envelope, with `e.error.status` equal to `e.status`, and `None` otherwise. When a non-2xx response isn't that envelope, such as a gateway's HTML page or an empty body, `APIError` still raises with `e.error` set to `None`: `e.message` is the body text (trimmed and cut to 1,000 characters), or the HTTP reason phrase when the body is empty. For a non-2xx response other than a `VersionError`, the full response stays reachable through `e.__cause__.response`. A request that gets no response, such as a network failure, raises `APIError` with `status` 0, `headers` `None`, `error` `None`, the transport error as its `message`, and no `__cause__`. On a `VersionError`, `e.error` is always the parsed `Error`, never `None`, and `e.message` is `detail.message`.

A 2xx response whose body isn't valid JSON, such as a sign-in page or an empty body, also raises `APIError`: `e.status` is the 2xx status, `e.error` is `None`, and `e.message` names the `Content-Type` but never includes the body. Its `e.__cause__` is the decoding `ValueError` (or `RecursionError`, for a deeply nested body), which has no `response` and may hold the body text, so take care when logging it. On a client pinned to `0.6.0` or later, the version check runs first, so a 2xx page without `CG-Version-Served` raises `UnconfirmedVersionError` instead, unless `unconfirmed_version` is `"warn"` or `"allow"` (see [Protocol versions](#protocol-versions)). A 2xx JSON body that doesn't match the expected model raises `ValidationError`. The exception is opportunity and award `list` and `search`, which put rows that don't parse in `.errors` instead of raising (see [Award methods](#award-methods)).

## API reference

### Client class

| Method | Description |
|---|---|
| `Client(config?, auth?)` | Creates a new client instance. Resolves config from constructor options and environment variables. |
| `client.get(path, **kwargs)` | Authenticated GET request with protocol version handling. Returns `httpx.Response`. |
| `client.post(path, **kwargs)` | Authenticated POST request with protocol version handling. Returns `httpx.Response`. |
| `client.get_versions()` | GET `/common-grants/versions`. Returns a `VersionDiscovery`, or `None` on 404. |
| `client.get_item(path, item_id)` | GET `{path}/{item_id}`. Returns an internal `SuccessResponse`. Used by resource methods. |
| `client.list(path, page?, page_size?, params?)` | Paginated GET. Returns `Paginated[T]`. Fetches all pages when `page=None`. |
| `client.search(path, request_data, page?, page_size?)` | Paginated POST. Sends each page in the body's `pagination`, replacing any `page`/`pageSize` there (`request_data` itself is not modified). Returns `Paginated[T]`. Fetches all pages when `page=None`. |
| `client.url(path)` | Constructs a full URL from base URL and path. |
| `client.close()` | Closes the underlying httpx session and releases resources. |

### Opportunities resource

| Method | Route | Description |
|---|---|---|
| `client.opportunities.get(opp_id, schema?)` | `GET /common-grants/opportunities/{id}` | Fetch a single opportunity by ID, with its details (`OpportunityDetails`, including `awards`). An optional `schema` replaces that default exactly. |
| `client.opportunities.list(page?, page_size?, schema?)` | `GET /common-grants/opportunities` | List opportunities. Auto-paginates when `page=None`. |
| `client.opportunities.search(search, status, page?, page_size?, schema?)` | `POST /common-grants/opportunities/search` | Search by text query and status list. Auto-paginates when `page=None`. |

### Awards resource

| Method | Route | Description |
|---|---|---|
| `client.awards.get(awd_id, schema?)` | `GET /common-grants/awards/{awdId}` | Fetch a single award by ID. Parses into the optional `schema`, else the plugin's award model, else `AwardBase`. |
| `client.awards.list(page?, page_size?, schema?)` | `GET /common-grants/awards` | List awards, parsed like `get`. Auto-paginates when `page=None`. |
| `client.awards.search(search?, page?, page_size?, schema?, filters?)` | `POST /common-grants/awards/search` | Search by text query and standard or custom award filters, parsed like `get`. Auto-paginates when `page=None`. |

### Auth class

| Method | Description |
|---|---|
| `Auth.api_key(key)` | API key authentication. Sends `X-API-Key: <key>` header. Default when no `auth` is passed to `Client()` and `Config` has an API key. |
| `Auth.bearer(token)` | Bearer token authentication. Sends `Authorization: Bearer <token>` header. |
| `Auth.none()` | No credentials. Default when `Config` has no API key. |

## See Also

- [CommonGrants Protocol Documentation](https://commongrants.org)
- [PySDK Main README](../../README.md)
- [Schema Documentation](../schemas/README.md)
- [Extensions Documentation](../extensions/README.md)
