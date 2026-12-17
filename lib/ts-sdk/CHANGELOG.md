# @common-grants/sdk

## [0.10.0](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/sdk@0.9.1...@common-grants/sdk@0.10.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* **core:** v0.6.0 ([#1427](https://github.com/HHS/simpler-grants-protocol/issues/1427))
* **core:** v0.6.0 servers must accept `CG-Version` and return the required `CG-Version-Served` response header on protocol routes (existing v0.1.0–v0.5.0 contracts and clients are unchanged)
* **core:** v0.6.0 protocol routes must declare 400 (`version.malformed`, `version.conflict`) and 406 (`version.unsupported`, `version.retired`) version errors
* **cli:** `cg check spec` defaults to protocol version `0.6.0` and checks for version headers; pass `--protocol-version 0.5.0` when validating v0.5.0 specs

### Features

* **cli:** check the version negotiation headers in cg check spec ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))
* **core:** add customFields to AwardBase ([#1472](https://github.com/HHS/simpler-grants-protocol/issues/1472)) ([eb0e1e2](https://github.com/HHS/simpler-grants-protocol/commit/eb0e1e2f664827a6f9d6bbd268b1a77103ed211a))
* **core:** add searchInfo to the opportunity and award search responses ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))
* **core:** add the version errors to every route ([#1414](https://github.com/HHS/simpler-grants-protocol/issues/1414)) ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))
* **core:** add the version negotiation headers to every route ([#1401](https://github.com/HHS/simpler-grants-protocol/issues/1401)) ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))
* **core:** add the versions discovery route ([#1399](https://github.com/HHS/simpler-grants-protocol/issues/1399)) ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))
* **core:** v0.6.0 ([#1427](https://github.com/HHS/simpler-grants-protocol/issues/1427)) ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))
* **sdk:** add experimental VersionedClient, may change in any minor release ([#1491](https://github.com/HHS/simpler-grants-protocol/issues/1491)) ([c7de1e7](https://github.com/HHS/simpler-grants-protocol/commit/c7de1e77ebe0f27a525c54c59cb664ded6e3e34e))
* **sdk:** add structured client errors ([#1532](https://github.com/HHS/simpler-grants-protocol/issues/1532)) ([3421317](https://github.com/HHS/simpler-grants-protocol/commit/3421317851be2eb4b159edefd4d090c90e819b6f))
* **sdk:** add version negotiation to both SDK clients ([#1483](https://github.com/HHS/simpler-grants-protocol/issues/1483)) ([20ad700](https://github.com/HHS/simpler-grants-protocol/commit/20ad7009d189b4a72dd8913b7676fdda9035b123))
* **ts-sdk:** add experimental versioned opportunity schemas ([#1484](https://github.com/HHS/simpler-grants-protocol/issues/1484)) ([bb5719c](https://github.com/HHS/simpler-grants-protocol/commit/bb5719cc7c084cb0bf2841759bbba3b77180ef8b))
* **ts-sdk:** add Zod schemas for the version discovery models ([#1478](https://github.com/HHS/simpler-grants-protocol/issues/1478)) ([455a642](https://github.com/HHS/simpler-grants-protocol/commit/455a6425510aaec3226279908137e3cb2a090af9))


### Bug Fixes

* **core:** use integer, not int32, for pagination fields ([#1422](https://github.com/HHS/simpler-grants-protocol/issues/1422)) ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))

## [0.9.1](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/sdk@0.9.0...@common-grants/sdk@0.9.1) (2026-10-27)


### Bug Fixes

* **ts-sdk:** accept any UUID-shaped ID; `UuidSchema`'s exported type changes from `ZodUUID` to `ZodCustomStringFormat<"uuid">` ([fabff50](https://github.com/HHS/simpler-grants-protocol/commit/fabff50de0f154048ad9a84f657d7da0993a8cdb))

## [0.9.0](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/sdk@0.8.0...@common-grants/sdk@0.9.0) (2026-10-23)


### ⚠ BREAKING CHANGES

* **ts-sdk:** publish the SDK as ESM ([#1292](https://github.com/HHS/simpler-grants-protocol/issues/1292))
* **core:** release protocol v0.5.0 ([#1268](https://github.com/HHS/simpler-grants-protocol/issues/1268))

### Features

* **core:** release protocol v0.5.0 ([#1268](https://github.com/HHS/simpler-grants-protocol/issues/1268)) ([1a03d3e](https://github.com/HHS/simpler-grants-protocol/commit/1a03d3ef0acc603b7c82f5ea9a4c6e0efd2acf99))
* **ts-sdk:** add awards client resource (get, list, search) ([#1294](https://github.com/HHS/simpler-grants-protocol/issues/1294)) ([624046f](https://github.com/HHS/simpler-grants-protocol/commit/624046f2e8e172178ddb1410b09a4470f31c2604))
* **ts-sdk:** add Zod schemas and types for the award models ([#1290](https://github.com/HHS/simpler-grants-protocol/issues/1290)) ([dac1b76](https://github.com/HHS/simpler-grants-protocol/commit/dac1b76d13a4e67eb80e85bd6a8f624a875d2320))
* **ts-sdk:** align opportunity funders and identifiers with Core v0.5 ([#1295](https://github.com/HHS/simpler-grants-protocol/issues/1295)) ([07a3b2b](https://github.com/HHS/simpler-grants-protocol/commit/07a3b2bc1059ea1757182a3363ef095fa82833ac))
* **ts-sdk:** bind award custom fields to the plugin client ([#1299](https://github.com/HHS/simpler-grants-protocol/issues/1299)) ([7e5f086](https://github.com/HHS/simpler-grants-protocol/commit/7e5f086634fa0af65729dd95597ece57d265119a))
* **ts-sdk:** distinguish opportunity detail responses and support related awards ([#1296](https://github.com/HHS/simpler-grants-protocol/issues/1296)) ([f05a03d](https://github.com/HHS/simpler-grants-protocol/commit/f05a03d0379ecd3cd21440b8ed5957085fb0fe13))
* **ts-sdk:** publish the SDK as ESM ([#1292](https://github.com/HHS/simpler-grants-protocol/issues/1292)) ([bcdcb49](https://github.com/HHS/simpler-grants-protocol/commit/bcdcb49324d048fe276306a650fc51d2e1e5dae6))

## [0.8.0](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/sdk@0.7.2...@common-grants/sdk@0.8.0) (2026-09-24)


### Bug Fixes

* **ts-sdk:** catch permissive schema drift and empty parity-test runs ([#1195](https://github.com/HHS/simpler-grants-protocol/issues/1195)) ([f86f8ca](https://github.com/HHS/simpler-grants-protocol/commit/f86f8ca219e3be3f7b3cd14443635841c30614d2))
* **ts-sdk:** remove the package root entrypoint ([#1232](https://github.com/HHS/simpler-grants-protocol/issues/1232)) ([4d62295](https://github.com/HHS/simpler-grants-protocol/commit/4d62295a261a2e3eb1a05dec3b6b14f9d01b6cb8))

## [0.7.2](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/sdk@0.7.1...@common-grants/sdk@0.7.2) (2026-08-31)


### Bug Fixes

* **sdk:** stop duplicating baseUrl path prefix in Client.get query params ([#1118](https://github.com/HHS/simpler-grants-protocol/issues/1118)) ([685a9f2](https://github.com/HHS/simpler-grants-protocol/commit/685a9f2ff51cbd68e1bbe46c4c965779115493e8))

## 0.7.1

### Patch Changes

- c29565d: Correct the package README's kitchen sink example, which did not compile, and fix a stale filter-type count in the extensions docs.

## 0.7.0

### Minor Changes

- be7a3a7: Bump zod to v4. zod is a runtime dependency of the published SDK and CLI; this updates its declared range (`^3.25.76` → `^4.4.3`), adapts internal usage to v4 (two-argument `z.record(z.string(), …)`, `ZodType`/`ZodObject` generic signatures, `ZodSafeParseResult`, and the `Invalid URL` message wording), and replaces the forms v4 deprecates (`z.ZodTypeAny` / `z.ZodSchema` → `z.ZodType`, `z.string().uuid()` / `.url()` / `.email()` and `.date()` / `.time()` / `.datetime()` → their top-level and `z.iso.*` equivalents, `.passthrough()` → `.loose()`, `.merge(B)` → `.extend(B.shape)`). No public API changes.

  The SDK is `minor` rather than `patch` because zod reaches consumers through its exported schema types: a consumer on zod 3 passing their own schema into an SDK generic gets a type error, and a consumer pinning zod 3 via an override cannot compile the SDK's declarations at all. Plugins depending on the SDK need a matching zod bump. The CLI stays `patch` — it ships as a `cg` executable with no importable typed surface, so its zod version is not observable to consumers.

## 0.6.1

### Patch Changes

- ea2b181: Serialize parsed plain dates as `YYYY-MM-DD` when converting SDK values to JSON.

## 0.6.0

### Minor Changes

- 5a9d09f: Typed custom-filters authoring surface and plugin-scoped client for the TypeScript SDK:

  - `definePlugin()` route keys are closed unions: a misspelled resource or method is a compile error, and an invalid registration throws `FilterError` at definition time.
  - `plugin.getClient(config)` returns a client pre-bound to the plugin's schemas and registered filters; responses parse with the plugin schema by default (per-call `schema` override still wins).
  - Filter validation is fail-fast: an invalid value on any filter (standard, registered custom, or ad-hoc) throws `FilterError` before the request is sent (a compile error where the type is known). Well-formed ad-hoc filters still pass through, but an ad-hoc filter whose operator and value structure disagree (e.g. `in` with a non-array value) also throws; `filterInfo.errors` only includes errors returned by the server.
  - `search()`/`list()` return `{ items, errors }`: valid rows in `items`, per-row `ParseFailure` (`index`, `raw`, `error`) in `errors`; `onParseError: "throw"` opts into fail-hard, and `get()` remains fail-hard.
  - Breaking: `new Client(...)` no longer accepts `routes` (bind them via `plugin.getClient()`); `classifyFilters` now throws `FilterError` instead of returning collected errors, and `ClassifyResult` is removed.
  - Breaking: the `Opportunities` constructor is now `(client, boundSchema?, routes?)` — `routes` moved from the second to the third parameter (a compile error at existing two-argument call sites).
  - Breaking: the `schema` option on `Client.fetchMany` requires a `.safeParse()` method (any Zod schema qualifies); bare `{ parse }` objects are no longer accepted.

## 0.5.0

### Minor Changes

- 324809b: Add a TypeScript proof-of-concept for the plugin transformation framework (issue #798), mirroring the Python PoC in PR #810. Plugin authors can now compile declarative mapping objects into typed `(toCommon, fromCommon)` callables, validate `toCommon` output against an extended Zod schema, and attach those callables to a plugin via `definePlugin({ schemas })`.

  **New public surface (under `@common-grants/sdk/extensions`):**

  - `buildTransforms(toCommonMapping, fromCommonMapping, handlers?, commonModel?)` — compiles a pair of mapping objects into typed `(toCommon, fromCommon)` callables with call-time structural validation. `handlers` is a `Map<string, Handler>` for custom handler registration. Optional `commonModel` Zod schema turns parse failures into `PluginError[]` instead of thrown exceptions.
  - `TransformResult<T>` — unconditional `{ result, errors }` return shape.
  - `PluginError` — structured error class carrying `path`, `handler`, `sourceValue`, `cause`.
  - `transformFromMapping()`, `getFromPath()`, `DEFAULT_HANDLERS` — lower-level mapping runtime pieces; `DEFAULT_HANDLERS` is a `Map<string, Handler>` of six built-in handlers (`const`, `field`, `match` / `switch` alias, `numberToString`, `stringToNumber`).
  - `definePlugin()` accepts optional `meta: PluginMeta` and `schemas: SchemasInput`. All per-object declarations (custom fields, native schema, transforms) are co-located under `schemas[Object]` — `customFields` lives on `schemas[Object].customFields` rather than on the `extensions` key. The compiled `plugin.schemas[Object].common` holds the extended Zod schema.
  - `definePlugin()` **auto-wires transforms** from declarative `extensions.schemas[Name].mappings` at call time when no explicit `toCommon`/`fromCommon` callables are provided in `schemas[Name]`. The auto-wired path also runs `validateOutputPaths()` against the resolved schema (base or extended) so key-name mismatches are caught at `definePlugin()` call time rather than at runtime. Auto-wiring is all-or-nothing per object: any explicit callable disables it for that object.
  - New supporting types: `Handler`, `SchemasInput`, `ObjectSchemasInput`, `ObjectSchemas`, `PluginMeta`, `PluginCapability`, `ObjectMappings`, `PluginExtensionsObjectConfig`, `PluginExtensions`.

  **Three-state null handling (ADR-0024)** for optional fields:

  - `numberToString` and `stringToNumber` now preserve `null` source values as `null` (the publisher's "doesn't apply" assertion) instead of collapsing to `undefined`. Return types widen from `string | undefined` / `number | undefined` to `string | null | undefined` / `number | null | undefined`.
  - `match` / `switch` passes `null` source through by default; opt in to target-side translation via a `"null"` key in the `case` map. `default` is not consulted for `null` source values.
  - `field` / `getFromPath` already preserve terminal `null`; intermediate-null short-circuits the path (documented as propagating "doesn't apply").
  - The walker places handler-returned `null` onto the output object as a real `null`, distinct from an absent key — so consumers can read the three states (absent / `null` / value) end-to-end through `toCommon` and `fromCommon`.

  **Removed:**

  - `mergeExtensions` has been removed from the public surface. Consumers who previously used `mergeExtensions` to combine extension objects should merge them manually (e.g. with object spread) before passing to `definePlugin`.

  **Deferred to full SDK:**

  - Always-on `commonModel` validation inside `definePlugin()` — opt-in at `buildTransforms()` call site for now (pass the fully extended schema as `commonModel` to enable Zod validation on `toCommon` output).

  Runnable example: `pnpm --filter @common-grants/sdk example:transforms` (round-trips a synthetic grants.gov record through `toCommon` and `fromCommon` with custom `join` / `split` handlers, extended-schema validation, and three-state null preservation on `source_url: null`).

## 0.4.1

### Patch Changes

- 941413f: Document Node 22 as the minimum supported runtime via `engines.node: ">=22.0.0"`. Node 20 reached end of maintenance on 2026-04-30; this aligns the packages with current LTS and matches the runtime requirement upstream from `@typespec/compiler` 1.12+.

  Consumers of `@common-grants/sdk` who only import the published Zod schemas or TypeScript types at runtime are unaffected. The Node 22 floor applies when invoking `tsp` (via `@common-grants/cli` or compiling `@common-grants/core`) or building the SDK from source.

  Migration: the repo includes `.nvmrc` at root. Switch your local Node with `nvm use`, `fnm use`, or your runtime manager of choice.

## 0.4.0

### Minor Changes

- c2b9145: Adds a plugin framework for defining, composing, and sharing typed custom field extensions.

  **Additions:**
  - `definePlugin()` to create reusable plugins with typed schemas from `SchemaExtensions` configs
  - `mergeExtensions()` to combine extensions from multiple plugins with configurable conflict resolution
  - `HasCustomFields` and `ExtensibleObject` types to enforce compile-time constraints on `withCustomFields()` and `getCustomFieldValue()`
  - Extensions documentation covering custom field extraction, plugin composition, and API client integration

  ```typescript
  import { z } from "zod";
  import { definePlugin, mergeExtensions } from "@common-grants/sdk/extensions";

  // Define a plugin with typed custom fields
  const legacyPlugin = definePlugin({
    extensions: {
      Opportunity: {
        legacyId: {
          fieldType: "integer",
          value: z.number().int(),
          description: "Legacy system opportunity ID",
        },
      },
    },
  } as const);

  // Parse data with fully typed custom fields
  const opp = legacyPlugin.schemas.Opportunity.parse(data);
  opp.customFields?.legacyId?.value; // typed as number

  // Combine multiple plugins
  const merged = mergeExtensions([pluginA.extensions, pluginB.extensions]);
  const combined = definePlugin({ extensions: merged });
  ```

  **Breaking changes:**
  - `CustomFieldSpec.valueSchema` renamed to `CustomFieldSpec.value` to align with the Python SDK
  - `getCustomFieldValue()` now accepts the parent object directly (e.g. `getCustomFieldValue(opp, "legacyId", schema)`) instead of the raw `customFields` record, aligning with the Python SDK
  - `withCustomFields()` now requires schemas with a `customFields` property typed as `Record<string, CustomField>` (via the `HasCustomFields` constraint), rejecting loosely typed schemas at compile time

### Patch Changes

- c2b9145: Updates dependencies

## 0.3.0

### Minor Changes

- 2ab4121: Supports registering custom fields at runtime
  - Adds `withCustomFields` function to extend a base schema with typed custom fields
  - Adds `getCustomFieldValue` function to get and parse a typed value of a custom field from a customFields object
  - Updates `Client.opportunity` methods to allow SDK users to optionally pass a custom schema to parse the response data

  ```typescript
  import { z } from "zod";
  import { Client, Auth } from "@common-grants/sdk/client";
  import { OpportunityBaseSchema } from "@common-grants/sdk/schemas";
  import { CustomFieldType } from "@common-grants/sdk/constants";
  import { withCustomFields } from "@common-grants/sdk/extensions";

  const OpportunitySchema = withCustomFields(OpportunityBaseSchema, {
    legacyId: {
      name: "Legacy ID",
      fieldType: CustomFieldType.integer,
      valueSchema: z.number().int(),
      description:
        "An integer ID for the opportunity, needed for compatibility with legacy systems",
    },
  } as const);

  const client = new Client({
    baseUrl: "http://localhost:8000",
    auth: Auth.apiKey("your-api-key"),
  });

  async function main() {
    const opportunities = await client.opportunities.list({ schema: OpportunitySchema });

    for (const opportunity of opportunities.items) {
      console.log(`${opportunity.id}: ${opportunity.title}`);
      console.log(`  Status: ${opportunity.status.value}`);
      console.log(`  Legacy ID: ${opportunity.customFields?.legacyId?.value}`); // typed access
    }
  }

  main().catch(console.error);
  ```

## 0.2.0

### Minor Changes

- b204ace: Adds support for an API client with Opportunity resource methods.

  For example, to fetch an auto-paginated list of all opportunities:

  ```typescript
  import { Client, Auth } from "@common-grants/sdk/client";

  const client = new Client({
    baseUrl: "https://api.example.org",
    auth: Auth.apiKey("your-api-key"),
  });

  const opportunities = await client.opportunities.list();
  for (const opportunity of opportunities) {
    console.log(`${opportunity.id}: ${opportunity.title}`);
  }
  ```

## 0.1.0

### Minor Changes

- 188c01f: Creates @common-grants/sdk with zod schemas
