/**
 * Migration steps between CommonGrants protocol versions (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

export { chainMigrations } from "./chain-migrations.js";
export { defineMigration, type DefineMigrationOptions } from "./define-migration.js";
export { MigrationChainError, type MigrationChainErrorReason } from "./errors.js";
export { formatPath } from "./paths.js";
export { resolveReference, type ResolvedReference } from "./resolve-reference.js";
export { withMigration } from "./with-migration.js";
export type {
  AnyMigration,
  ChainedMigration,
  CompiledMigrationObject,
  CompiledMigrationSchemas,
  MigratablePlugin,
  MigratedTransforms,
  Migration,
  MigrationCode,
  MigrationContext,
  MigrationMeta,
  MigrationObjectInput,
  MigrationPluginInput,
  MigrationTransform,
  ProtocolVersion,
} from "./types.js";
