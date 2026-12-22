/**
 * Shared types for the migrations module (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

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
