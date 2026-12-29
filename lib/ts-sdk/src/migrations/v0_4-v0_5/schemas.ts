/**
 * Schemas the `v0.4.0` to `v0.5.0` migration step validates against.
 *
 * Each schema types only the required fields and the fields the step
 * translates, and keeps every other property on the record, so out-of-contract
 * data survives the step. Reused SDK schemas that are strict are loosened for the
 * same reason. Private to the migration steps and temporary: replaced by the
 * generated per-version schemas once
 * https://github.com/HHS/simpler-grants-protocol/issues/1499 lands.
 *
 * @packageDocumentation
 */

import { z } from "zod";
import { OppIdsSchema, OppRefSchema } from "../../schemas/zod/references.js";
import { UuidSchema } from "../../schemas/zod/types.js";
import { OrganizationV04Schema } from "../v0_3-v0_4/schemas.js";

// ############################################################################
// OrganizationBase
// ############################################################################

/** `OrganizationBase` at `v0.5.0`, which adds `status`, `aliases` and `relationships`. */
export const OrganizationV05Schema = OrganizationV04Schema.extend({
  status: z
    .object({
      value: z.enum(["active", "inactive", "custom"]),
      customValue: z.string().optional(),
      description: z.string().optional(),
    })
    .loose()
    .optional(),
  aliases: z
    .array(z.string().min(1))
    .refine(aliases => new Set(aliases).size === aliases.length, "aliases must be unique")
    .optional(),
  relationships: z.object({}).loose().optional(),
});

// ############################################################################
// FormBase
// ############################################################################

// Keeps ISO strings, unlike the stable `SystemMetadataSchema`, which parses to `Date`.
const TimestampsSchema = z.object({
  createdAt: z.iso.datetime({ offset: true }),
  lastModifiedAt: z.iso.datetime({ offset: true }),
});

/** `FormBase` at `v0.4.0`, identified by `name`. */
export const FormV04Schema = TimestampsSchema.extend({
  id: UuidSchema,
  name: z.string(),
}).loose();

/** `FormBase` at `v0.5.0`, which renames `name` to `title`. */
export const FormV05Schema = TimestampsSchema.extend({
  id: UuidSchema,
  title: z.string(),
}).loose();

// ############################################################################
// CompetitionBase
// ############################################################################

const CompetitionStatusSchema = z
  .object({
    value: z.enum(["open", "closed", "custom"]),
    customValue: z.string().optional(),
    description: z.string().optional(),
  })
  .loose();

/** The fields `CompetitionBase` shares across `v0.4.0` and `v0.5.0`. */
const CompetitionCommonSchema = TimestampsSchema.extend({
  id: UuidSchema,
  title: z.string(),
  status: CompetitionStatusSchema,
});

/** `CompetitionBase` at `v0.4.0`, which points to its opportunity by `opportunityId`. */
export const CompetitionV04Schema = CompetitionCommonSchema.extend({
  opportunityId: UuidSchema,
  forms: z.object({ forms: z.record(z.string(), FormV04Schema) }).loose(),
}).loose();

/** `CompetitionBase` at `v0.5.0`, which replaces `opportunityId` with an `opportunity` reference. */
export const CompetitionV05Schema = CompetitionCommonSchema.extend({
  opportunity: OppRefSchema.extend({ identifiers: OppIdsSchema.loose().optional() }).loose(),
  forms: z.object({ forms: z.record(z.string(), FormV05Schema) }).loose(),
}).loose();
