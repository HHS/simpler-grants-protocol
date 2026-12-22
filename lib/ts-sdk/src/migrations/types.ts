/**
 * Shared types for the migrations module (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

import type { z } from "zod";
import type { Plugin } from "../extensions/define-plugin.js";
import type { PluginMeta, TransformResult } from "../extensions/types.js";
import type { OppRef } from "../types.js";

/**
 * CommonGrants protocol versions a migration step can connect.
 *
 * Defined here rather than reusing the experimental client's supported
 * versions, which do not include `0.3.0`.
 */
export type ProtocolVersion = "0.3.0" | "0.4.0" | "0.5.0" | "0.6.0";

/**
 * Codes a migration step sets on `TransformError.code` for a field it could
 * not carry across a version pair.
 *
 * - `migration.dropped`: the target version has no place for a field that was set
 * - `migration.unresolved`: the target version requires a field the source can't supply
 * - `migration.narrowed`: the value is kept but reduced to fit the target type
 */
export type MigrationCode = "migration.dropped" | "migration.unresolved" | "migration.narrowed";

// ############################################################################
// Public types - MigrationContext
// ############################################################################

/**
 * Lookups a step uses to fill data the source version lacks, passed as the
 * optional second argument of every migration transform. A chain passes the
 * same context to each step.
 *
 * Resolvers are synchronous so transforms stay synchronous: fetch what you
 * need first, then look it up during the migration.
 */
export interface MigrationContext {
  resolvers?: {
    /** Returns the opportunity reference (`id`, `title`, optional `identifiers`) for an opportunity ID, or `undefined` if unknown. */
    opportunity?: (id: string) => OppRef | undefined;
  };
}

/** A migration transform: the ADR 0022 shape plus an optional {@link MigrationContext}. */
export type MigrationTransform<In, Out> = (
  record: In,
  context?: MigrationContext
) => TransformResult<Out>;

// ############################################################################
// Public types - MigrationObjectInput, CompiledMigrationObject
// ############################################################################

/**
 * Author-provided input for one object in a migration step.
 *
 * The function slots are loose on the input side (`record: any`) for the same
 * reason as `FunctionsSchemaInput` in `definePlugin()`: a multi-key
 * `defineMigration()` can't infer per-entry types to check an inline function.
 * The compiled transforms are typed from `fromSchema` and `toSchema`.
 */
export interface MigrationObjectInput<
  From extends z.ZodType = z.ZodType,
  To extends z.ZodType = z.ZodType,
