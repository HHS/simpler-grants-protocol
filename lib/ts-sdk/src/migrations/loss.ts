/**
 * Loss errors for first-party migration steps.
 *
 * @module @common-grants/sdk/migrations
 */

import { TransformError } from "../extensions/types.js";
import { formatPath } from "./paths.js";
import type { MigrationCode } from "./types.js";

/**
 * A `TransformError` for a field a step couldn't carry, at an ADR 0034 path.
 *
 * @internal
 */
export function loss(
  code: MigrationCode,
  segments: readonly string[],
  sourceValue: unknown,
  message: string
): TransformError {
  return new TransformError(message, { code, path: formatPath(segments), sourceValue });
}
