/**
 * Composition errors for migrations (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

/** Why a chain could not be built or attached. */
export type MigrationChainErrorReason = "not-adjacent" | "empty" | "version-mismatch";

/**
 * Thrown when a chain is built or attached, never during a migration:
 * non-adjacent steps, no steps, or a plugin on neither end of the chain.
 * These are programming errors, not data problems.
 */
export class MigrationChainError extends Error {
  readonly reason: MigrationChainErrorReason;

  constructor(reason: MigrationChainErrorReason, message: string) {
    super(message);
    this.name = "MigrationChainError";
    this.reason = reason;
  }
}
