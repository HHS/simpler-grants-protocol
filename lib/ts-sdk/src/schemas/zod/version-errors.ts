/**
 * Zod schemas for the CommonGrants version error details in the
 * @common-grants/core library (ADR 0032). Each is one entry in the `errors`
 * array of a 400 or 406 error response.
 *
 * Like the discovery models, these accept fields they don't declare.
 *
 * @packageDocumentation
 */

import { z } from "zod";
import { ProtocolVersionSchema } from "./types.js";
import { ErrorSchema } from "./responses.js";

// ############################################################################
// Shared fields
// ############################################################################

/** Where a requested version isn't served: the whole API, or only the route called. */
export const VersionErrorScopeEnum = z.enum(["deployment", "operation"]);

const VersionErrorDetailBase = z.object({
  /** Always `CG-Version` */
  field: z.literal("CG-Version"),

  /** Human-readable description of the problem */
  message: z.string(),

  /** The versions the route you called serves */
  supported: z.array(ProtocolVersionSchema).min(1),

  /** The version the route you called serves when a request doesn't name one */
  defaultVersion: ProtocolVersionSchema,

  /** URL of the API's version discovery route, if it publishes one; `null` reads as omitted */
  discovery: z
    .string()
    .nullish()
    .transform(url => url ?? undefined)
    .optional(),
});

// ############################################################################
// Version error details
// ############################################################################

/** `CG-Version` wasn't a `MAJOR.MINOR.PATCH` version. Sent with status 400. */
export const VersionMalformedDetailSchema = VersionErrorDetailBase.extend({
  code: z.literal("version.malformed"),

  /** The raw header value received */
  requested: z.string(),
}).loose();

/** The request carried more than one `CG-Version` value. Sent with status 400. */
export const VersionConflictDetailSchema = VersionErrorDetailBase.extend({
  code: z.literal("version.conflict"),
}).loose();

/** The requested version isn't served. Sent with status 406. */
export const VersionUnsupportedDetailSchema = VersionErrorDetailBase.extend({
  code: z.literal("version.unsupported"),

  /** The version requested */
  requested: ProtocolVersionSchema,

  /** Whether the API or only this route doesn't serve it */
  scope: VersionErrorScopeEnum,
}).loose();

/** The requested version has been retired. Sent with status 406. */
export const VersionRetiredDetailSchema = VersionErrorDetailBase.extend({
  code: z.literal("version.retired"),

  /** The version requested */
  requested: ProtocolVersionSchema,

  /** Whether the API or only this route retired it */
  scope: VersionErrorScopeEnum,

  /** When the version was retired, as the RFC 3339 string the server sent */
  sunset: z.string(),
}).loose();

/** Any one of the four version error details, discriminated on `code`. */
export const VersionErrorDetailSchema = z.discriminatedUnion("code", [
  VersionMalformedDetailSchema,
  VersionConflictDetailSchema,
  VersionUnsupportedDetailSchema,
  VersionRetiredDetailSchema,
]);

/** An error response whose first entry in `errors` is a version error detail. */
export const VersionErrorResponseSchema = ErrorSchema.extend({
  errors: z.tuple([VersionErrorDetailSchema], z.unknown()),
});
