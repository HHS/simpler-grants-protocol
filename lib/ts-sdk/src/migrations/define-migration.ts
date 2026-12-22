/**
 * Provides the `defineMigration()` utility function (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

import { definePlugin } from "../extensions/define-plugin.js";
import type { PluginMeta } from "../extensions/types.js";
import type { ClientConfig } from "../client/config.js";
import type { AuthMethod } from "../client/auth.js";
import { wrapStep } from "./wrap-step.js";
import type {
  CompiledMigrationSchemas,
  Migration,
  MigrationMeta,
  MigrationObjectInput,
  ProtocolVersion,
} from "./types.js";

/** Options for `defineMigration()`. */
export interface DefineMigrationOptions<
  F extends ProtocolVersion,
  T extends ProtocolVersion,
  S extends Record<string, MigrationObjectInput>,
> {
  /** The older version of the pair. */
  from: F;
  /** The newer version of the pair, which the step binds as its `protocolVersion`. */
  to: T;
  /**
   * Plugin identity, merged over the defaults: a `name` such as
   * `commongrants-migration-v0.4-v0.5` and a `sourceSystem` of `commongrants`.
   * `capabilities` (always `["transforms"]`) and `protocolVersion` (always `to`)
   * are set by `defineMigration()`.
   */
  meta?: Partial<Omit<PluginMeta, "capabilities" | "protocolVersion">>;
  /** Per object: the schema on each side and the two directions. */
  schemas: S;
}

/**
 * Compiles a migration step into a transforms-only ADR 0022 plugin.
 *
 * Per object, `fromSchema` becomes `sourceSchema`, `toSchema` becomes
 * `commonSchema`, `upgrade` becomes `toCommon`, and `downgrade` becomes
 * `fromCommon`. Each transform parses its input, runs the author function with
 * the optional `MigrationContext`, and validates the output even after losses
 * were reported. The `from` / `to` pair itself is not checked; `chainMigrations()`
 * checks adjacency between steps.
 *
 * @example
 * ```typescript
 * const v0_4ToV0_5 = defineMigration({
 *   from: "0.4.0",
 *   to: "0.5.0",
 *   schemas: {
 *     Organization: { fromSchema: OrgV0_4, toSchema: OrgV0_5, upgrade, downgrade },
 *   },
 * });
 * const { result, errors } = v0_4ToV0_5.schemas.Organization.toCommon(org);
 * ```
 */
export function defineMigration<
  const F extends ProtocolVersion,
  const T extends ProtocolVersion,
  const S extends Record<string, MigrationObjectInput>,
>(options: DefineMigrationOptions<F, T, S>): Migration<F, T, CompiledMigrationSchemas<S>> {
  const { from, to, schemas: schemasInput } = options;

  const meta: MigrationMeta<F, T> = {
    ...options.meta,
    name: options.meta?.name ?? defaultMigrationName(from, to),
    sourceSystem: options.meta?.sourceSystem ?? "commongrants",
    capabilities: ["transforms"],
    migratesFrom: from,
    protocolVersion: to,
  };

  const compiled: Record<string, object> = {};
  for (const [name, entry] of Object.entries(schemasInput)) {
    const { fromSchema, toSchema } = entry;
    compiled[name] = {
      sourceSchema: fromSchema,
      commonSchema: toSchema,
      toCommon: wrapStep(entry.upgrade, fromSchema, toSchema),
      fromCommon: wrapStep(entry.downgrade, toSchema, fromSchema),
    };
  }

  return createMigration(from, to, meta, compiled) as Migration<F, T, CompiledMigrationSchemas<S>>;
}

/**
 * Builds a `Migration` from compiled per-object entries: `definePlugin()`
 * supplies the default schema-only entries and a client pinned to `to`.
 *
 * @internal
 */
export function createMigration(
  from: ProtocolVersion,
  to: ProtocolVersion,
  meta: MigrationMeta<ProtocolVersion, ProtocolVersion>,
  compiled: Record<string, object>
): Migration {
  const base = definePlugin({ meta, protocolVersion: to });

  // Cast is safe: the runtime object mirrors Migration, but TypeScript can't
  // verify the per-key compiled entries built at runtime.
  return {
    ...base,
    from,
    to,
    protocolVersion: to,
    meta,
    schemas: { ...base.schemas, ...compiled },
    getClient(config?: ClientConfig & { auth?: AuthMethod }) {
      return base.getClient({ ...config, version: config?.version ?? to });
    },
  } as unknown as Migration;
}

/** Default `meta.name` for a version pair, e.g. `commongrants-migration-v0.4-v0.5`. */
export function defaultMigrationName(from: ProtocolVersion, to: ProtocolVersion): string {
  return `commongrants-migration-v${shortVersion(from)}-v${shortVersion(to)}`;
}

/** `"0.4.0"` to `"0.4"`. */
function shortVersion(version: ProtocolVersion): string {
  return version.split(".").slice(0, 2).join(".");
}
