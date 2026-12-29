/**
 * Protocol versions the experimental `VersionedClient` can read, and the
 * opportunity schemas for each.
 */

import type { z } from "zod";
import * as V04 from "../schemas/v0_4/index.js";
import * as V05 from "../schemas/v0_5/index.js";
import * as V06 from "../schemas/v0_6/index.js";

/**
 * Opportunity schemas keyed by protocol version.
 *
 * @experimental May change in any minor release.
 */
export const VERSION_SCHEMAS = {
  "0.4.0": {
    OpportunityBaseSchema: V04.OpportunityBaseSchema,
    OpportunityDetailsSchema: V04.OpportunityDetailsSchema,
  },
  "0.5.0": {
    OpportunityBaseSchema: V05.OpportunityBaseSchema,
    OpportunityDetailsSchema: V05.OpportunityDetailsSchema,
  },
  "0.6.0": {
    OpportunityBaseSchema: V06.OpportunityBaseSchema,
    OpportunityDetailsSchema: V06.OpportunityDetailsSchema,
  },
} as const;

/**
 * A supported protocol version, e.g. `"0.5.0"`.
 *
 * @experimental May change in any minor release.
 */
export type SupportedVersion = keyof typeof VERSION_SCHEMAS;

/**
 * A supported version as `MAJOR.MINOR` or `MAJOR.MINOR.PATCH`, e.g. `"0.5"` or `"0.5.0"`.
 *
 * @experimental May change in any minor release.
 */
export type ProtocolVersionInput = ShortVersion | `${ShortVersion}.${bigint}`;

type ShortVersion = SupportedVersion extends `${infer Short}.0` ? Short : never;

/**
 * Supported versions, oldest first.
 *
 * @experimental May change in any minor release.
 */
export const SUPPORTED_VERSIONS = Object.keys(VERSION_SCHEMAS) as readonly SupportedVersion[];

/**
 * The newest supported version, whose schemas an unpinned client reads responses with.
 *
 * @experimental May change in any minor release.
 */
export const LATEST_VERSION = "0.6.0" satisfies SupportedVersion;

/**
 * The supported version an input resolves to, e.g. `"0.5"` or `"0.5.3"` to `"0.5.0"`.
 * `null`, for an unpinned client, stays `null`.
 *
 * @experimental May change in any minor release.
 */
export type ResolvedVersion<V extends ProtocolVersionInput | null> = V extends string
  ? V extends `${infer Major}.${infer Minor}.${string}`
    ? `${Major}.${Minor}.0`
    : `${V}.0`
  : null;

/** The schemas for version `V`; an unpinned client (`null`) reads with the latest. */
type SchemasFor<V extends ProtocolVersionInput | null> = (typeof VERSION_SCHEMAS)[(V extends null
  ? typeof LATEST_VERSION
  : ResolvedVersion<V>) &
  SupportedVersion];

/**
 * The opportunity type returned by `list()` and `search()` at version `V`, or at
 * the latest version when `V` is `null`.
 *
 * @experimental May change in any minor release.
 */
export type OpportunityBaseFor<V extends ProtocolVersionInput | null> = z.infer<
  SchemasFor<V>["OpportunityBaseSchema"]
>;

/**
 * The opportunity type returned by `get()` at version `V`, or at the latest
 * version when `V` is `null`.
 *
 * @experimental May change in any minor release.
 */
export type OpportunityDetailsFor<V extends ProtocolVersionInput | null> = z.infer<
  SchemasFor<V>["OpportunityDetailsSchema"]
>;

const VERSION_PATTERN = /^(\d+)\.(\d+)(?:\.\d+)?$/;

/**
 * Resolves a version input to the supported version, matching on major and
 * minor only.
 *
 * @throws {Error} If the version is malformed or not supported
 */
export function resolveVersion(version: string): SupportedVersion {
  const match = VERSION_PATTERN.exec(version);
  const resolved = match ? `${Number(match[1])}.${Number(match[2])}.0` : undefined;
  if (resolved === undefined || !(SUPPORTED_VERSIONS as readonly string[]).includes(resolved)) {
    throw new Error(
      `Unsupported protocol version: "${version}". Supported versions: ${SUPPORTED_VERSIONS.join(", ")}.`
    );
  }
  return resolved as SupportedVersion;
}
