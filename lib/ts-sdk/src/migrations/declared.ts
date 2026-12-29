/**
 * Finds the objects a migration or plugin declares transforms for.
 *
 * @module @common-grants/sdk/migrations
 */

import type { CompiledMigrationObject } from "./types.js";

/**
 * Names of the entries in a `schemas` map that have transforms, leaving out
 * the default schema-only entries.
 *
 * @internal
 */
export function declaredNames(schemas: object): string[] {
  return Object.keys(schemas).filter(name => getDeclaredEntry(schemas, name) !== undefined);
}

/**
 * The entry for `name` when it has transforms, or `undefined`.
 *
 * @internal
 */
export function getDeclaredEntry(
  schemas: object,
  name: string
): CompiledMigrationObject<unknown, unknown> | undefined {
  const entry = (schemas as Record<string, { toCommon?: unknown } | undefined>)[name];
  return typeof entry?.toCommon === "function"
    ? (entry as CompiledMigrationObject<unknown, unknown>)
    : undefined;
}
