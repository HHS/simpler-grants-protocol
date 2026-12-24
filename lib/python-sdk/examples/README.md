# Python SDK Examples

This folder contains example scripts demonstrating how to use the CommonGrants Python SDK.

## Prerequisites

You can run these examples against a mock API (no backend required) or a remote API.

### Option A: Mock API (easiest, no backend required)

From the `lib/ts-sdk` directory, start the built-in mock server in one terminal:

```bash
pnpm install
pnpm example:server
```

Then in another terminal run any example. The mock server listens on `http://localhost:8000` and serves list, get, and search with sample data including custom fields.

The custom-filter examples below use this package's own `examples/mock_api_server.py` instead — run one mock at a time, both listen on port 8000.


### Option B: Remote API

To connect to a remote CommonGrants-compatible API instead of localhost, set the following environment variables:

```bash
export CG_API_BASE_URL="https://your-api-endpoint.com"
export CG_API_KEY="your-api-key"
```

The environment variables only apply to scripts that construct `Config()` with no
arguments — see [Configuration](#configuration) below.


## Running the Examples

From the `lib/python-sdk` directory run:

```bash

poetry run python examples/list_opportunities.py

```

**Output Example:**
```
Found 3 opportunities:
  - 573525f2-8e15-4405-83fb-e6523511d893: STEM Education Grant Program, custom field value: 12345, custom field description: Legacy system opportunity ID
  - a1b2c3d4-e5f6-7890-abcd-ef1234567890: Community Development Grant, custom field value: 12346, custom field description: Legacy system opportunity ID
  - b2c3d4e5-f6a7-8901-bcde-f12345678901: Education Initiative, custom field value: 12347, custom field description: Legacy system opportunity ID
```

```bash
poetry run python examples/get_opportunity.py <opportunityId>

```

**Output Example:** 
```
Opportunity 573525f2-8e15-4405-83fb-e6523511d893:
  Title: STEM Education Grant Program
  ID: 573525f2-8e15-4405-83fb-e6523511d893
 Custom Fields: legacy_id=OpportunityLegacyIdField(name='legacyId', field_type=<CustomFieldType.INTEGER: 'integer'>, schema_url=None, value=12345, description='Legacy system opportunity ID') group_name=None
```

```bash
poetry run python examples/search_opportunities.py <searchTerm>

```

**Output Example:** 
```
Found 2 opportunities:
 - 573525f2-8e15-4405-83fb-e6523511d893: STEM Education Grant Program custom field value: 12345, custom field description: Legacy system opportunity ID
 - b2c3d4e5-f6a7-8901-bcde-f12345678901: Education Initiative custom field value: 12347, custom field description: Legacy system opportunity ID
```


#Custom field usage
```bash
poetry run python examples/custom_fields.py
```

**Output Example:**
```
12345
TEST_GROUP
```


#Parse custom fields example
```bash
poetry run python examples/get_custom_fields.py
```

**Output Example:**

```
name='legacyId' field_type=<CustomFieldType.OBJECT: 'object'> schema_url=None value={'system': 'legacy', 'id': 123} description=None
123
test group
None
```


# Plugins example

`examples/plugins.py` is a single, self-contained file that both **defines** the
example plugins and **validates** them. It demonstrates every authoring scenario
(custom fields + mappings, custom fields + hand-written functions, mappings with no
custom fields, schema-only, a realistic combined grants.gov plugin, and the
transform-only `Organization` and `Competition` slots) plus bidirectional
round-trips. There is no build step — run it directly:

```bash
cd lib/python-sdk
poetry run python examples/plugins.py
```

**Output Example:**

```
Scenario 1 -- custom fields + mappings
  [PASS] no transform errors
  [PASS] title mapped
  [PASS] agency_code.value typed str == 'HHS-123'
  [PASS] inspect: agency_code field_type derived STRING
  [PASS] round-trips (validated source instance)
Scenario 2 -- custom fields + hand-written functions
  [PASS] title mapped
  [PASS] agency_code.value == 'HHS-123'
  [PASS] from_common -> typed source
Scenario 3 -- mappings, no custom fields
  [PASS] title mapped
Scenario 4 -- custom fields only, no transforms
  [PASS] schema-only legacy_grant_id.value typed int == 98765
  ...
grants.gov -- custom fields + transform with a custom handler
  [PASS] no transform errors
  [PASS] title mapped
  [PASS] compositeLabel joined via custom handler
  [PASS] from_common -> validated source instance
Scenario 6 -- transform-only Organization and Competition slots
  [PASS] organization: no transform errors
  [PASS] organization: name mapped
  [PASS] organization: from_common round-trips
  [PASS] competition: no transform errors
  [PASS] competition: title mapped
  [PASS] competition: from_common round-trips
```

See the [extensions README](../common_grants_sdk/extensions/README.md) for the full
plugin and mapping-format documentation.

The plugin schema slots have their own negative type fixtures,
`examples/typed_plugin_slots_failures.py`, checked by `make check-slot-fixtures`
(one pyright error per `# EXPECT-ERROR` marker).


# Custom filters examples

`examples/custom_filters.py` covers the custom-filter surface end to end in three
scenarios: the happy path against the mock server, authoring errors that
`define_plugin` rejects, and consumer errors that `search()` rejects before any
request is sent. Scenario 1 needs a server — start this package's own mock in
another terminal — and the two offline scenarios run either way:

```bash
poetry run python examples/mock_api_server.py   # in another terminal
poetry run python examples/custom_filters.py
```

**Output Example:**

```
=== Scenario 1: happy path (mock server) ===
  items returned: 1
  per-row parse failures: 0
  first opportunity: STEM Education Grant Program
  first program code: STEM-ED
  filters sent to the server: {"status": {"operator": "in", "value": ["open"]}, "customFilters": {"region": ..., "fundingType": ...}}

=== Scenario 2: authoring errors ===
  non-filter registration rejected: routes.opportunities.search.region - ...
  misspelled resource rejected: ...

=== Scenario 3: consumer errors (search, no request sent) ===
  registered filter, wrong kind of value: filters.region - ...
  ad-hoc filter, value does not fit operator: filters.fundingType - ...
```

`examples/typed_custom_filters.py` is the typed authoring-and-consuming experience:
one plugin declaring both custom fields and a custom filter, with `assert_type`
lines proving the consumer's typing. Its runtime unhappy-path check needs no API:

```bash
poetry run python -c "import examples.typed_custom_filters as e; e.demo_invalid_filter_raises()"
```

The matching negative type fixtures live in
`examples/typed_custom_filters_failures.py`. That file is *meant* to fail type
checking, so it sits in `pyrightconfig.json`'s `exclude` list to keep the type
gate green; it is checked instead through its own config
(`pyrightconfig.fixtures.json`). To see the guards fire, run:

```bash
make check-fixtures
```

The target passes only when pyright reports exactly one error per
`# EXPECT-ERROR` marker — a guard that stops firing and a new unintended error
both fail it. It runs as part of `make checks`.

`examples/consumer_search_with_filters.py` is the full downstream consumer flow —
plugin author registers filters, consumer builds a filter dict with the `f.*`
builders and searches through `plugin.get_client()`. It needs a CommonGrants
endpoint on `http://localhost:8000`; this package's own mock is the one it is written
against:

```bash
poetry run python examples/mock_api_server.py   # in another terminal
poetry run python examples/consumer_search_with_filters.py
```


# Awards examples

`examples/awards_client.py` is the awards consumer flow against an in-process mock
API, so it needs no server. One plugin registers both award extension points:
typed custom fields on the award's individual recipient (a schema extension, the
default parse model for `client.awards.get` / `list` / `search`) and a custom award
filter (a route extension, on the search request). It also shows a per-call
`schema=AwardBase` override and the plugin's explicit `to_common` / `from_common`
transforms:

