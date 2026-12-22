/**
 * Tests for `chainMigrations(v0_3ToV0_4, v0_4ToV0_5)`, the ADR 0034 worked example.
 *
 * Covers the chain's identity and declared objects, the `Organization` upgrade and
 * downgrade across both steps (including the order of reported errors), and the
 * `Competition` upgrade, which only the second step declares.
 */

import { describe, it, expect, vi } from "vitest";

import { chainMigrations, type MigrationContext } from "@/migrations";
import { v0_3ToV0_4 } from "@/migrations/v0_3-v0_4/index";
import { v0_4ToV0_5 } from "@/migrations/v0_4-v0_5/index";

// ############################################################################
// Fixtures
// ############################################################################

const v0_3ToV0_5 = chainMigrations(v0_3ToV0_4, v0_4ToV0_5);

const orgId = "3fa85f64-5717-4562-b3fc-2c963f66afa6";

type OrganizationV03 = Parameters<typeof v0_3ToV0_5.schemas.Organization.toCommon>[0];
type OrganizationV05 = Parameters<typeof v0_3ToV0_5.schemas.Organization.fromCommon>[0];

// An organization as a 0.3.0 system stores it.
const v03Organization: OrganizationV03 = {
  id: orgId,
  name: "Acme Research Institute",
  ein: "12-3456789",
  uei: "AB1234567890",
  duns: "123456789",
};

// The same organization in 0.5.0, with an alias that 0.3.0 cannot hold.
const v05Organization: OrganizationV05 = {
  id: orgId,
  name: "Acme Research Institute",
  identifiers: {
    "org:us:ein": { id: "123456789" },
    "org:us:uei": { id: "AB1234567890" },
    "org:xi:duns": { id: "123456789" },
  },
  aliases: ["Acme"],
};

const oppId = "7c9e6679-7425-40de-944b-e07fc1f90ae7";
const formId = "9b2f1c3e-1d4a-4c6b-8e7f-0a1b2c3d4e5f";
const competitionId = "0f8fad5b-d9cb-469f-a165-70867728950e";
const timestamps = {
  createdAt: "2025-01-01T00:00:00+00:00",
  lastModifiedAt: "2025-01-02T00:00:00+00:00",
};

type CompetitionV04 = Parameters<typeof v0_4ToV0_5.schemas.Competition.toCommon>[0];

// A competition as a 0.4.0 system stores it: one form, and an opportunityId.
const v04Competition: CompetitionV04 = {
  id: competitionId,
  title: "FY25 Research Competition",
  status: { value: "open" },
  ...timestamps,
  opportunityId: oppId,
  forms: {
    forms: {
      app: { id: formId, name: "Application", ...timestamps },
    },
  },
};

// Resolves an opportunity id to the reference 0.5.0 requires.
const resolverContext: MigrationContext = {
  resolvers: { opportunity: id => ({ id, title: "Research Opportunity" }) },
};

// ############################################################################
// Chain identity
// ############################################################################

describe("chainMigrations(v0_3ToV0_4, v0_4ToV0_5)", () => {
  describe("chain identity", () => {
    it("binds from 0.3.0 and to 0.5.0", () => {
      expect(v0_3ToV0_5.from).toBe("0.3.0");
      expect(v0_3ToV0_5.to).toBe("0.5.0");
    });

    it("declares transforms for Competition and Organization", () => {
      const declared = Object.entries(v0_3ToV0_5.schemas as Record<string, { toCommon?: unknown }>)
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
    it("moves ein, uei and duns into identifiers across both steps", () => {
      const { result, errors } = v0_3ToV0_5.schemas.Organization.toCommon(v03Organization);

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
  });

  // ##########################################################################
  // Organization downgrade
  // ##########################################################################

  describe("Organization downgrade", () => {
    it("restores the 0.3.0 organization and reports the dropped aliases", () => {
      const { result, errors } = v0_3ToV0_5.schemas.Organization.fromCommon(v05Organization);

      expect(result).toEqual(v03Organization);
      expect(result).not.toHaveProperty("aliases");
      expect(result).not.toHaveProperty("identifiers");
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({ code: "migration.dropped", path: "aliases" });
    });

    it("reports the second step's errors before the first step's", () => {
      const { errors } = v0_3ToV0_5.schemas.Organization.fromCommon({
        ...v05Organization,
        identifiers: {
          ...v05Organization.identifiers,
          "org:us:ein": { id: "123456789", registry: { code: "org:us:ein" } },
        },
      });

      expect(errors.map(error => error.path)).toEqual([
        "aliases",
        'identifiers["org:us:ein"].registry',
      ]);
    });
  });

  // ##########################################################################
  // Competition upgrade
  // ##########################################################################

  describe("Competition upgrade", () => {
    it("matches the second step alone, since only it declares Competition", () => {
      const chained = v0_3ToV0_5.schemas.Competition.toCommon(v04Competition, resolverContext);
      const direct = v0_4ToV0_5.schemas.Competition.toCommon(v04Competition, resolverContext);

      expect(chained.result).toEqual(direct.result);
      expect(chained.errors).toEqual(direct.errors);
    });

    it("passes the context to the resolver", () => {
      const opportunity = vi.fn((id: string) => ({ id, title: "Research Opportunity" }));

      const { result, errors } = v0_3ToV0_5.schemas.Competition.toCommon(v04Competition, {
        resolvers: { opportunity },
      });

      expect(opportunity).toHaveBeenCalledWith(oppId);
      expect(result.opportunity).toEqual({ id: oppId, title: "Research Opportunity" });
      expect(errors).toEqual([]);
    });
  });
});
