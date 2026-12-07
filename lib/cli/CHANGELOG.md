# @common-grants/cli

## [0.6.0](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/cli@0.5.0...@common-grants/cli@0.6.0) (2026-12-07)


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


### Bug Fixes

* **cli:** bump semver to ^7.8.6 ([#1488](https://github.com/HHS/simpler-grants-protocol/issues/1488)) ([79fe193](https://github.com/HHS/simpler-grants-protocol/commit/79fe1932517adbace562a1446c458de32ca29415))
* **cli:** refresh v0.4.0 and v0.5.0 base specs from core ([#1417](https://github.com/HHS/simpler-grants-protocol/issues/1417)) ([6956eeb](https://github.com/HHS/simpler-grants-protocol/commit/6956eebddd8f0379decd96a1851bf57ec2837202))
* **cli:** run cg compile under pnpm ([#1363](https://github.com/HHS/simpler-grants-protocol/issues/1363)) ([8502651](https://github.com/HHS/simpler-grants-protocol/commit/85026513f8a3c9da782247acddd4f9e2b3b72118))
* **core:** address v0.6.0 release review findings ([#1453](https://github.com/HHS/simpler-grants-protocol/issues/1453)) ([919baa2](https://github.com/HHS/simpler-grants-protocol/commit/919baa24965f23d5785b303a32998bbd8e715250))
* **core:** give timestamp examples a UTC offset ([#1342](https://github.com/HHS/simpler-grants-protocol/issues/1342)) ([d4958fa](https://github.com/HHS/simpler-grants-protocol/commit/d4958faf3ac2ee9a6e03a63acf12f2039a88c2a5))
* **core:** use integer, not int32, for pagination fields ([#1422](https://github.com/HHS/simpler-grants-protocol/issues/1422)) ([40834fe](https://github.com/HHS/simpler-grants-protocol/commit/40834fe18ff120eed2fd3a8462188c49569724bb))


### Documentation

* **website:** start the Python guide from the FastAPI template repository ([#1340](https://github.com/HHS/simpler-grants-protocol/issues/1340)) ([9e160b1](https://github.com/HHS/simpler-grants-protocol/commit/9e160b1ba2418ab1824826fd992558a8179a4a60))
* **website:** start the TypeScript guide from the Hono template repository ([#1341](https://github.com/HHS/simpler-grants-protocol/issues/1341)) ([c184eaa](https://github.com/HHS/simpler-grants-protocol/commit/c184eaad9bc82063a0ba34eef37271c3b27161d5))

## [0.5.0](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/cli@0.4.1...@common-grants/cli@0.5.0) (2026-10-27)


### Features

* **cli:** add protocol v0.5 base spec to cg check ([#1346](https://github.com/HHS/simpler-grants-protocol/issues/1346)) ([48f9c25](https://github.com/HHS/simpler-grants-protocol/commit/48f9c251e3b1d34b5c3a9c329eab4337812b8450))

## [0.4.1](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/cli@0.4.0...@common-grants/cli@0.4.1) (2026-10-13)


### Bug Fixes

* **cli:** pass cg check spec when only optional routes are missing ([#1259](https://github.com/HHS/simpler-grants-protocol/issues/1259)) ([4ab46ee](https://github.com/HHS/simpler-grants-protocol/commit/4ab46ee4f8c72a2ed9d289f9737256f5bed52181))

## [0.4.0](https://github.com/HHS/simpler-grants-protocol/compare/@common-grants/cli@0.3.9...@common-grants/cli@0.4.0) (2026-08-14)


### Features

* **cli:** bundle the v0.4.0 base spec and release a minor version ([#1090](https://github.com/HHS/simpler-grants-protocol/issues/1090)) ([2152bea](https://github.com/HHS/simpler-grants-protocol/commit/2152beaa73e24f6e6000a7f7ae917d400b0cb26b))

  Bundles the v0.4.0 CommonGrants base spec (#1052), so `cg check spec` can validate an
  implementation against protocol version 0.4.0 via `--protocol-version 0.4.0`. Relative to
  0.3.0, the 0.4.0 base spec adds the Awards (`/common-grants/awards`) and Organizations
  (`/common-grants/orgs`) route groups.

  `cg check spec` resolves the default base spec to the highest bundled version, so a run
  without `--protocol-version` now validates against 0.4.0 instead of 0.3.0. Implementations
  that were compliant with 0.3.0 remain compliant: every route the 0.4.0 base spec adds is
  tagged `experimental`, and the only `required`-tagged routes are
  `GET /common-grants/opportunities` and `GET /common-grants/opportunities/{oppId}`, unchanged
  since 0.3.0. Pass `--protocol-version 0.3.0` to pin the previous base spec, or `--base <path>`
  to supply your own.

## 0.3.9

### Patch Changes

- 90a2f7b: Bump js-yaml from 4.3.0 to 4.3.1, resolving a high-severity advisory where `!!omap` resolution consumes quadratic CPU on a crafted document (GHSA-5p4m-2wfm-xmqj).

## 0.3.8

### Patch Changes

- be7a3a7: Bump zod to v4. zod is a runtime dependency of the published SDK and CLI; this updates its declared range (`^3.25.76` → `^4.4.3`), adapts internal usage to v4 (two-argument `z.record(z.string(), …)`, `ZodType`/`ZodObject` generic signatures, `ZodSafeParseResult`, and the `Invalid URL` message wording), and replaces the forms v4 deprecates (`z.ZodTypeAny` / `z.ZodSchema` → `z.ZodType`, `z.string().uuid()` / `.url()` / `.email()` and `.date()` / `.time()` / `.datetime()` → their top-level and `z.iso.*` equivalents, `.passthrough()` → `.loose()`, `.merge(B)` → `.extend(B.shape)`). No public API changes.

  The SDK is `minor` rather than `patch` because zod reaches consumers through its exported schema types: a consumer on zod 3 passing their own schema into an SDK generic gets a type error, and a consumer pinning zod 3 via an override cannot compile the SDK's declarations at all. Plugins depending on the SDK need a matching zod bump. The CLI stays `patch` — it ships as a `cg` executable with no importable typed surface, so its zod version is not observable to consumers.

## 0.3.7

### Patch Changes

- 01ea935: Bump js-yaml from 4.2.0 to 4.3.0 (runtime dependency), picking up the backported `maxTotalMergeKeys` loader option that bounds the number of keys processed by YAML merge (`<<`) per parse.

## 0.3.6

### Patch Changes

- c2eb9d3: Bump TypeSpec packages from 1.12.0 to 1.13.0 (no breaking changes)

## 0.3.5

### Patch Changes

- 7cb6af0: Bump js-yaml from 4.1.1 to 4.2.0 (runtime dependency) and pin the transitive `qs` dependency to >=6.15.2, resolving a moderate DoS advisory (GHSA-q8mj-m7cp-5q26).

## 0.3.4

### Patch Changes

- 941413f: Document Node 22 as the minimum supported runtime via `engines.node: ">=22.0.0"`. Node 20 reached end of maintenance on 2026-04-30; this aligns the packages with current LTS and matches the runtime requirement upstream from `@typespec/compiler` 1.12+.

  Consumers of `@common-grants/sdk` who only import the published Zod schemas or TypeScript types at runtime are unaffected. The Node 22 floor applies when invoking `tsp` (via `@common-grants/cli` or compiling `@common-grants/core`) or building the SDK from source.

  Migration: the repo includes `.nvmrc` at root. Switch your local Node with `nvm use`, `fnm use`, or your runtime manager of choice.

## 0.3.3

### Patch Changes

- 2271168: Bump TypeSpec packages from 1.10.0 to 1.11.0 (no breaking changes)

## 0.3.2

### Patch Changes

- 7873d25: Bump express from 4.22.1 to 4.22.2

## 0.3.1

### Patch Changes

- c2b9145: Updates dependencies

## 0.3.0

### Minor Changes

- 9f86b7b: Supports checking APIs against the v0.3.0 CommonGrants OpenAPI spec.

  Enables CLI users to check against the v0.3.0 CommonGrants OpenAPI spec. This will be the new default version when running `cg check spec`

  Users can still validate against previous versions of the CommonGrants OpenAPI spec by specifying the `--protocol-version` flag. For example:

  ```bash
  cg check spec openapi.yaml --protocol-version 0.2.0
  ```

## 0.2.5

### Patch Changes

- 4ad6c73: Updates dependencies
  - Updates both `@common-grants/core` and `@common-grants/cli` to use the latest TypeSpec library versions
  - Updates `@common-grants/cli` to reference `@common-grants/core` as a dev dependency instead of a direct dependency

## 0.2.4

### Patch Changes

- 7879307: Bumping version to fix release/tags issue

## 0.2.3

### Patch Changes

- a24bcc0: Fix `type` comparison for OpenAPI spec in `check spec`

## 0.2.2

### Patch Changes

- f5187cb: Updates dependencies
- Updated dependencies [f5187cb]
  - @common-grants/core@0.2.3

## 0.2.1

### Patch Changes

- Updated dependencies [300e191]
  - @common-grants/core@0.2.2

## 0.2.0

### Minor Changes

- d19c7b8: Adds support for checking against multiple protocol versions

  Enables users to specify which protocol version they want to check their API against.

  ```bash
  cg check spec --protocol-version 0.1.0
  ```

## 0.1.6

### Patch Changes

- 6edb983: Fix circular reference bug in `cg check spec`

## 0.1.5

### Patch Changes

- Updated dependencies [e50db9c]
  - @common-grants/core@0.2.1

## 0.1.4

### Patch Changes

- Updated dependencies [66b75a7]
  - @common-grants/core@0.2.0

## 0.1.3

### Patch Changes

- 4ccacfc: Fix bug in version command

## 0.1.2

### Patch Changes

- 57c75e7: Update checkSpec command to not throw error when optional props are missing

## 0.1.1

### Patch Changes

- Updated dependencies [81ab1fe]
  - @common-grants/core@0.1.1

## 0.1.0

### Minor Changes

- b26d075: Extend check spec to support OpenAPI v3.1 and remove alpha tag from CLI version number
