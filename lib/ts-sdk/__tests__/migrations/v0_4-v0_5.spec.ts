/**
 * Tests for the `v0.4.0` to `v0.5.0` migration step (`@/migrations/v0_4-v0_5`).
 *
 * Covers the step's identity and declared objects, the `Organization` upgrade,
 * pass-through of custom fields and out-of-contract properties, and the
 * `Organization` downgrade, which drops `status`, `aliases` and `relationships`
 * and reports each as a `TransformError`.
 */

import { describe, it, expect } from "vitest";

import { v0_4ToV0_5 } from "@/migrations/v0_4-v0_5/index";

// ############################################################################
// Fixtures
// ############################################################################

const orgId = "3fa85f64-5717-4562-b3fc-2c963f66afa6";

type OrganizationV04 = Parameters<typeof v0_4ToV0_5.schemas.Organization.toCommon>[0];

const v04Organization: OrganizationV04 = {
  id: orgId,
  name: "Acme Research Institute",
  identifiers: { "org:us:ein": { id: "123456789" } },
};

type OrganizationV05 = Parameters<typeof v0_4ToV0_5.schemas.Organization.fromCommon>[0];

const v05Organization: OrganizationV05 = {
  id: orgId,
  name: "Acme Research Institute",
  identifiers: { "org:us:ein": { id: "123456789" } },
};

const upgrade = (record: OrganizationV04) => v0_4ToV0_5.schemas.Organization.toCommon(record);
const downgrade = (record: OrganizationV05) => v0_4ToV0_5.schemas.Organization.fromCommon(record);

const customFields = {
  legacyCode: { name: "legacyCode", fieldType: "string", value: "X" },
};

// ############################################################################
// Step identity
// ############################################################################

describe("v0_4ToV0_5", () => {
  describe("step identity", () => {
    it("binds from 0.4.0 and to 0.5.0", () => {
      expect(v0_4ToV0_5.from).toBe("0.4.0");
      expect(v0_4ToV0_5.to).toBe("0.5.0");
    });

    it("declares transforms for Competition and Organization", () => {
      const declared = Object.entries(v0_4ToV0_5.schemas as Record<string, { toCommon?: unknown }>)
        .filter(([, entry]) => typeof entry?.toCommon === "function")
        .map(([name]) => name)
        .sort();

      expect(declared).toEqual(["Competition", "Organization"]);
    });
  });

  // ##########################################################################
  // Organization upgrade
  // ##########################################################################

  describe("Organization upgrade", () => {
    it("returns the 0.4.0 organization unchanged", () => {
      const { result, errors } = upgrade(v04Organization);

      expect(result).toEqual(v04Organization);
      expect(errors).toEqual([]);
    });

    it("keeps customFields and out-of-contract properties unchanged", () => {
      const { result } = upgrade({ ...v04Organization, customFields, notInSpec: "kept" });

      expect(result.customFields).toEqual(customFields);
      expect(result.notInSpec).toBe("kept");
    });
  });

  // ##########################################################################
  // Organization downgrade
  // ##########################################################################

  describe("Organization downgrade", () => {
    it("drops status, aliases and relationships and reports each", () => {
      const status = { value: "active" as const };
      const aliases = ["Acme"];
      const relationships = { parent: "x" };
      const { result, errors } = downgrade({ ...v05Organization, status, aliases, relationships });

      expect(result).not.toHaveProperty("status");
      expect(result).not.toHaveProperty("aliases");
      expect(result).not.toHaveProperty("relationships");
      expect(errors).toHaveLength(3);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: "status",
        sourceValue: status,
      });
      expect(errors[1]).toMatchObject({
        code: "migration.dropped",
        path: "aliases",
        sourceValue: aliases,
      });
      expect(errors[2]).toMatchObject({
        code: "migration.dropped",
        path: "relationships",
        sourceValue: relationships,
      });
    });

    it("reports no errors when none of the new fields are set", () => {
      const { result, errors } = downgrade(v05Organization);

      expect(result).toEqual(v05Organization);
      expect(errors).toEqual([]);
    });

    it("counts an empty aliases array and relationships object as set", () => {
      const { result, errors } = downgrade({ ...v05Organization, aliases: [], relationships: {} });

      expect(result).not.toHaveProperty("aliases");
      expect(result).not.toHaveProperty("relationships");
      expect(errors.map(error => error.path)).toEqual(["aliases", "relationships"]);
      expect(errors.map(error => error.code)).toEqual(["migration.dropped", "migration.dropped"]);
    });

    it("passes identifiers through untouched", () => {
      const { result } = downgrade(v05Organization);

      expect(result.identifiers).toEqual(v05Organization.identifiers);
    });

    it("keeps customFields and out-of-contract properties unchanged", () => {
      const { result } = downgrade({ ...v05Organization, customFields, notInSpec: "kept" });

      expect(result.customFields).toEqual(customFields);
      expect(result.notInSpec).toBe("kept");
    });
  });
});