```bash
poetry run python -m examples.awards_client
```

`examples/typed_awards.py` runs the typed award models as a self-check and pins the
consumer typing of plugin award clients with `assert_type`:

```bash
poetry run python -m examples.typed_awards
```

Its negative type fixtures, `examples/typed_awards_failures.py`, are checked by
`make check-award-fixtures` (one pyright error per `# EXPECT-ERROR` marker, like
`make check-fixtures` above). The migration API's, `examples/typed_migrations_failures.py`,
are checked the same way by `make check-migration-fixtures`.

`examples/typed_versioned_client.py` runs the experimental `VersionedClient` as a
self-check and pins how `protocol_version` narrows a negotiated client:

```bash
poetry run python -m examples.typed_versioned_client
```


## Configuration

The example scripts set `base_url` and `api_key` inline when they build their
`Config`, so they point at `http://localhost:8000` as written — edit the script,
or set the environment variables below and construct `Config()` with no arguments.

`Config` reads these when the corresponding argument is omitted:

| Variable           | Description                          | Default                  |
| ------------------ | ------------------------------------ | ------------------------ |
| `CG_API_BASE_URL`  | The base URL of the CommonGrants API | none — required          |
| `CG_API_KEY`       | Your API key for authentication      | _unset_ (no credentials) |
| `CG_API_TIMEOUT`   | Request timeout in seconds           | `10.0`                   |
| `CG_API_PAGE_SIZE` | Response max page size               | `100`                    |

`base_url` has no fallback default: `Config()` raises `ValueError` when neither
the argument nor `CG_API_BASE_URL` is set. Without `api_key` (or `CG_API_KEY`),
requests carry no credentials.

**Example** — `examples/typed_custom_filters.py` constructs `Config()` with no
arguments, so it picks the environment values up (with the mock server running):

```bash
CG_API_BASE_URL="http://localhost:8000" CG_API_KEY="my-secret-key" \
  poetry run python examples/typed_custom_filters.py
```
