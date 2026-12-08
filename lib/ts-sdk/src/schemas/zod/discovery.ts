/**
 * Zod schemas for the CommonGrants version discovery models in the
 * @common-grants/core library, returned by `GET /common-grants/versions`.
 *
 * Unlike other core models, these accept fields they don't declare, so new
 * discovery fields don't break older clients. Undeclared fields are kept on the
 * parsed output.
 *
 * @packageDocumentation
 */

import { z } from "zod";
import { OffsetDateTimeSchema, ProtocolVersionSchema } from "./types.js";

/**
 * A discovery datetime (accepts an RFC 3339 string or a `Date`; outputs a `Date`).
 *
 * Discovery is the first call a client makes, so it accepts every form the
 * protocol's `format: date-time` does: any offset, lowercase `t`/`z`, and a
 * space separator. Zod's ISO validator only takes the uppercase `T` form.
 */
const DiscoveryDateTimeSchema = z.preprocess(
  val => (typeof val === "string" ? val.toUpperCase().replace(" ", "T") : val),
  OffsetDateTimeSchema
);

// ############################################################################
// UpcomingDefault schema
// ############################################################################

/** A scheduled change to the version a server serves by default. */
export const UpcomingDefaultSchema = z
  .object({
    /** The version that will become the default */
    version: ProtocolVersionSchema,

    /** When the new default takes effect */
    date: DiscoveryDateTimeSchema,
  })
  .loose();

// ############################################################################
// VersionRetirement schema
// ############################################################################

/** The retirement schedule for a deprecated version. */
export const VersionRetirementSchema = z
  .object({
    /** When the version was or will be deprecated */
    deprecation: DiscoveryDateTimeSchema,

    /** When the server will stop serving the version, if scheduled */
    sunset: DiscoveryDateTimeSchema.optional(),
  })
  .loose();

/**
 * Deprecated versions keyed by version, each written exactly as it appears in
 * `versions`. To check whether a requested version is deprecated, compare only
 * the major and minor: a client requesting `0.3.0` is served `0.3.1`, so its
 * entry is under `0.3.1`.
 */
const DeprecatedVersionsSchema = z.record(ProtocolVersionSchema, VersionRetirementSchema);

// ############################################################################
// OperationVersions schema
// ############################################################################

/** The versions a single route serves, when they differ from the API-wide values. */
export const OperationVersionsSchema = z
  .object({
    /** The versions this route serves */
    versions: z.array(ProtocolVersionSchema).min(1),

    /** The version this route serves when a request doesn't name one, one of `versions` */
    defaultVersion: ProtocolVersionSchema,

    /** A scheduled change to this route's default version, if any. Its `version` is one of `versions` */
    upcomingDefault: UpcomingDefaultSchema.optional(),

    /** Deprecated versions of this route, keyed by version, with their retirement schedule */
    deprecated: DeprecatedVersionsSchema.optional(),
  })
  .loose();

// ############################################################################
// VersionDiscovery schema
// ############################################################################

/**
 * The protocol versions an API serves. The top-level fields describe every
 * route that has no entry in `operations`.
 */
export const VersionDiscoverySchema = z
  .object({
    /** The versions every route without an `operations` entry serves */
    versions: z.array(ProtocolVersionSchema).min(1),

    /** The version every route without an `operations` entry serves when a request doesn't name one, one of `versions` */
    defaultVersion: ProtocolVersionSchema,

    /** A scheduled change to the API-wide default version, if any. Its `version` is one of `versions` */
    upcomingDefault: UpcomingDefaultSchema.optional(),

    /** Deprecated versions, keyed by version, with their retirement schedule */
    deprecated: DeprecatedVersionsSchema.optional(),

    /** Routes whose versions differ from the API-wide values, keyed by method and path, such as `GET /common-grants/forms/{formId}` */
    operations: z.record(z.string(), OperationVersionsSchema).optional(),
  })
  .loose();
