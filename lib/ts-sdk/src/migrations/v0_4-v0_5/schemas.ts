/**
 * Schemas the `v0.4.0` to `v0.5.0` migration step validates against.
 *
 * Each schema types only the required fields and the fields the step
 * translates, and keeps every other property on the record, so out-of-contract
 * data survives the step. Nested schemas reused from the stable SDK keep the
 * spec's strictness. Private to the migration steps and temporary: replaced by the
 * generated per-version schemas once
 * https://github.com/HHS/simpler-grants-protocol/issues/1499 lands.
 *
 * @packageDocumentation
 */

import { z } from "zod";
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
  aliases: z.array(z.string().min(1)).optional(),
  relationships: z.object({}).loose().optional(),
});
