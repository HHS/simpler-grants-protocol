/**
 * Protocol versions the experimental `VersionedClient` can read, and the
 * opportunity schemas for each.
 */

import type { z } from "zod";
import * as V04 from "../schemas/v0_4/index.js";
import * as V05 from "../schemas/v0_5/index.js";
import * as V06 from "../schemas/v0_6/index.js";

/**
 * Opportunity schemas keyed by `MAJOR.MINOR` protocol version.
 *
 * @experimental May change in any minor release.
 */
export const VERSION_SCHEMAS = {
  "0.4": {
    OpportunityBaseSchema: V04.OpportunityBaseSchema,
    OpportunityDetailsSchema: V04.OpportunityDetailsSchema,
  },
  "0.5": {
    OpportunityBaseSchema: V05.OpportunityBaseSchema,
    OpportunityDetailsSchema: V05.OpportunityDetailsSchema,
  },
  "0.6": {
    OpportunityBaseSchema: V06.OpportunityBaseSchema,
    OpportunityDetailsSchema: V06.OpportunityDetailsSchema,
  },
} as const;

/**
 * A supported `MAJOR.MINOR` protocol version.
 *
 * @experimental May change in any minor release.
 */
export type SupportedVersion = keyof typeof VERSION_SCHEMAS;

/**
 * A supported version as `MAJOR.MINOR` or `MAJOR.MINOR.PATCH`, e.g. `"0.5"` or `"0.5.0"`.
 *
 * @experimental May change in any minor release.
 */
export type ProtocolVersionInput = SupportedVersion | `${SupportedVersion}.${bigint}`;

/**
 * Supported `MAJOR.MINOR` versions, oldest first.
 *
 * @experimental May change in any minor release.
 */
export const SUPPORTED_VERSIONS = Object.keys(VERSION_SCHEMAS) as readonly SupportedVersion[];

/**
 * The newest supported version, used when none is given.
 *
 * @experimental May change in any minor release.
 */
export const LATEST_VERSION = "0.6" satisfies SupportedVersion;

/** The `MAJOR.MINOR` part of a version input, e.g. `"0.5.0"` to `"0.5"`. */
type MajorMinor<V extends string> = V extends `${infer Major}.${infer Minor}.${string}`
  ? `${Major}.${Minor}`
  : V;

type SchemasFor<V extends ProtocolVersionInput> = (typeof VERSION_SCHEMAS)[MajorMinor<V> &
  SupportedVersion];

/**
 * The opportunity type returned by `list()` and `search()` at version `V`.
 *
 * @experimental May change in any minor release.
 */
export type OpportunityBaseFor<V extends ProtocolVersionInput> = z.infer<
  SchemasFor<V>["OpportunityBaseSchema"]
>;

/**
 * The opportunity type returned by `get()` at version `V`.
 *
 * @experimental May change in any minor release.
 */
export type OpportunityDetailsFor<V extends ProtocolVersionInput> = z.infer<
  SchemasFor<V>["OpportunityDetailsSchema"]
>;

const VERSION_PATTERN = /^(\d+)\.(\d+)(?:\.\d+)?$/;

/**
 * Resolves a version input to its supported `MAJOR.MINOR` key, matching on
 * major and minor only.
 *
 * @throws {Error} If the version is malformed or not supported
 */
export function resolveVersion(version: string): SupportedVersion {
  const match = VERSION_PATTERN.exec(version);
  const key = match ? `${Number(match[1])}.${Number(match[2])}` : undefined;
  if (key === undefined || !(SUPPORTED_VERSIONS as readonly string[]).includes(key)) {
    throw new Error(
      `Unsupported protocol version: "${version}". Supported versions: ${SUPPORTED_VERSIONS.join(", ")}.`
    );
  }
  return key as SupportedVersion;
}
