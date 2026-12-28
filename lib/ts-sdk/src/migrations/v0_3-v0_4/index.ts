/**
 * The `v0.3.0` to `v0.4.0` migration step (ADR 0034).
 *
 * Declares `Organization`: `ein`, `uei`, and `duns` move into `identifiers`
 * keyed `org:us:ein`, `org:us:uei`, and `org:xi:duns` on upgrade, and back on
 * downgrade, which reports the identifier data `v0.3.0` can't hold.
 *
 * @module @common-grants/sdk/migrations/v0.3-v0.4
 */

import type { z } from "zod";
import { TransformError, type TransformResult } from "../../extensions/types.js";
import { defineMigration } from "../define-migration.js";
import { formatPath } from "../paths.js";
import type { MigrationCode } from "../types.js";
import { OrganizationV03Schema, OrganizationV04Schema } from "./schemas.js";

type OrganizationV03 = z.infer<typeof OrganizationV03Schema>;
type OrganizationV04 = z.infer<typeof OrganizationV04Schema>;

/** Each `v0.3.0` field and the `v0.4.0` registry code that replaces it, in reporting order. */
const LEGACY_FIELDS = [
  ["ein", "org:us:ein"],
  ["uei", "org:us:uei"],
  ["duns", "org:xi:duns"],
] as const;

type RegistryCode = (typeof LEGACY_FIELDS)[number][1];
type IdentifierV04 = NonNullable<NonNullable<OrganizationV04["identifiers"]>[RegistryCode]>;

// `v0.4.0` dropped the EIN and DUNS dashes and requires an uppercase UEI. A DUNS
// with no safe conversion stays as is, so output validation reports it.
const toV04Ein = (ein: string) => ein.replace("-", "");
const toV04Uei = (uei: string) => uei.toUpperCase();
const toV04Duns = (duns: string) => duns.replace(/^(\d{2})-(\d{3})-(\d{4})$/, "$1$2$3");
const toV03Ein = (ein: string) => `${ein.slice(0, 2)}-${ein.slice(2)}`;

/** Converts a string. Input that failed to parse still gets here: `null` is unset, the rest is kept. */
function convert(value: unknown, toV04: (value: string) => string): unknown {
  return typeof value === "string" ? toV04(value) : (value ?? undefined);
}

function upgradeOrganization(org: OrganizationV03): TransformResult<unknown> {
  const { ein, uei, duns, ...rest } = org;
  const values = {
    ein: convert(ein, toV04Ein),
    uei: convert(uei, toV04Uei),
    duns: convert(duns, toV04Duns),
  };

  const identifiers: Partial<Record<RegistryCode, { id: unknown }>> = {};
  for (const [field, code] of LEGACY_FIELDS) {
    const value = values[field];
    if (value !== undefined) identifiers[code] = { id: value };
  }

  if (Object.keys(identifiers).length === 0) return { result: rest, errors: [] };

  const errors: TransformError[] = [];
  if (rest.identifiers !== undefined) {
    errors.push(
      loss(
        "migration.dropped",
        ["identifiers"],
        rest.identifiers,
        "identifiers is not a v0.3.0 field and was overwritten"
      )
    );
  }
  return { result: { ...rest, identifiers }, errors };
}

function loss(
  code: MigrationCode,
  segments: readonly string[],
  sourceValue: unknown,
  message: string
): TransformError {
  return new TransformError(message, { code, path: formatPath(segments), sourceValue });
}

/**
 * Picks the single `v0.3.0` value for one identifier: `id` if set, else the
 * first active `allIds` entry, reported once as narrowed. With `id` set,
 * `allIds` entries other than `id` are reported as dropped, as is `registry`.
 */
function downgradeIdentifier(
  code: RegistryCode,
  identifier: IdentifierV04
): { value?: string; errors: TransformError[] } {
  const errors: TransformError[] = [];
  const { registry, id, allIds = [] } = identifier;
  const path = ["identifiers", code];

  if (registry !== undefined) {
    errors.push(
      loss(
        "migration.dropped",
        [...path, "registry"],
        registry,
        `${code} registry has no v0.3.0 field`
      )
    );
  }

  if (id !== undefined) {
    if (allIds.some(entry => entry.id !== id)) {
      errors.push(
        loss("migration.dropped", [...path, "allIds"], allIds, `${code} allIds has no v0.3.0 field`)
      );
    }
    return { value: id, errors };
  }

  const active = allIds.find(entry => entry.status === "active");
  if (active !== undefined) {
    errors.push(
      loss(
        "migration.narrowed",
        [...path, "allIds"],
        allIds,
        `${code} reduced to its first active allIds value`
      )
    );
    return { value: active.id, errors };
  }

  if (allIds.length > 0) {
    errors.push(
      loss("migration.dropped", [...path, "allIds"], allIds, `${code} has no active identifier`)
    );
  }
  return { errors };
}

function downgradeOrganization(org: OrganizationV04): TransformResult<unknown> {
  const { identifiers, ...rest } = org;
  const result: Record<string, unknown> = { ...rest };
  const errors: TransformError[] = [];

  for (const [field, code] of LEGACY_FIELDS) {
    const identifier = identifiers?.[code];
    if (identifier == null) continue;
    const { value, errors: lost } = downgradeIdentifier(code, identifier);
    errors.push(...lost);
    if (value !== undefined) result[field] = field === "ein" ? toV03Ein(value) : value;
  }

  const mapped = new Set<string>(LEGACY_FIELDS.map(([, code]) => code));
  for (const [key, value] of Object.entries(identifiers ?? {})) {
    if (!mapped.has(key) && value !== undefined) {
      errors.push(
        loss(
          "migration.dropped",
          ["identifiers", key],
          value,
          `identifiers.${key} has no v0.3.0 field`
        )
      );
    }
  }

  return { result, errors };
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
