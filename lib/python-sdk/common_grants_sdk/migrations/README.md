# Migrations

Translate records between CommonGrants protocol versions ([ADR 0034](https://commongrants.org/governance/adr/0034-plugin-version-migrations/)). Import from `common_grants_sdk.migrations`.

A migration step covers one adjacent version pair and runs in both directions. It is a transforms-only [plugin](../extensions/README.md): per object, the source schema is the older version and the common schema is the newer one, so `to_common` upgrades and `from_common` downgrades. First-party steps for the demonstration chain land with [#585](https://github.com/HHS/simpler-grants-protocol/issues/585).

## Writing a step

```python
from common_grants_sdk.extensions import TransformError, TransformResult
from common_grants_sdk.migrations import (
    MigrationContext,
    MigrationObjectInput,
    Resolvers,
    define_migration,
)
from common_grants_sdk.schemas.pydantic.models.references import OppRef


def upgrade(record: CompetitionV04 | dict, context: MigrationContext | None = None):
    data = record.model_dump(by_alias=True, exclude_unset=True) if not isinstance(record, dict) else dict(record)
    opp_id = data.pop("opportunityId")
    resolver = context.resolvers.opportunity if context is not None else None
    resolved = resolver(opp_id) if resolver is not None else None
    if resolved is not None:
        data["opportunity"] = {"id": opp_id, "title": resolved.title}
        return TransformResult(result=data, errors=[])
    data["opportunity"] = {"id": opp_id}
    return TransformResult(
        result=data,
        errors=[
            TransformError(
                "could not resolve opportunity",
                code="migration.unresolved",
                path="opportunity.title",
                source_value=opp_id,
            )
        ],
    )


def downgrade(record: CompetitionV05 | dict, context: MigrationContext | None = None):
    data = record.model_dump(by_alias=True, exclude_unset=True) if not isinstance(record, dict) else dict(record)
    opp = data.pop("opportunity")
    data["opportunityId"] = opp["id"]
    return TransformResult(result=data, errors=[])


v0_4_to_v0_5 = define_migration(
    from_version="0.4.0",
    to_version="0.5.0",
    schemas={
        "Competition": MigrationObjectInput(
            from_schema=CompetitionV04,
            to_schema=CompetitionV05,
            upgrade=upgrade,
            downgrade=downgrade,
        )
    },
)

# Without a resolver: one `migration.unresolved` error at `opportunity.title`.
v0_4_to_v0_5.schemas.Competition.to_common({"id": comp_id, "opportunityId": opp_id})

# With one: no errors.
v0_4_to_v0_5.schemas.Competition.to_common(
    {"id": comp_id, "opportunityId": opp_id},
    MigrationContext(resolvers=Resolvers(opportunity=lambda oid: OppRef(id=oid, title="Opportunity title"))),
)
```

`define_migration()` fills `meta` with a `name` such as `commongrants-migration-v0.4-v0.5`, a `source_system` of `"commongrants"`, `capabilities=["transforms"]`, `migrates_from=from_version`, and `protocol_version=to_version`. Its `from_version` and `to_version` must be adjacent known protocol versions, oldest first; otherwise it raises `PluginDefinitionError`. Its `get_client()` always returns a plain client pinned to `to_version` (copying a supplied `Config` when its version differs, so `CG_API_VERSION` or a caller's config never overrides `to_version`).

## What each transform does

1. Parses the input with the source version's schema. Failures become `TransformError` entries without a `code`, and the step continues on the unparsed input (or partial `dict`).
2. Runs the author function with a guarded `MigrationContext`. A thrown exception becomes a `TransformError` with only the exception type in the message and the exception itself on `cause`, and `result` stays the record passed to the step; transforms never raise for data problems.
3. Validates the output against the target version's schema, even after the step reported losses. Validation failures at or below a path already covered by an input parse error or a target-version step error are left out, so a missing `opportunity.title` gets one `migration.unresolved` entry, not a second validation error. `migration.dropped` and `migration.narrowed` name source-version paths, so they never suppress target validation failures.
4. Returns the validated model on success, or the step's unvalidated output as a plain `dict` on failure, with no fields stripped.

Authoring notes:

- **Error paths:** Paths use the ADR 0034 format: dot notation with wire names, and keys that aren't plain identifiers in brackets, such as `identifiers["org:us:ein"].allIds`. Build the paths of losses a step reports with `format_path()` so they match validation paths; ADR 0022 `build_transforms()` errors use `".".join(...)` paths and won't suppress them.
- **Model re-validation:** Models passed to or returned by a step are always rebuilt: their contents are validated again into new instances (because a model may have been changed after it was built), and defaults that were never set stay unset, except non-empty values from a `default_factory`. If a schema has a non-idempotent validator (one that changes its own output again, such as dividing a percentage by 100, or can't accept it, such as decoding a string) or uses a `TypedDict` with field aliases, return a `dict` of the values the validator expects, and pass one as input too. Models inside a dataclass or named tuple are not re-validated.
- **Guarded resolvers:** A resolver that raises or returns `None` produces a `migration.unresolved` error with any raised exception attached as `cause` (synthesized at `opportunity.title` when the step didn't report it). When a step reports `migration.unresolved` itself, set `source_value` to the ID it looked up so the wrapper attaches the exception to the right error.

## Chaining steps

```python
from common_grants_sdk.migrations import chain_migrations

to_v0_5 = chain_migrations(v0_3_to_v0_4, v0_4_to_v0_5)
to_v0_5.schemas.Organization.to_common(org_v0_3)  # 0.3.0 to 0.5.0
to_v0_5.schemas.Organization.from_common(org_v0_5)  # 0.5.0 to 0.3.0
```

Each step's `to_version` must equal the next step's `from_version`; otherwise `chain_migrations()` raises `MigrationChainError` with `reason="not-adjacent"`, and with no steps it raises `reason="empty"`. A chain is a `Migration`, so chains can be chained.

Per object, `to_common` runs the steps that declare it in order and `from_common` runs them in reverse, threading the same context. Only the first declaring step parses its input. A step whose output fails validation still passes its partial `dict` on, errors are concatenated in the order the steps ran, and later steps skip validation failures at or below a path already reported by a target-version error (not `migration.dropped` or `migration.narrowed`).

## Attaching a chain to a plugin

```python
from common_grants_sdk.migrations import with_migration

orgs = with_migration(plugin_v0_4, v0_4_to_v0_5)
out = orgs.Organization.to_common(source_record, context)
```

`with_migration()` returns a `MigratedTransforms` object, not a `Plugin`, so the plugin and its `get_client()` keep their own version. The plugin can sit at either end; `to_common` always goes from the source system to the other end, and `from_common` comes back:

| Plugin at                 | `to_common`                                    | `from_common`                                    |
| ------------------------- | ---------------------------------------------- | ------------------------------------------------ |
| migration `from_version`  | plugin `to_common`, then migration `to_common` | migration `from_common`, then plugin `from_common` |
| migration `to_version`    | plugin `to_common`, then migration `from_common` | migration `to_common`, then plugin `from_common` |

Both forward the optional context to the migration and concatenate errors. Only objects for which both the plugin declares transforms and the migration declares a step are exposed. A plugin whose `protocol_version` is missing or matches neither end raises `MigrationChainError` with `reason="version-mismatch"`. When a plugin uses `build_transforms()`, write its `from_common` mappings against camelCase wire names because the migration hands it a validated model.

## Errors

Losses use the `code` on `TransformError`:

| Code                   | Meaning                                                     |
| ---------------------- | ----------------------------------------------------------- |
| `migration.dropped`    | The target version has no place for a field that was set    |
| `migration.unresolved` | The target version requires a field the source can't supply |
| `migration.narrowed`   | The value is kept but reduced to fit the target type        |

> **PII warning:** The SDK does **not** redact by default. `source_value` and `cause` can contain applicant data, and `path` can include map keys from the record (such as `otherDates` or `customFields` keys). Redact or omit them before logging, as with any [`TransformError`](../extensions/README.md#error-handling).

## API

Exports from `common_grants_sdk.migrations`:

| Export                 | Kind     | Description                                                                                                       |
| ---------------------- | -------- | ----------------------------------------------------------------------------------------------------------------- |
| `define_migration`     | function | Compiles a step into a `Migration`.                                                                               |
| `chain_migrations`     | function | Composes adjacent steps into one `Migration`.                                                                     |
| `with_migration`       | function | Attaches a migration to a plugin at either end; returns per-object `to_common` / `from_common`.                   |
| `format_path`          | function | Joins wire-name segments in the ADR 0034 format for reported losses.                                              |
| `Migration`            | class    | A transforms-only `Plugin` with `from_version`, `to_version`, `protocol_version`, `meta`, and declared `schemas`. |
| `MigrationSchemas`     | class    | Read-only attribute container for a step's or chain's declared `MigrationSchemaEntry` entries.                    |
| `MigrationSchemaEntry` | class    | A compiled object entry: `source_schema`, `common_schema`, `to_common`, `from_common`.                            |
| `MigratedTransforms`   | class    | Read-only attribute container returned by `with_migration()`, holding `MigratedEntry` entries.                    |
| `MigratedEntry`        | class    | One migrated object's `to_common` / `from_common` callables.                                                      |
| `MigrationObjectInput` | class    | Per-object author input: `from_schema`, `to_schema`, `upgrade`, `downgrade`.                                      |
| `MigrationContext`     | class    | Optional second argument of every migration transform; holds `resolvers`.                                         |
| `Resolvers`            | class    | Synchronous lookup functions supplied in `MigrationContext`.                                                      |
| `MigrationMeta`        | class    | `PluginMeta` subclass adding `migrates_from` (`migratesFrom`).                                                    |
| `MigrationChainError`  | class    | `ValueError` raised when chaining or attaching fails: `reason` is `not-adjacent`, `empty`, or `version-mismatch`. |
| `MigrationTransform`   | protocol | Callable signature for migration transforms (`record`, optional `context`).                                       |
| `MigrationCode`        | type     | `Literal["migration.dropped", "migration.unresolved", "migration.narrowed"]`.                                     |
| `ProtocolVersion`      | type     | Supported protocol versions: `"0.3.0"` through `"0.6.0"`.                                                         |
