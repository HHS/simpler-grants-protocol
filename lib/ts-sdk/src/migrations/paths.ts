/**
 * ADR 0034 error path formatting for migration steps.
 *
 * @module @common-grants/sdk/migrations
 */

const IDENTIFIER = /^[A-Za-z_$][A-Za-z0-9_$]*$/;

/**
 * Formats a field path in the ADR 0034 format: dot notation, numeric indexes
 * as `[0]`, and keys that aren't plain identifiers (such as `org:us:ein`) as
 * JSON-quoted brackets, e.g. `identifiers["org:us:ein"].id`.
 *
 * ADR 0022 transforms keep their `.join(".")` formatting; only migration
 * steps use this. Step authors use it for the paths of the losses they report,
 * so a `migration.unresolved` one suppresses the matching validation failure.
 *
 * @returns The formatted path, or `undefined` for an empty path
 *
 * @example
 * ```typescript
 * formatPath(["identifiers", "org:us:ein", "allIds"]); // 'identifiers["org:us:ein"].allIds'
 * ```
 */
export function formatPath(segments: readonly PropertyKey[]): string | undefined {
  if (segments.length === 0) return undefined;
  let path = "";
  for (const segment of segments) {
    if (typeof segment === "number") {
      path += `[${segment}]`;
    } else {
      const key = String(segment);
      if (IDENTIFIER.test(key)) path += path === "" ? key : `.${key}`;
      else path += `[${JSON.stringify(key)}]`;
    }
  }
  return path;
}
