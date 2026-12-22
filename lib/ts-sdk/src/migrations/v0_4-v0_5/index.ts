/**
 * The `v0.4.0` to `v0.5.0` migration step (ADR 0034).
 *
 * Declares `Competition` and `Organization`. `Organization` is unchanged on
 * upgrade; downgrade reports the `v0.5.0` fields `v0.4.0` can't hold.
 *
 * @module @common-grants/sdk/migrations/v0.4-v0.5
 */

import type { z } from "zod";
import type { TransformError, TransformResult } from "../../extensions/types.js";
import { defineMigration } from "../define-migration.js";
import { loss } from "../loss.js";
import { OrganizationV04Schema } from "../v0_3-v0_4/schemas.js";
import { CompetitionV04Schema, CompetitionV05Schema, OrganizationV05Schema } from "./schemas.js";

type CompetitionV04 = z.infer<typeof CompetitionV04Schema>;
type CompetitionV05 = z.infer<typeof CompetitionV05Schema>;
type OrganizationV04 = z.infer<typeof OrganizationV04Schema>;
type OrganizationV05 = z.infer<typeof OrganizationV05Schema>;

/** `v0.5.0` organization fields with no `v0.4.0` equivalent, in reporting order. */
const ORGANIZATION_V05_FIELDS = ["status", "aliases", "relationships"] as const;

function upgradeOrganization(org: OrganizationV04): TransformResult<unknown> {
  return { result: org, errors: [] };
}

function downgradeOrganization(org: OrganizationV05): TransformResult<unknown> {
  const { status, aliases, relationships, ...rest } = org;
  const added = { status, aliases, relationships };
  const errors: TransformError[] = [];
  for (const field of ORGANIZATION_V05_FIELDS) {
    const value = added[field];
    if (value !== undefined) {
      errors.push(loss("migration.dropped", [field], value, `${field} has no v0.4.0 field`));
    }
  }
  return { result: rest, errors };
}

function upgradeCompetition(competition: CompetitionV04): TransformResult<unknown> {
  const { opportunityId, ...rest } = competition;
  return { result: { ...rest, opportunity: { id: opportunityId } }, errors: [] };
}

function downgradeCompetition(competition: CompetitionV05): TransformResult<unknown> {
  const { opportunity, ...rest } = competition;
  return { result: { ...rest, opportunityId: opportunity.id }, errors: [] };
}

/** Migrates `Competition` and `Organization` records between `v0.4.0` and `v0.5.0`. */
export const v0_4ToV0_5 = defineMigration({
  from: "0.4.0",
  to: "0.5.0",
  schemas: {
    Competition: {
      fromSchema: CompetitionV04Schema,
      toSchema: CompetitionV05Schema,
      upgrade: upgradeCompetition,
      downgrade: downgradeCompetition,
    },
    Organization: {
      fromSchema: OrganizationV04Schema,
      toSchema: OrganizationV05Schema,
      upgrade: upgradeOrganization,
      downgrade: downgradeOrganization,
    },
  },
});
