---
title: Separating API templates from the protocol monorepo
description: ADR documenting the decision to retire cg init and maintain one CommonGrants API template per language in standalone repositories.
---

:::note[Amended 2026-12-09]
This ADR was amended to make two changes:

- **The 90-day commit-pinned `template.json` bridge is dropped.** Starting in [`@typespec/compiler@1.17.0`](https://unpkg.com/@typespec/compiler@1.17.0/dist/src/init/template-source/uri-template-source.js), `UriTemplateSource.readFile` confines every template file to the manifest's base URL directory (`refs/heads/main/templates/`), so a manifest pointing to commit-pinned URLs cannot work on current CLIs. `templates/` now stays on `main` until the `cg init` retirement release and is removed afterward.
- **The standalone lineup is one template per language.** The [Hono template repository](https://github.com/common-grants/cg-api-template-hono) serves TypeScript and the [FastAPI template repository](https://github.com/common-grants/cg-api-template-fastapi) serves Python. No separate Express repository is maintained.

:::

When this decision was made, the repository root contained five standalone projects outside the pnpm workspace: three `cg init` templates (`quickstart`, `express-js`, and `fast-api`) and two example APIs (`examples/ca-opportunity-example/` and `examples/pa-opportunity-example/`). A [dependency audit](https://github.com/user-attachments/files/31036461/templates-examples-dependency-audit.md) documented their dependencies, automation, and documentation relationships.

Published CLI releases containing remote scaffolding, beginning with [`0.1.0-alpha.2`](https://unpkg.com/@common-grants/cli@0.1.0-alpha.2/dist/services/init.service.js), fetch `templates/template.json` from the `main` branch at runtime, as shown by the [initializer source before this decision](https://github.com/HHS/simpler-grants-protocol/blob/b99d2cfcef34c7dcfde6e5376ae3c7e2b41e116e/lib/cli/src/commands/init/init-service.ts#L6). The manifest lists relative file paths, so TypeSpec resolves those files from the same branch. Changes to the manifest or its referenced files therefore change what installed releases generate. Deleting the manifest causes their initialization command to fail.

The repository's [dependency policy](https://github.com/HHS/simpler-grants-protocol/blob/b99d2cfcef34c7dcfde6e5376ae3c7e2b41e116e/DEPENDENCY_MANAGEMENT.md) moved the root templates and examples to a manual maintenance tier. Their package pins and documentation subsequently drifted, and their workflows have no scheduled or release-triggered signal.

CommonGrants needs maintained TypeScript and Python API templates that help adopters turn existing data sources into working APIs. The current `cg init` distribution model couples those templates to the protocol repository and to already-published CLI releases.

Before this decision, the documentation used these artifacts in different ways. Getting Started generated a small TypeSpec specification from `quickstart`; the TypeScript and Python guides generated framework applications from `express-js` and `fast-api`. From 2025-09-01 through 2026-08-31, npm reported [3,840 downloads of the CLI package](https://api.npmjs.org/downloads/point/2025-09-01:2026-08-31/@common-grants/cli). That package-level proxy does not identify which command ran, so this decision treats reliance on `cg init` as unknown rather than zero.

## Decision

1. **Retire `cg init`.** The `check`, `compile`, and `preview` commands are unaffected. New template repositories will not depend on the CLI's remote manifest.
2. **Move the minimal quickstart into Getting Started.** The guide will present a complete small TypeSpec project, including its package manifest or explicit dependency-install command. Readers will still compile and preview the result without generating it through `cg init`.
3. **Maintain one API template per language in standalone repositories.** The [Hono template repository](https://github.com/common-grants/cg-api-template-hono) is the TypeScript template. The [FastAPI template repository](https://github.com/common-grants/cg-api-template-fastapi) is the Python template, extracted from the existing FastAPI project and refreshed. No separate Express template repository is maintained. Each repository is a directly usable project template with its own documentation, automation, and ownership.
4. **Keep a shared support contract across both repositories while allowing framework-native design.** Each template will provide a runnable CommonGrants API from an existing data source. Framework-native project structure and deployment choices may differ.
5. **Remove the root `templates/` directory after `cg init` is retired.** The TypeScript and Python guides point to the Hono and FastAPI repositories and explain how their SDK and plugin boundaries connect existing data to CommonGrants. The standalone templates are refreshed against supported published packages rather than copied directly. After the `cg init` retirement release, the whole `templates/` directory is removed, including `quickstart`, `express-js`, `fast-api`, and `template.json`, together with its monorepo CI and maintenance documentation.
6. **Delete the root `examples/` directory.** This includes the legacy CA and PA applications, `examples/README.md`, and the unreferenced `examples/opportunity_example.py`. The active [California](https://github.com/agilesix/cg-api-ca/tree/55f535fdbb3747e4c8b05fea4ef2f8293df492a1) and [Pennsylvania](https://github.com/agilesix/cg-api-pa/tree/4d067a4559cb51aefa10290a11314ef37e8a8cb9) API repositories are separate and unaffected. Comparison with the pinned legacy [CA](https://github.com/HHS/simpler-grants-protocol/tree/b99d2cfcef34c7dcfde6e5376ae3c7e2b41e116e/examples/ca-opportunity-example) and [PA](https://github.com/HHS/simpler-grants-protocol/tree/b99d2cfcef34c7dcfde6e5376ae3c7e2b41e116e/examples/pa-opportunity-example) trees found no behavior that requires retaining either legacy application as a second executable reference.
7. **Remove `templates/`, including `template.json`, after the `cg init` retirement release, with no compatibility bridge.** `templates/` stays intact on `main` until the retirement release publishes. It is then removed from `main`. Older installed CLIs fail `cg init` with a download error; their `check`, `compile`, and `preview` commands are unaffected.

An earlier version of this decision kept `template.json` on `main` for 90 days, rewritten to point every template file to an absolute raw GitHub URL pinned to the final monorepo commit. That relied on TypeSpec [leaving absolute template file URLs unchanged](https://unpkg.com/@typespec/compiler@1.13.0/dist/src/utils/misc.js), which held through `@typespec/compiler@1.16.0`. Starting in [`@typespec/compiler@1.17.0`](https://unpkg.com/@typespec/compiler@1.17.0/dist/src/init/template-source/uri-template-source.js), `UriTemplateSource.readFile` passes each `files[].path` through `validateTemplateRelativePath` and rejects any resolved URL outside the manifest's own base URL directory (`refs/heads/main/templates/`). A commit-pinned URL falls outside that directory, so the bridge would fail on `@common-grants/cli` `0.4.1` through `0.6.0`, on fresh installs of `0.1.1` through `0.4.0` (whose compiler range resolves to a current release), and on `npx` runs of `0.1.0-alpha.2` and `0.1.0-alpha.3`.

The retirement release must announce the `cg init` retirement and the replacement template repositories in the release and documentation. Until `templates/` is removed, its content is unsupported: it receives no dependency updates and has no compatibility guarantee with future package releases.

Each standalone template is a supported developer-tooling surface. Before `templates/` is removed, each repository must have:

- a named owner and documented maintenance expectations;
- integration with the applicable CommonGrants SDK for request and response validation;
- a generated OpenAPI document and automated CommonGrants contract validation;
- dependency automation and tests against its supported SDK range.

Package-local example code under `lib/ts-sdk/examples/` and `lib/python-sdk/examples/` remains inside package boundaries and under package CI. References from those examples to the legacy CA and PA backends are part of the migration: they must point to a maintained template, package-local mock, or active external API before the root `examples/` directory is deleted.

### Positive consequences

- TypeScript and Python users each receive one intentional, directly usable template.
- Template repositories can evolve, test, and automate dependencies on framework-specific schedules without adding application dependencies to the protocol monorepo.
- The quickstart remains a complete evaluator path without preserving a generator for a small TypeSpec project.
- Installed CLIs keep a working `cg init` until the retirement release, because `templates/` stays on `main` until then.
- After removal, `main` is no longer a runtime template source for installed CLI releases, and no security-sensitive runtime manifest or digest-verification workflow has to be kept on `main` for 90 days.
- Each language has one default path, so documentation does not have to explain a choice between TypeScript frameworks.
- Existing FastAPI work remained available as migration input rather than being discarded and recreated.

### Negative consequences

- Two repositories require ownership, dependency automation, CI, documentation, and periodic compatibility work.
- Shared behavior can drift across templates unless common contract outcomes are tested consistently.
- SDK releases and breaking changes require coordination with repositories outside the monorepo.
- Adopters who want Express must adapt the Hono template or build directly on `@common-grants/sdk`.
- `templates/template.json` remains a runtime input on `main` until the retirement release.
- Older installed CLIs lose `cg init` as soon as `templates/` is removed, with no transition window, and that behavior cannot be changed in packages users already installed.

### Criteria

1. **Consumer fit** — help an adopter turn an existing data source into a working CommonGrants API through a framework they can use.
2. **Language coverage** — support TypeScript and Python as distinct language starter paths.
3. **Evaluator clarity** — let a new reader create, compile, and preview a complete small specification without requiring application scaffolding.
4. **Independent freshness** — give every maintained template automated dependency and compatibility signals appropriate to its framework.
5. **Clear ownership** — make every supported template's maintenance responsibility and lifecycle explicit.
6. **Protocol-repository focus** — remove standalone application dependency trees and framework release cadence from the protocol monorepo.
7. **Compatibility** — account explicitly for affected published CLIs whose manifest URL cannot be changed.
8. **Integrity** — do not retain a mutable runtime template manifest on `main` after `cg init` is retired.
9. **Migration safety** — verify a replacement before deleting the corresponding monorepo project.

### Options considered

- **Keep and refresh all templates in this monorepo** — Rejected.
- **Move all maintained templates into one external repository** — Rejected.
- **Treat artifact classes differently: move the quickstart into the guide, maintain one standalone template per language, and delete the legacy examples** — Selected.
- **Use one standalone repository per framework template** — Rejected.
- **Retire all full application templates** — Rejected.

Standalone repositories are selected because the template portfolio is an intentional developer-tooling product, while the protocol monorepo is not the right maintenance boundary for framework applications. Staleness in the legacy projects is evidence that they need explicit ownership and automation, not evidence that their user journeys should be removed. One template per language, Hono for TypeScript and FastAPI for Python, is selected over one repository per framework because a second TypeScript template would duplicate SDK compatibility, dependency, and documentation work and require guidance on choosing between frameworks, without evidence that adopters need both.

The location decision does not determine the transition for installed CLIs, whose manifest URL cannot be changed. Four compatibility options were considered separately:

| Compatibility option                                      | Primary benefit                                                   | Primary cost                                                                                   | Result                                                  |
| --------------------------------------------------------- | ----------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| Preserve the legacy manifest forever                      | Avoids intentionally breaking installed `cg init`                 | Keeps an unsupported remote-scaffolding contract and removal duty                              | Rejected                                                |
| Keep a 90-day commit-pinned bridge                        | Would give users a bounded transition with immutable files        | Infeasible: `@typespec/compiler >= 1.17.0` rejects commit-pinned file URLs                     | Rejected (infeasible on `@typespec/compiler >= 1.17.0`) |
| Keep `templates/` unchanged for a window after retirement | Gives installed clients a bounded transition window               | Keeps mutable, unsupported template content on `main` without an integrity check (Criterion 8) | Rejected                                                |
| Remove the manifest after the retirement release          | Ends the `main` runtime contract once the retirement is published | Breaks `cg init` in installed clients without a transition window                              | Selected                                                |

A permanent manifest conflicts with the decision to end the unsupported runtime contract. The commit-pinned bridge is infeasible on `@typespec/compiler >= 1.17.0`, as noted above. Leaving `templates/` unchanged, with its relative paths, for a window after retirement is technically feasible under `UriTemplateSource.readFile`, but it is rejected because it leaves mutable, unsupported executable content on `main` after `cg init` is retired (Criterion 8). Keeping `templates/` intact until the retirement CLI ships and then removing all of it is feasible, gives notice through the retirement release, and ends the runtime contract without maintaining a bridge that cannot work.

## Evaluation

### Side-by-side

- ✅ Criterion met
- ❌ Criterion not met
- 🟡 Partially met or requires additional work

This matrix evaluates the template portfolio and location criteria. CLI compatibility and manifest integrity are evaluated by the separate compatibility decision above.

| Criteria                  | Keep in monorepo | One external repository | One per language | One per framework | Retire all templates |
| ------------------------- | :--------------: | :---------------------: | :--------------: | :---------------: | :------------------: |
| Consumer fit              |        ✅        |           ✅            |        ✅        |        ✅         |          ❌          |
| Language coverage         |        ✅        |           ✅            |        ✅        |        ✅         |          ❌          |
| Evaluator clarity         |        ✅        |           ✅            |        ✅        |        ✅         |          ✅          |
| Independent freshness     |        🟡        |           🟡            |        ✅        |        ✅         |          ✅          |
| Clear ownership           |        🟡        |           ✅            |        ✅        |        ✅         |          ✅          |
| Protocol-repository focus |        ❌        |           ✅            |        ✅        |        ✅         |          ✅          |
| Migration safety          |        ✅        |           🟡            |        ✅        |        ✅         |          ❌          |

### Keep and refresh templates in this monorepo

:::note[Bottom line]
This option is best if keeping applications with the protocol is more important than separating their framework-specific dependencies and release schedules.
:::

- **Pros**
  - Preserves the existing projects and documentation relationships with the least relocation work.
  - Keeps protocol and template changes available to one pull request and one CI system.
  - Avoids creating additional repositories.
- **Cons**
  - Retains the three legacy `cg init` application and specification projects and their framework maintenance in the protocol monorepo.
  - Preserves the current runtime coupling unless `cg init` is separately retired.
  - Repeats the maintenance model that failed to detect or correct the current drift.

### Move maintained templates into one external repository

:::note[Bottom line]
This option is best if centralized template governance is more important than independent framework maintenance and direct repository-template ergonomics.
:::

- **Pros**
  - Removes application dependencies from the protocol monorepo.
  - Provides one place for shared policy, documentation, and contract tests.
  - Requires less repository administration than one repository per framework.
- **Cons**
  - Shares repository governance and settings across Python and TypeScript tooling.
  - A repository containing several projects is not directly usable as one framework-specific repository template without another selection mechanism.
  - Repository-wide maintenance gaps can affect every framework path even when project checks are path-scoped.

### Maintain one template per language

:::note[Bottom line]
This option is best if one well-maintained starter per language is more important than offering a choice of frameworks within a language.
:::

- **Pros**
  - Provides TypeScript and Python paths with two repositories.
  - Gives each language one default onboarding path.
  - Avoids duplicated TypeScript compatibility, dependency, and documentation work.
  - Each repository can be consumed directly without a central runtime manifest.
- **Cons**
  - Drops the legacy Express path; Express adopters adapt the Hono template or build directly on the SDK.
  - Common capabilities can drift across the two templates without shared contract outcomes and release checks.

### Use one standalone repository per framework template

:::note[Bottom line]
This option is best if each framework, including more than one per language, should provide a directly usable, independently maintained path, while accepting a maintenance commitment for every framework.
:::

- **Pros**
  - Express, Hono, and FastAPI would remain distinct supported choices.
  - Each repository can use framework-native dependency automation, CI, documentation, and maintenance practices.
  - The existing Express project could be extracted and refreshed rather than dropped.
- **Cons**
  - Three repositories increase administration and cross-repository coordination.
  - Two TypeScript templates duplicate SDK compatibility, dependency, and documentation work.
  - Documentation must explain the two TypeScript choices and their deployment trade-offs.
  - Extracting and refreshing Express adds migration work without evidence that adopters need a second TypeScript framework.

### Retire all full application templates

:::note[Bottom line]
This option is best if reducing maintenance is more important than the developer-tooling commitment to runnable TypeScript and Python API starters.
:::

- **Pros**
  - Eliminates application-template maintenance and cross-repository coordination.
  - Keeps onboarding concentrated in protocol and SDK documentation.
  - Requires no new repository ownership.
- **Cons**
  - Does not provide the TypeScript and Python starter paths.
  - Leaves teams to assemble validation, OpenAPI generation, and project structure themselves.

## Deferred

- **Template creation mechanism beyond direct repository use.** A future `npm create` command or other generator may be considered separately; the standalone repositories do not require a central runtime service.
- **Additional frameworks.** Further framework templates, such as Express or Go, are not selected or rejected by this two-template decision and remain deferred to demonstrated adopter demand. A Go template also depends on a Go SDK.
- **Website treatment of the active CA and PA repositories.** The active repositories remain available; deciding whether and how to present them as reference material is separate documentation work.

## Revisit triggers

- Usability tests show that a maintained template does not improve completion, time, or steps for its intended adopters.
- A template lacks an owner or repeatedly misses its declared SDK compatibility window.
- Adopter demand supports adding a framework template, such as Express or Go, or retiring a language path.
- A shared generator becomes necessary to keep the standalone repositories consistent.
