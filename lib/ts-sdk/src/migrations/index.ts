/**
 * Migration steps between CommonGrants protocol versions (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

export { defineMigration, type DefineMigrationOptions } from "./define-migration.js";
export { formatPath } from "./paths.js";
export { resolveReference, type ResolvedReference } from "./resolve-reference.js";
export type {
  CompiledMigrationObject,
  CompiledMigrationSchemas,
  Migration,
  MigrationCode,
  MigrationContext,
  MigrationMeta,
  MigrationObjectInput,
  MigrationPluginInput,
  MigrationTransform,
  ProtocolVersion,
} from "./types.js";
