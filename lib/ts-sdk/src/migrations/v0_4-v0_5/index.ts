/**
 * The `v0.4.0` to `v0.5.0` migration step (ADR 0034).
 *
 * Declares `Competition` and `Organization`. `Competition` replaces
 * `opportunityId` with an `opportunity` reference, filled from the
 * `opportunity` resolver, and its nested forms rename `name` to `title`;
 * downgrade keeps only `opportunity.id`.
 * `Organization` is unchanged on upgrade; downgrade reports the `v0.5.0`
 * fields `v0.4.0` can't hold.
 *
 * @module @common-grants/sdk/migrations/v0.4-v0.5
 */

import type { z } from "zod";
import type { TransformError, TransformResult } from "../../extensions/types.js";
import { defineMigration } from "../define-migration.js";
import { loss } from "../loss.js";
import { resolveReference } from "../resolve-reference.js";
import type { MigrationContext } from "../types.js";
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
  const result: Record<string, unknown> = { ...org };
  const errors: TransformError[] = [];
  for (const field of ORGANIZATION_V05_FIELDS) {
    const value = org[field];
    if (value !== undefined) {
      errors.push(loss("migration.dropped", [field], value, `${field} has no v0.4.0 field`));
    }
    delete result[field];
  }
  return { result, errors };
}

/** Reports a value the step overwrites because the record already used the target's name. */
function overwritten(segments: string[], value: unknown): TransformError[] {
  if (value === undefined) return [];
  return [loss("migration.dropped", segments, value, `${segments.at(-1)} was overwritten`)];
}

/** Renames one property on every nested form that has it, keeping the rest. */
function renameFormKey(
  forms: CompetitionV04["forms"] | CompetitionV05["forms"],
  from: string,
  to: string,
  errors: TransformError[]
) {
  // Input that failed to parse still reaches the step, so any level can be missing.
  if (!forms?.forms) return forms;
  const renamed = Object.entries(forms.forms).map(([key, form]) => {
    if (form?.[from] === undefined) return [key, form];
    const { [from]: value, ...rest } = form as Record<string, unknown>;
    errors.push(...overwritten(["forms", "forms", key, to], rest[to]));
    return [key, { ...rest, [to]: value }];
  });
  return { ...forms, forms: Object.fromEntries(renamed) };
}

function upgradeCompetition(
  competition: CompetitionV04,
  context?: MigrationContext
): TransformResult<unknown> {
  const errors: TransformError[] = [];
  const forms = renameFormKey(competition.forms, "name", "title", errors);
  const { opportunityId, ...rest } = competition;
  if (typeof opportunityId !== "string") return { result: { ...competition, forms }, errors };

  const ref = resolveReference(context, "opportunity", opportunityId, "opportunity.title");
  if (ref.error) errors.push(ref.error);
  errors.push(...overwritten(["opportunity"], rest.opportunity));
  // The record's own `opportunityId` stays authoritative; the resolver only previews the opportunity.
  const opportunity = {
    id: opportunityId,
    ...(ref.value && { title: ref.value.title }),
    ...(ref.value?.identifiers && { identifiers: ref.value.identifiers }),
  };
  return { result: { ...rest, opportunity, forms }, errors };
}

function downgradeCompetition(competition: CompetitionV05): TransformResult<unknown> {
  const errors: TransformError[] = [];
  const forms = renameFormKey(competition.forms, "title", "name", errors);
  const { opportunity, ...rest } = competition;
  if (opportunity?.id === undefined) return { result: { ...competition, forms }, errors };

  // The reference's `title` and `identifiers` preview the opportunity, not this
  // competition, so leaving them out isn't a loss.
  const known = new Set(["id", "title", "identifiers"]);
  for (const [key, value] of Object.entries(opportunity)) {
    if (known.has(key) || value === undefined) continue;
    errors.push(
      loss(
        "migration.dropped",
        ["opportunity", key],
        value,
        `opportunity.${key} has no v0.4.0 field`
      )
    );
  }
  errors.push(...overwritten(["opportunityId"], rest.opportunityId));
  return { result: { ...rest, opportunityId: opportunity.id, forms }, errors };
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
