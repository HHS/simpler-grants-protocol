/**
 * Schemas the `v0.3.0` to `v0.4.0` migration step validates against.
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
import { OrgIdsSchema } from "../../schemas/zod/references.js";
import { UuidSchema } from "../../schemas/zod/types.js";

// The `v0.3.x` identifier formats, which `v0.4.0` normalized without versioning
// the scalars, so the current SDK schemas reject these values.
const EmployerTaxIdV03Schema = z.string().regex(/^[0-9]{2}-[0-9]{7}$/);
const SamUeiV03Schema = z.string().regex(/^[A-z0-9]{12}$/);

// ############################################################################
// OrganizationBase
// ############################################################################

/** `OrganizationBase` at `v0.3.0`, with registry identifiers as top-level fields. */
export const OrganizationV03Schema = z
  .object({
    id: UuidSchema,
    name: z.string(),
    ein: EmployerTaxIdV03Schema.optional(),
    uei: SamUeiV03Schema.optional(),
    duns: z.string().optional(),
  })
  .loose();

/** `OrganizationBase` at `v0.4.0`, with registry identifiers under `identifiers`. */
export const OrganizationV04Schema = z
  .object({
    id: UuidSchema,
    name: z.string(),
    identifiers: OrgIdsSchema.loose().optional(),
  })
  .loose();
