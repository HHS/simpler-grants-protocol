/**
 * Tests for the `v0.3.0` to `v0.4.0` migration step (`@/migrations/v0_3-v0_4`).
 *
 * Covers the step's identity and declared objects, the `Organization` upgrade of
 * the legacy `ein`, `uei` and `duns` fields into `identifiers`, pass-through of
 * custom fields and out-of-contract properties, and the errors reported for
 * input that fails the 0.3.0 schema. Also covers the `Organization` downgrade,
 * its round trips, and the losses it reports as `TransformError`s.
 */

import { describe, it, expect } from "vitest";

import { formatPath } from "@/migrations";
import { v0_3ToV0_4 } from "@/migrations/v0_3-v0_4/index";

// ############################################################################
// Fixtures
// ############################################################################

const orgId = "3fa85f64-5717-4562-b3fc-2c963f66afa6";

type OrganizationV03 = Parameters<typeof v0_3ToV0_4.schemas.Organization.toCommon>[0];

const v03Organization: OrganizationV03 = {
  id: orgId,
  name: "Acme Research Institute",
  ein: "12-3456789",
  uei: "AB1234567890",
  // 9 digits, so the DUNS also passes the stricter 0.4.0 schema after upgrade.
  duns: "123456789",
};

type OrganizationV04 = Parameters<typeof v0_3ToV0_4.schemas.Organization.fromCommon>[0];

const v04Organization: OrganizationV04 = {
  id: orgId,
  name: "Acme Research Institute",
  identifiers: {
    "org:us:ein": { id: "123456789" },
    "org:us:uei": { id: "AB1234567890" },
    "org:xi:duns": { id: "123456789" },
  },
};

const upgrade = (record: OrganizationV03) => v0_3ToV0_4.schemas.Organization.toCommon(record);
const downgrade = (record: OrganizationV04) => v0_3ToV0_4.schemas.Organization.fromCommon(record);

