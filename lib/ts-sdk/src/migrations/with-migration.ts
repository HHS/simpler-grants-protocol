/**
 * Provides the `withMigration()` utility function (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

import type { TransformResult } from "../extensions/types.js";
import { declaredNames, getDeclaredEntry } from "./declared.js";
import { MigrationChainError } from "./errors.js";
import type {
  AnyMigration,
  MigratablePlugin,
  MigratedTransforms,
  MigrationContext,
} from "./types.js";

type PluginTransform = (record: unknown) => TransformResult<unknown>;

/**
 * Attaches a migration to a source plugin pinned to one of its ends, and
 * returns translation functions to the other end. Not a plugin: the source
 * plugin and its `getClient()` keep their own version (ADR 0033).
 *
 * - Plugin at the migration's `from`: `toCommon` runs the plugin's `toCommon`
 *   then the migration's `toCommon`; `fromCommon` runs the migration's
 *   `fromCommon` then the plugin's `fromCommon`.
 * - Plugin at the migration's `to`: `toCommon` runs the plugin's `toCommon`
 *   then the migration's `fromCommon`; `fromCommon` runs the migration's
 *   `toCommon` then the plugin's `fromCommon`.
 *
 * Both take an optional `MigrationContext` for the migration and concatenate
 * errors. Only objects the plugin declares transforms for and the migration
 * declares a step for are exposed.
 *
 * @throws {MigrationChainError} `version-mismatch` when `plugin.protocolVersion`
 * is missing or is neither end of the migration
 *
 * @example
 * ```typescript
 * const toV0_5 = withMigration(pluginV0_4, v0_4ToV0_5);
 * const { result, errors } = toV0_5.Organization.toCommon(sourceRecord);
 * ```
 */
export function withMigration<P extends MigratablePlugin, M extends AnyMigration>(
  plugin: P,
  migration: M
): MigratedTransforms<P, M> {
  const version = plugin.protocolVersion;
  const atFrom = version === migration.from;
  if (!atFrom && version !== migration.to) {
    const actual = version === undefined ? "no protocolVersion" : `protocolVersion "${version}"`;
    throw new MigrationChainError(
      "version-mismatch",
      `withMigration: plugin has ${actual}, but the migration runs from "${migration.from}" to "${migration.to}".`
    );
  }

  const result: Record<string, object> = {};
  for (const name of declaredNames(plugin.schemas)) {
    const step = getDeclaredEntry(migration.schemas, name);
    if (step === undefined) continue;
    const source = getDeclaredEntry(plugin.schemas, name)!;
    const pluginToCommon = source.toCommon as PluginTransform;
    const pluginFromCommon = source.fromCommon as PluginTransform;
    const [toTarget, fromTarget] = atFrom
      ? [step.toCommon, step.fromCommon]
      : [step.fromCommon, step.toCommon];

    result[name] = {
      toCommon: (record: unknown, context?: MigrationContext) =>
        sequence(pluginToCommon(record), out => toTarget(out, context)),
      fromCommon: (record: unknown, context?: MigrationContext) =>
        sequence(fromTarget(record, context), pluginFromCommon),
    };
  }
  return result as MigratedTransforms<P, M>;
}

/** Runs `next` on `first`'s result and concatenates both errors. */
function sequence(
  first: TransformResult<unknown>,
  next: PluginTransform
): TransformResult<unknown> {
  const second = next(first.result);
  return { result: second.result, errors: [...first.errors, ...second.errors] };
}
