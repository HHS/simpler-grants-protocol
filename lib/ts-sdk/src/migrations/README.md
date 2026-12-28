# Migrations

Translate records between CommonGrants protocol versions ([ADR 0034](https://commongrants.org/governance/adr/0034-plugin-version-migrations/)). Import from `@common-grants/sdk/migrations`.

A migration step covers one adjacent version pair and runs in both directions. It is a transforms-only [plugin](../extensions/README.md): per object, the source schema is the older version and the common schema is the newer one, so `toCommon` upgrades and `fromCommon` downgrades. See [First-party steps](#first-party-steps) for the steps the SDK ships.

## Writing a step

```typescript
import { z } from "zod";
import { defineMigration, resolveReference } from "@common-grants/sdk/migrations";
import { TransformError } from "@common-grants/sdk/extensions";

const CompetitionV0_4 = z.object({ id: z.string(), opportunityId: z.string() });
const CompetitionV0_5 = z.object({
  id: z.string(),
  opportunity: z.object({ id: z.string(), title: z.string() }),
});

export const myV0_4ToV0_5 = defineMigration({
  from: "0.4.0",
  to: "0.5.0",
  schemas: {
    Competition: {
      fromSchema: CompetitionV0_4,
      toSchema: CompetitionV0_5,
      upgrade: (record, context) => {
        const ref = resolveReference(
          context,
          "opportunity",
          record.opportunityId,
          "opportunity.title"
        );
        const errors: TransformError[] = ref.error ? [ref.error] : [];
        return {
          result: {
            id: record.id,
            opportunity: { id: record.opportunityId, title: ref.value?.title },
          },
          errors,
        };
      },
      downgrade: record => ({
        result: { id: record.id, opportunityId: record.opportunity.id },
        errors: [],
      }),
    },
  },
});

// Without a resolver: one `migration.unresolved` error at `opportunity.title`.
myV0_4ToV0_5.schemas.Competition.toCommon({ id: "c1", opportunityId: "o1" });

// With one: no errors.
myV0_4ToV0_5.schemas.Competition.toCommon(
  { id: "c1", opportunityId: "o1" },
  { resolvers: { opportunity: id => ({ id, title: "Opportunity title" }) } }
);
```

`defineMigration()` fills `meta` with a `name` such as `commongrants-migration-v0.4-v0.5`, a `sourceSystem` of `commongrants`, `capabilities: ["transforms"]`, `migratesFrom: from`, and `protocolVersion: to`. Its `getClient()` sends `CG-Version` for the `to` version. The `from` / `to` pair is not checked; keep each step to one adjacent pair.

## What each transform does

1. Parses the input with the source version's schema. Failures become `TransformError`s without a `code`, and the step continues on the unparsed input.
2. Runs the author function with the optional `MigrationContext`. A thrown error becomes a `TransformError` with the error as `cause`, and `result` is the parsed input (the raw input if parsing failed); transforms never throw.
3. Validates the output against the target version's schema, even after the step reported losses. Failures at or below a path the step reported as `migration.unresolved` are left out, so a missing `opportunity.title` gets one entry, not a second validation error. Input parse failures and other errors without a `code` count too. `migration.dropped` and `migration.narrowed` name the source version's field, so they never hide a target failure.
4. Returns the validated value on success, or the step's unvalidated output on failure, with no fields stripped.

Error paths use the ADR 0034 format: dot notation, with keys that aren't plain identifiers in brackets, such as `identifiers["org:us:ein"].id`. Build the paths of the losses a step reports with `formatPath()` so they match validation paths; ADR 0022 `buildTransforms()` errors use `.join(".")` paths and won't suppress them.

## Chaining steps

```typescript
import { chainMigrations } from "@common-grants/sdk/migrations";
import { v0_3ToV0_4 } from "@common-grants/sdk/migrations/v0.3-v0.4";
import { v0_4ToV0_5 } from "@common-grants/sdk/migrations/v0.4-v0.5";

const toV0_5 = chainMigrations(v0_3ToV0_4, v0_4ToV0_5);
toV0_5.schemas.Organization.toCommon(orgV0_3); // 0.3.0 to 0.5.0
toV0_5.schemas.Organization.fromCommon(orgV0_5); // 0.5.0 to 0.3.0
```

Each step's `to` must be the next step's `from`; otherwise `chainMigrations()` throws `MigrationChainError` (`not-adjacent`), and with no steps it throws `empty`. A chain is a migration, so chains can be chained.

Per object, `toCommon` runs the steps that declare it in order and `fromCommon` runs them in reverse, with the same context. Only the first of those steps parses the input. A step whose output fails validation still passes its result on, errors are concatenated in the order the steps ran, and a later step's validation failure at or below a path an earlier step reported as `migration.unresolved`, or without a `code`, is left out.

## Attaching a chain to a plugin

```typescript
import { withMigration } from "@common-grants/sdk/migrations";

const orgs = withMigration(pluginV0_4, v0_4ToV0_5);
const { result, errors } = orgs.Organization.toCommon(sourceRecord, context);
```

`withMigration()` returns translation functions, not a plugin, so the plugin and its `getClient()` keep their own version. The plugin can sit at either end; `toCommon` always goes from the source system to the other end, and `fromCommon` comes back:

| Plugin at        | `toCommon`                                     | `fromCommon`                                     |
| ---------------- | ---------------------------------------------- | ------------------------------------------------ |
| migration `from` | plugin `toCommon`, then migration `toCommon`   | migration `fromCommon`, then plugin `fromCommon` |
| migration `to`   | plugin `toCommon`, then migration `fromCommon` | migration `toCommon`, then plugin `fromCommon`   |

Both forward the optional context to the migration and concatenate errors. If the plugin's transform throws, `result` is `{}` and the error is added as a `TransformError` with the thrown error as `cause`, after any errors the migration already reported. Only objects the plugin declares transforms for and the migration declares a step for are exposed. A plugin whose `protocolVersion` is missing or is neither end throws `MigrationChainError` (`version-mismatch`).

## First-party steps

Each step has its own subpath, so you load only the pairs you use.

| Subpath                                   | Export       | Objects                       |
| ----------------------------------------- | ------------ | ----------------------------- |
| `@common-grants/sdk/migrations/v0.3-v0.4` | `v0_3ToV0_4` | `Organization`                |
| `@common-grants/sdk/migrations/v0.4-v0.5` | `v0_4ToV0_5` | `Competition`, `Organization` |

### `v0_3ToV0_4`

Upgrade moves `ein`, `uei`, and `duns` into `identifiers` keyed `org:us:ein`, `org:us:uei`, and `org:xi:duns`, setting only each identifier's `id`. Values are converted to the `0.4.0` formats: the EIN and DUNS lose their dashes (`12-3456789` and `12-345-6789` become `123456789`) and the UEI is uppercased. A value with no safe conversion, such as the DUNS `123456789-1234`, is kept and reported by validation. A `null` field counts as unset. If the record already has an `identifiers` property, it is overwritten and reported as `migration.dropped`.

Downgrade moves the values back, restoring only the EIN dash, and reports what `0.3.0` can't hold:

| Input at `identifiers["org:us:ein"]` | `ein`                    | Error                           |
| ------------------------------------ | ------------------------ | ------------------------------- |
| `id` only                            | from `id`                | none                            |
| `id` and other `allIds` entries      | from `id`                | `migration.dropped` `.allIds`   |
| `allIds` only, with an active entry  | first active `allIds` id | `migration.narrowed` `.allIds`  |
| `allIds` only, all archived          | unset                    | `migration.dropped` `.allIds`   |
| `registry` set                       | unaffected               | `migration.dropped` `.registry` |

UEI and DUNS behave the same. Every other key under `identifiers`, such as `systemId` or `otherIds`, is reported as `migration.dropped`. Other properties, including `customFields`, pass through in both directions.

### `v0_4ToV0_5`

`Competition` upgrade replaces `opportunityId` with an `opportunity` reference. Its `id` is always `opportunityId`; `title`, and `identifiers` when known, come from the `opportunity` resolver in the `MigrationContext`. Without a resolver, or when it returns `undefined` or throws, the step reports `migration.unresolved` at `opportunity.title`. Each form under `forms.forms` renames `name` to `title`. Downgrade sets `opportunityId` from `opportunity.id` and renames `title` back to `name`; the reference's `title` and `identifiers` preview the opportunity, so they aren't reported. Any other key on the reference is reported as `migration.dropped`.

```typescript
v0_4ToV0_5.schemas.Competition.toCommon(competitionV0_4, {
  resolvers: { opportunity: id => opportunities.get(id) },
});
```

If part of a competition is missing, the step still translates the rest, and validation reports what's missing. If the record already uses a target name (`opportunity` or a form's `title` on upgrade, `opportunityId` or a form's `name` on downgrade), the old value is overwritten and reported as `migration.dropped`.

`Organization` is unchanged on upgrade. Downgrade removes `status`, `aliases`, and `relationships` and reports each one that is set as `migration.dropped`, in that order.

Other properties, including `customFields`, pass through both objects in both directions.

## Errors

Losses use the `code` on `TransformError`:

| Code                   | Meaning                                                     |
| ---------------------- | ----------------------------------------------------------- |
| `migration.dropped`    | The target version has no place for a field that was set    |
| `migration.unresolved` | The target version requires a field the source can't supply |
| `migration.narrowed`   | The value is kept but reduced to fit the target type        |

`sourceValue` and `cause` can contain applicant data; redact before logging, as with any [`TransformError`](../extensions/README.md#error-handling).

## API

The main exports; `index.ts` also exports the supporting types, such as `MigrationTransform` and `MigrationPluginInput`.

| Export                 | Kind      | Description                                                                                                                 |
| ---------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------- |
| `chainMigrations()`    | function  | Composes adjacent steps into one `Migration`.                                                                               |
| `withMigration()`      | function  | Attaches a migration to a plugin at either end; returns per-object `toCommon` / `fromCommon`.                               |
| `MigrationChainError`  | class     | Thrown when a chain is built or attached: `reason` is `not-adjacent`, `empty`, or `version-mismatch`.                       |
| `defineMigration()`    | function  | Compiles a step into a `Migration`.                                                                                         |
| `formatPath()`         | function  | Formats a path segment list in the ADR 0034 format, for the paths of reported losses.                                       |
| `resolveReference()`   | function  | Looks up a value with a context resolver; a missing, `undefined`, or throwing resolver becomes `migration.unresolved`.      |
| `Migration`            | interface | A step: `from`, `to`, `protocolVersion`, `meta`, and per-object `schemas`. Assignable to `Plugin<MigrationPluginInput<S>>`. |
| `MigrationContext`     | interface | Optional second argument of every migration transform; holds `resolvers`.                                                   |
| `MigrationObjectInput` | interface | Per-object author input: `fromSchema`, `toSchema`, `upgrade`, `downgrade`.                                                  |
| `MigrationCode`        | type      | `migration.dropped`, `migration.unresolved`, or `migration.narrowed`.                                                       |
| `ProtocolVersion`      | type      | Versions a step can connect: `0.3.0` through `0.6.0`.                                                                       |