const withIdentifiers = (identifiers: NonNullable<OrganizationV04["identifiers"]>) => ({
  id: orgId,
  name: "Acme Research Institute",
  identifiers,
});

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

    it("converts a dashed DUNS and a lowercase UEI to the 0.4.0 formats", () => {
      const { result, errors } = upgrade({
        ...v03Organization,
        uei: "ab1234567890",
        duns: "12-345-6789",
      });

      expect(result.identifiers).toEqual({
        "org:us:ein": { id: "123456789" },
        "org:us:uei": { id: "AB1234567890" },
        "org:xi:duns": { id: "123456789" },
      });
      expect(errors).toEqual([]);
    });

    it("keeps and reports a DUNS with no safe conversion", () => {
      const { result, errors } = upgrade({ ...v03Organization, duns: "123456789-1234" });

      expect(result.identifiers?.["org:xi:duns"]).toEqual({ id: "123456789-1234" });
      expect(errors.map(error => error.path)).toEqual(['identifiers["org:xi:duns"].id']);
    });

    it.each([
      ["ein", "org:us:ein"],
      ["uei", "org:us:uei"],
      ["duns", "org:xi:duns"],
    ] as const)("treats a null %s as unset and still moves the others", (field, code) => {
      const { result, errors } = upgrade({ ...v03Organization, [field]: null });

      expect(result.identifiers).not.toHaveProperty([code]);
      expect({ ...result.identifiers, [code]: v04Organization.identifiers![code] }).toEqual(
        v04Organization.identifiers
      );
      expect(result).not.toHaveProperty(field);
      // The input is still reported as invalid.
      expect(errors.map(error => error.path)).toEqual([field]);
    });

    it.each([
      ["ein", "org:us:ein"],
      ["uei", "org:us:uei"],
      ["duns", "org:xi:duns"],
    ] as const)("carries a non-string %s as is and still moves the others", (field, code) => {
      const { result } = upgrade({ ...v03Organization, [field]: 123456789 as never });

      expect(result.identifiers).toEqual({
        ...v04Organization.identifiers,
        [code]: { id: 123456789 },
      });
    });

    it("reports an out-of-contract identifiers key as dropped when overwriting it", () => {
      const existing = { "org:us:ein": { id: "999999999" } };
      const { result, errors } = upgrade({ ...v03Organization, identifiers: existing });

      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: "identifiers",
        sourceValue: existing,
      });

      expect(result.identifiers).toEqual({
        "org:us:ein": { id: "123456789" },
        "org:us:uei": { id: "AB1234567890" },
        "org:xi:duns": { id: "123456789" },
      });
    });
  });

  // ##########################################################################
  // Organization downgrade
  // ##########################################################################

  describe("Organization downgrade", () => {
    it("moves identifiers back into ein, uei and duns with the EIN dashed", () => {
      const { result, errors } = downgrade(v04Organization);

      expect(result).toEqual(v03Organization);
      expect(result).not.toHaveProperty("identifiers");
      expect(errors).toEqual([]);
    });

    it("keeps customFields unchanged", () => {
      const customFields = {
        legacyCode: { name: "legacyCode", fieldType: "string", value: "X" },
      };
      const { result } = downgrade({ ...v04Organization, customFields });

      expect(result.customFields).toEqual(customFields);
    });

    it("reports a dropped error for allIds when id is set and allIds has other entries", () => {
      const allIds = [
        { id: "123456789", status: "active" as const },
        { id: "987654321", status: "archived" as const },
      ];
      const { result, errors } = downgrade(
        withIdentifiers({ "org:us:ein": { id: "123456789", allIds } })
      );

      expect(result.ein).toBe("12-3456789");
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: 'identifiers["org:us:ein"].allIds',
        sourceValue: allIds,
      });
    });

    it("narrows to the first active entry when only allIds is set", () => {
      const allIds = [
        { id: "987654321", status: "archived" as const },
        { id: "123456789", status: "active" as const },
      ];
      const { result, errors } = downgrade(withIdentifiers({ "org:us:ein": { allIds } }));

      expect(result.ein).toBe("12-3456789");
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.narrowed",
        path: 'identifiers["org:us:ein"].allIds',
      });
    });

    it("folds a second active entry into the single narrowed error", () => {
      const allIds = [
        { id: "123456789", status: "active" as const },
        { id: "987654321", status: "active" as const },
      ];
      const { result, errors } = downgrade(withIdentifiers({ "org:us:ein": { allIds } }));

      expect(result.ein).toBe("12-3456789");
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.narrowed",
        path: 'identifiers["org:us:ein"].allIds',
        sourceValue: allIds,
      });
    });

    it.each([
      ["uei", "org:us:uei", "AB1234567890", "CD1234567890"],
      ["duns", "org:xi:duns", "123456789", "987654321"],
    ] as const)(
      "narrows %s from allIds and copies the value verbatim",
      (field, code, kept, other) => {
        const allIds = [
          { id: other, status: "archived" as const },
          { id: kept, status: "active" as const },
        ];
        const { result, errors } = downgrade(withIdentifiers({ [code]: { allIds } }));

        expect(result[field]).toBe(kept);
        expect(errors).toHaveLength(1);
        expect(errors[0]).toMatchObject({
          code: "migration.narrowed",
          path: formatPath(["identifiers", code, "allIds"]),
        });
      }
    );

    it.each([
      ["uei", "org:us:uei", "AB1234567890", "CD1234567890"],
      ["duns", "org:xi:duns", "123456789", "987654321"],
    ] as const)(
      "sets %s from id and drops its other allIds entries",
      (field, code, kept, other) => {
        const allIds = [{ id: other, status: "active" as const }];
        const { result, errors } = downgrade(withIdentifiers({ [code]: { id: kept, allIds } }));

        expect(result[field]).toBe(kept);
        expect(errors).toHaveLength(1);
        expect(errors[0]).toMatchObject({
          code: "migration.dropped",
          path: formatPath(["identifiers", code, "allIds"]),
          sourceValue: allIds,
        });
      }
    );

    it("drops allIds with no ein when there is no id and every entry is archived", () => {
      const allIds = [{ id: "987654321", status: "archived" as const }];
      const { result, errors } = downgrade(withIdentifiers({ "org:us:ein": { allIds } }));

      expect(result).not.toHaveProperty("ein");
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: 'identifiers["org:us:ein"].allIds',
        sourceValue: allIds,
      });
    });

    it("reports a dropped error for the registry of an identifier", () => {
      const registry = { code: "org:us:ein" as const, url: "https://example.com/registry" };
      const { result, errors } = downgrade(
        withIdentifiers({ "org:us:ein": { id: "123456789", registry } })
      );

      expect(result.ein).toBe("12-3456789");
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: 'identifiers["org:us:ein"].registry',
        sourceValue: registry,
      });
    });

    it("reports a dropped error for identifiers.systemId", () => {
      const systemId = { id: "3fa85f64-5717-4562-b3fc-2c963f66afa6" };
      const { errors } = downgrade(withIdentifiers({ systemId }));

      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: "identifiers.systemId",
        sourceValue: systemId,
      });
    });

    it("reports a dropped error for identifiers.otherIds", () => {
      const otherIds = { "org:us:other": { id: "abc" } };
      const { errors } = downgrade(withIdentifiers({ otherIds }));

      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: "identifiers.otherIds",
        sourceValue: otherIds,
      });
    });

    it("skips a null identifier and still moves the others", () => {
      const { result, errors } = downgrade(
        withIdentifiers({ ...v04Organization.identifiers, "org:us:ein": null as never })
      );

      expect(result).not.toHaveProperty("ein");
      expect(result.uei).toBe("AB1234567890");
      expect(result.duns).toBe("123456789");
      // The input is still reported as invalid.
      expect(errors.map(error => error.path)).toEqual(['identifiers["org:us:ein"]']);
    });

    it("reports a dropped error for an identifier the step doesn't map", () => {
      const other = { id: "123456789RC0001" };
      const { result, errors } = downgrade(
        withIdentifiers({ ...v04Organization.identifiers, "org:ca:bn": other } as never)
      );

      expect(result.ein).toBe("12-3456789");
      expect(errors.filter(error => error.code !== undefined)).toEqual([
        expect.objectContaining({
          code: "migration.dropped",
          path: 'identifiers["org:ca:bn"]',
          sourceValue: other,
        }),
      ]);
    });

    it("reports no error for an empty allIds alongside id", () => {
      const { errors } = downgrade(
        withIdentifiers({ "org:us:ein": { id: "123456789", allIds: [] } })
      );

      expect(errors).toEqual([]);
    });

    it("reports no error when allIds holds only the same id", () => {
      const { result, errors } = downgrade(
        withIdentifiers({
          "org:us:ein": { id: "123456789", allIds: [{ id: "123456789", status: "active" }] },
        })
      );

      expect(result.ein).toBe("12-3456789");
      expect(errors).toEqual([]);
    });

    it("orders errors ein, uei, duns, then systemId, otherIds", () => {
      const archived = [{ id: "987654321", status: "archived" as const }];
      const { errors } = downgrade(
        withIdentifiers({
          otherIds: { "org:us:other": { id: "abc" } },
          systemId: { id: "3fa85f64-5717-4562-b3fc-2c963f66afa6" },
          "org:xi:duns": { id: "123456789", allIds: archived },
          "org:us:uei": { id: "AB1234567890", allIds: [{ id: "CD1234567890", status: "active" }] },
          "org:us:ein": { id: "123456789", allIds: archived },
        })
      );

      expect(errors.map(error => error.path)).toEqual([
        'identifiers["org:us:ein"].allIds',
        'identifiers["org:us:uei"].allIds',
        'identifiers["org:xi:duns"].allIds',
        "identifiers.systemId",
        "identifiers.otherIds",
      ]);
    });

    it("reports paths in the formatPath format", () => {
      const { errors } = downgrade(
        withIdentifiers({
          "org:us:ein": {
            id: "123456789",
            registry: { code: "org:us:ein" },
            allIds: [{ id: "987654321", status: "archived" }],
          },
          systemId: { id: "3fa85f64-5717-4562-b3fc-2c963f66afa6" },
        })
      );

      expect(errors.map(error => error.path)).toEqual([
        formatPath(["identifiers", "org:us:ein", "registry"]),
        formatPath(["identifiers", "org:us:ein", "allIds"]),
        formatPath(["identifiers", "systemId"]),
      ]);
    });
  });

  // ##########################################################################
  // Round trips
  // ##########################################################################

  describe("round trips", () => {
    it("downgrading an upgraded 0.3.0 organization restores it without errors", () => {
      const { result } = upgrade(v03Organization);
      const back = downgrade(result);

      expect(back.result).toEqual(v03Organization);
      expect(back.errors).toEqual([]);
    });

    it("upgrading a downgraded 0.4.0 organization restores it without errors", () => {
      const { result } = downgrade(v04Organization);
      const back = upgrade(result);

      expect(back.result).toEqual(v04Organization);
      expect(back.errors).toEqual([]);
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