> {
  /** Schema of the object in the step's `from` version. */
  fromSchema: From;
  /** Schema of the object in the step's `to` version. */
  toSchema: To;
  /** Maps a `from` record to the `to` version. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  upgrade: (record: any, context?: MigrationContext) => TransformResult<unknown>;
  /** Maps a `to` record back to the `from` version. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  downgrade: (record: any, context?: MigrationContext) => TransformResult<unknown>;
}

/**
 * Compiled output for one object in a migration: the ADR 0022 plugin entry
 * shape, where the source schema is the `from` version and the common schema
 * is the `to` version.
 */
export interface CompiledMigrationObject<From, To> {
  sourceSchema: z.ZodType<From>;
  commonSchema: z.ZodType<To>;
  /** Upgrades a `from` record to the `to` version. */
  toCommon: MigrationTransform<From, To>;
  /** Downgrades a `to` record to the `from` version. */
  fromCommon: MigrationTransform<To, From>;
}

/** Maps each declared object to its compiled migration entry. */
export type CompiledMigrationSchemas<S> = {
  [K in keyof S]: S[K] extends MigrationObjectInput<infer From, infer To>
    ? CompiledMigrationObject<z.infer<From>, z.infer<To>>
    : never;
};

// ############################################################################
// Public types - Migration
// ############################################################################

/** `meta` on a migration: plugin identity plus the version pair. */
export type MigrationMeta<F extends ProtocolVersion, T extends ProtocolVersion> = PluginMeta & {
  /** The step's `from` version, used for the adjacency check when chaining. */
  migratesFrom: F;
  protocolVersion: T;
};

/**
 * The `Plugin` input a migration corresponds to: each declared object as a
 * transform-only entry. A `Migration<F, T, S>` is assignable to
 * `Plugin<MigrationPluginInput<S>>`.
 */
export type MigrationPluginInput<S> = {
  [K in keyof S]: S[K] extends CompiledMigrationObject<infer From, infer To>
    ? {
        sourceSchema: z.ZodType<From>;
        commonSchema: z.ZodType<To>;
        toCommon: (source: From) => TransformResult<To>;
        fromCommon: (common: To) => TransformResult<From>;
      }
    : never;
};

/**
 * A migration step or chain (ADR 0034): a transforms-only ADR 0022 plugin
 * bound to its `to` version. `schemas` holds the default schema-only entries
 * of every plugin plus one compiled entry per declared object.
 */
export interface Migration<
  F extends ProtocolVersion = ProtocolVersion,
  T extends ProtocolVersion = ProtocolVersion,
  S = object,
> extends Omit<Plugin, "schemas" | "meta" | "protocolVersion"> {
  readonly from: F;
  readonly to: T;
  readonly protocolVersion: T;
  readonly meta: MigrationMeta<F, T>;
  readonly schemas: Omit<DefaultPluginSchemas, Extract<keyof S, keyof DefaultPluginSchemas>> & S;
}

/** The schema-only entries every plugin carries for the extensible objects. */
type DefaultPluginSchemas = Plugin<object>["schemas"];

// ############################################################################
// Public types - ChainedMigration, MigratedTransforms
// ############################################################################

/**
 * Any migration, whatever objects it declares. A concrete `Migration` isn't
 * assignable to the default `Migration` once it declares an extensible object,
 * since the default types that entry as schema-only.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type AnyMigration = Migration<ProtocolVersion, ProtocolVersion, any>;

/**
 * Keys of a `schemas` map whose entry has transforms, leaving out the default
 * schema-only entries.
 *
 * @internal
 */
export type DeclaredKeys<Schemas> = {
  [K in keyof Schemas]-?: NonNullable<Schemas[K]> extends {
    toCommon: (...args: never[]) => unknown;
  }
    ? K
    : never;
}[keyof Schemas];

/** Declared object names across a union of migrations. */
type StepDeclaredKeys<M> = M extends AnyMigration ? DeclaredKeys<M["schemas"]> : never;

type StepEntry<M extends AnyMigration, K> = K extends keyof M["schemas"] ? M["schemas"][K] : never;

/** The `from`-side record type of object `K` in migration `M`. */
type StepSource<M extends AnyMigration, K> =
  StepEntry<M, K> extends { toCommon: MigrationTransform<infer From, unknown> } ? From : unknown;

/** The `to`-side record type of object `K` in migration `M`. */
type StepTarget<M extends AnyMigration, K> =
  StepEntry<M, K> extends { fromCommon: MigrationTransform<infer To, unknown> } ? To : unknown;

/** Source type of `K` in the first step that declares it. */
type FirstSource<Steps, K> = Steps extends readonly [infer Head extends AnyMigration, ...infer Rest]
  ? K extends DeclaredKeys<Head["schemas"]>
    ? StepSource<Head, K>
    : FirstSource<Rest, K>
  : unknown;

/** Target type of `K` in the last step that declares it. */
type LastTarget<Steps, K> = Steps extends readonly [...infer Rest, infer Last extends AnyMigration]
  ? K extends DeclaredKeys<Last["schemas"]>
    ? StepTarget<Last, K>
    : LastTarget<Rest, K>
  : unknown;

type ChainFrom<Steps> = Steps extends readonly [infer Head extends AnyMigration, ...unknown[]]
  ? Head["from"]
  : ProtocolVersion;

type ChainTo<Steps> = Steps extends readonly [...unknown[], infer Last extends AnyMigration]
  ? Last["to"]
  : ProtocolVersion;

/**
 * The migration `chainMigrations()` returns: from the first step's `from` to
 * the last step's `to`, with one entry per object any step declares.
 */
export type ChainedMigration<Steps extends readonly AnyMigration[]> = Migration<
  ChainFrom<Steps>,
  ChainTo<Steps>,
  {
    [K in StepDeclaredKeys<Steps[number]>]: CompiledMigrationObject<
      FirstSource<Steps, K>,
      LastTarget<Steps, K>
    >;
  }
>;

/** The parts of a plugin `withMigration()` reads. */
export interface MigratablePlugin {
  protocolVersion?: ProtocolVersion;
  schemas: object;
}

type PluginSource<P extends MigratablePlugin, K> = K extends keyof P["schemas"]
  ? P["schemas"][K] extends { toCommon: (source: infer Source) => unknown }
    ? Source
    : unknown
  : unknown;

/** `true` when `A` and `B` are the same type, so a union on either side doesn't match a literal. */
type SameVersion<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false;

/**
 * The target-version record type: the migration's `to` side for a plugin at
 * its `from`, the `from` side for a plugin at its `to`, or either when the
 * plugin's `protocolVersion` or the migration's ends aren't literal types.
 * `definePlugin()` types `protocolVersion` as `ProtocolVersion | undefined`,
 * so its plugins get the union.
 */
type MigratedTarget<P extends MigratablePlugin, M extends AnyMigration, K> =
  SameVersion<P["protocolVersion"], M["from"]> extends true
    ? StepTarget<M, K>
    : SameVersion<P["protocolVersion"], M["to"]> extends true
      ? StepSource<M, K>
      : StepSource<M, K> | StepTarget<M, K>;

/**
 * Translation functions `withMigration()` returns, per object the plugin
 * declares transforms for and the migration declares a step for. Not a plugin:
 * there is no `schemas`, `meta`, or `getClient()`.
 */
export type MigratedTransforms<P extends MigratablePlugin, M extends AnyMigration> = {
  [K in Extract<DeclaredKeys<P["schemas"]>, DeclaredKeys<M["schemas"]>>]: {
    /** Source-system record to the target version. */
    toCommon: MigrationTransform<PluginSource<P, K>, MigratedTarget<P, M, K>>;
    /** Target-version record back to the source system. */
    fromCommon: MigrationTransform<MigratedTarget<P, M, K>, PluginSource<P, K>>;
  };
};
