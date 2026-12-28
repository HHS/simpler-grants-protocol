/**
 * Safe resolver lookup for migration steps.
 *
 * @module @common-grants/sdk/migrations
 */

import { TransformError } from "../extensions/types.js";
import type { MigrationContext } from "./types.js";

type Resolvers = NonNullable<MigrationContext["resolvers"]>;

/** The non-`undefined` value a named resolver returns. */
type ResolvedValue<K extends keyof Resolvers> = NonNullable<ReturnType<NonNullable<Resolvers[K]>>>;

/** Result of {@link resolveReference}: the resolved value, or a `migration.unresolved` error. */
export type ResolvedReference<T> =
  { value: T; error?: undefined } | { value: undefined; error: TransformError };

/**
 * Looks up `id` with the named resolver from `context`. A missing resolver, an
 * `undefined` result, or a resolver that throws becomes a `TransformError` with
 * `code: "migration.unresolved"` at `path` (the thrown error as `cause`), so a
 * step never throws and never invents a value.
 *
 * @example
 * ```typescript
 * const ref = resolveReference(context, "opportunity", record.opportunityId, "opportunity.title");
 * if (ref.error) errors.push(ref.error);
 * ```
 */
export function resolveReference<K extends keyof Resolvers>(
  context: MigrationContext | undefined,
  resolver: K,
  id: string,
  path: string
): ResolvedReference<ResolvedValue<K>> {
  // Generic K defers the lookup type, so narrow it to the shared resolver shape.
  const fn = context?.resolvers?.[resolver] as
    ((id: string) => ResolvedValue<K> | undefined) | undefined;
  const unresolved = (cause?: unknown) => ({
    value: undefined,
    error: new TransformError(`No ${String(resolver)} resolved for this record`, {
      code: "migration.unresolved",
      path,
      cause,
    }),
  });
  if (fn === undefined) return unresolved();
  try {
    const value = fn(id);
    return value === undefined ? unresolved() : { value };
  } catch (cause) {
    return unresolved(cause);
  }
}
