/**
 * Tests for the `v0.3.0` to `v0.4.0` migration step (`@/migrations/v0_3-v0_4`).
 *
 * Covers the step's identity and declared objects, the `Organization` upgrade of
 * the legacy `ein`, `uei` and `duns` fields into `identifiers`, pass-through of
 * custom fields and out-of-contract properties, and the errors reported for
 * input that fails the 0.3.0 schema.
 */

import { describe, it, expect } from "vitest";

import { v0_3ToV0_4 } from "@/migrations/v0_3-v0_4/index";

// ############################################################################
// Fixtures
// ############################################################################

const orgId = "3fa85f64-5717-4562-b3fc-2c963f66afa6";

// The 0.4.0 DUNS must be 9 digits, so the fixture uses a 9-digit value.
type OrganizationV03 = Parameters<typeof v0_3ToV0_4.schemas.Organization.toCommon>[0];

const v03Organization: OrganizationV03 = {
  id: orgId,
  name: "Acme Research Institute",
  ein: "12-3456789",
  uei: "AB1234567890",
  duns: "123456789",
};

const upgrade = (record: OrganizationV03) => v0_3ToV0_4.schemas.Organization.toCommon(record);

// ############################################################################
// Step identity
// ############################################################################

describe("v0_3ToV0_4", () => {
  describe("step identity", () => {
    it("binds from 0.3.0 and to 0.4.0", () => {
      expect(v0_3ToV0_4.from).toBe("0.3.0");
      expect(v0_3ToV0_4.to).toBe("0.4.0");
    });

    it("declares transforms for Organization only", () => {
      const declared = Object.entries(v0_3ToV0_4.schemas as Record<string, { toCommon?: unknown }>)
        .filter(([, entry]) => typeof entry?.toCommon === "function")
        .map(([name]) => name);

      expect(declared).toEqual(["Organization"]);
    });
  });

  // ##########################################################################
  // Organization upgrade
  // ##########################################################################

  describe("Organization upgrade", () => {
    it("moves ein, uei and duns into identifiers with the EIN dash stripped", () => {
      const { result, errors } = upgrade(v03Organization);

      expect(result.identifiers).toEqual({
        "org:us:ein": { id: "123456789" },
        "org:us:uei": { id: "AB1234567890" },
        "org:xi:duns": { id: "123456789" },
      });
      expect(result).not.toHaveProperty("ein");
      expect(result).not.toHaveProperty("uei");
      expect(result).not.toHaveProperty("duns");
      expect(errors).toEqual([]);
    });

    it("omits identifiers when the organization has none of the three fields", () => {
      const { result, errors } = upgrade({ id: orgId, name: "Bare Org" });

      expect(result).not.toHaveProperty("identifiers");
      expect(errors).toEqual([]);
    });

    it("sets only the identifiers that were present", () => {
      const { result } = upgrade({ id: orgId, name: "Bare Org", uei: "AB1234567890" });

      expect(result.identifiers).toEqual({ "org:us:uei": { id: "AB1234567890" } });
    });

    it("keeps customFields and out-of-contract properties unchanged", () => {
      const customFields = {
        legacyCode: { name: "legacyCode", fieldType: "string", value: "X" },
      };
      const { result } = upgrade({
        ...v03Organization,
        customFields,
        notInSpec: "kept",
      });

      expect(result.customFields).toEqual(customFields);
      expect(result.notInSpec).toBe("kept");
    });

    it("overwrites an out-of-contract identifiers key with the step's identifiers", () => {
      const { result } = upgrade({
        ...v03Organization,
        identifiers: { "org:us:ein": { id: "999999999" } },
      });

      expect(result.identifiers).toEqual({
        "org:us:ein": { id: "123456789" },
        "org:us:uei": { id: "AB1234567890" },
        "org:xi:duns": { id: "123456789" },
      });
    });
  });

  // ##########################################################################
  // Invalid input
  // ##########################################################################

  describe("invalid 0.3.0 input", () => {
    it("reports errors without a code instead of throwing", () => {
      const { errors } = upgrade({ ...v03Organization, ein: "12-345" });

      expect(errors.length).toBeGreaterThan(0);
      for (const error of errors) {
        expect(error.code).toBeUndefined();
      }
    });
  });
});
