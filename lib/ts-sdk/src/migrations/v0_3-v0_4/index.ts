/**
 * The `v0.3.0` to `v0.4.0` migration step (ADR 0034).
 *
 * Declares `Organization`: `ein`, `uei`, and `duns` move into `identifiers`
 * keyed `org:us:ein`, `org:us:uei`, and `org:xi:duns` on upgrade, and back on
 * downgrade.
 *
 * @module @common-grants/sdk/migrations/v0.3-v0.4
 */

import type { z } from "zod";
import type { TransformResult } from "../../extensions/types.js";
import { defineMigration } from "../define-migration.js";
import { OrganizationV03Schema, OrganizationV04Schema } from "./schemas.js";

type OrganizationV03 = z.infer<typeof OrganizationV03Schema>;
type OrganizationV04 = z.infer<typeof OrganizationV04Schema>;

/** The `v0.3.0` field each `v0.4.0` registry code replaces. */
const LEGACY_FIELDS = {
  ein: "org:us:ein",
  uei: "org:us:uei",
  duns: "org:xi:duns",
} as const;

type LegacyField = keyof typeof LEGACY_FIELDS;

// `v0.3.0` formats an EIN as `12-3456789` and `v0.4.0` as `123456789`.
const toV04Ein = (ein: string) => ein.replace("-", "");
const toV03Ein = (ein: string) => `${ein.slice(0, 2)}-${ein.slice(2)}`;

function upgradeOrganization(org: OrganizationV03): TransformResult<unknown> {
  const { ein, uei, duns, ...rest } = org;
  const values: Record<LegacyField, string | undefined> = {
    ein: ein === undefined ? undefined : toV04Ein(ein),
    uei,
    duns,
  };

  const identifiers: Record<string, { id: string }> = {};
  for (const [field, code] of Object.entries(LEGACY_FIELDS)) {
    const value = values[field as LegacyField];
    if (value !== undefined) identifiers[code] = { id: value };
  }

  return {
    result: Object.keys(identifiers).length > 0 ? { ...rest, identifiers } : rest,
    errors: [],
  };
}

function downgradeOrganization(org: OrganizationV04): TransformResult<unknown> {
  const { identifiers, ...rest } = org;
  const result: Record<string, unknown> = { ...rest };
  for (const [field, code] of Object.entries(LEGACY_FIELDS)) {
    const id = identifiers?.[code]?.id;
    if (id !== undefined) result[field] = field === "ein" ? toV03Ein(id) : id;
  }
  return { result, errors: [] };
}

/** Migrates `Organization` records between `v0.3.0` and `v0.4.0`. */
export const v0_3ToV0_4 = defineMigration({
  from: "0.3.0",
  to: "0.4.0",
  schemas: {
    Organization: {
      fromSchema: OrganizationV03Schema,
      toSchema: OrganizationV04Schema,
      upgrade: upgradeOrganization,
      downgrade: downgradeOrganization,
    },
  },
});
