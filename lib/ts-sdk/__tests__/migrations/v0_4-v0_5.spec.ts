/**
 * Tests for the `v0.4.0` to `v0.5.0` migration step (`@/migrations/v0_4-v0_5`).
 *
 * Covers the step's identity and declared objects, the `Organization` upgrade
 * and its downgrade, which drops `status`, `aliases` and `relationships` and
 * reports each as a `TransformError`, the `Competition` upgrade, which builds
 * the `opportunity` reference from the resolver and renames each form's `name`
 * to `title`, and the `Competition` downgrade, which reverses it. Both objects
 * pass custom fields and out-of-contract properties through.
 */

import { describe, it, expect, vi } from "vitest";

import type { MigrationContext } from "@/migrations";
import { v0_4ToV0_5 } from "@/migrations/v0_4-v0_5/index";
import type { OppRef } from "@/types";
import { without } from "../utils/openapi-examples.js";

// ############################################################################
// Organization fixtures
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
// Competition fixtures
// ############################################################################

const oppId = "7c9e6679-7425-40de-944b-e07fc1f90ae7";
const appFormId = "9b2f1c3e-1d4a-4c6b-8e7f-0a1b2c3d4e5f";
const budgetFormId = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d";
const competitionId = "0f8fad5b-d9cb-469f-a165-70867728950e";
const timestamps = {
  createdAt: "2025-01-01T00:00:00+00:00",
  lastModifiedAt: "2025-01-02T00:00:00+00:00",
};

type CompetitionV04 = Parameters<typeof v0_4ToV0_5.schemas.Competition.toCommon>[0];
type CompetitionV05 = Parameters<typeof v0_4ToV0_5.schemas.Competition.fromCommon>[0];

const v04Competition: CompetitionV04 = {
  id: competitionId,
  title: "FY25 Research Competition",
  status: { value: "open" },
  ...timestamps,
  opportunityId: oppId,
  forms: {
    forms: {
      app: { id: appFormId, name: "Application", ...timestamps },
      budget: { id: budgetFormId, name: "Budget", ...timestamps },
    },
  },
};

const v05Competition: CompetitionV05 = {
  id: competitionId,
  title: "FY25 Research Competition",
  status: { value: "open" },
  ...timestamps,
  opportunity: { id: oppId, title: "Research Opportunity" },
  forms: {
    forms: {
      app: { id: appFormId, title: "Application", ...timestamps },
      budget: { id: budgetFormId, title: "Budget", ...timestamps },
    },
  },
};

const resolverContext: MigrationContext = {
  resolvers: { opportunity: id => ({ id, title: "Research Opportunity" }) },
};

const upgradeCompetition = (record: CompetitionV04, context?: MigrationContext) =>
  v0_4ToV0_5.schemas.Competition.toCommon(record, context);
const downgradeCompetition = (record: CompetitionV05) =>
  v0_4ToV0_5.schemas.Competition.fromCommon(record);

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

  // ##########################################################################
  // Competition upgrade
  // ##########################################################################

  describe("Competition upgrade", () => {
    it("builds the opportunity reference from the resolver and drops opportunityId", () => {
      const { result, errors } = upgradeCompetition(v04Competition, resolverContext);

      expect(result.opportunity).toEqual({ id: oppId, title: "Research Opportunity" });
      expect(result).not.toHaveProperty("opportunityId");
      expect(errors).toEqual([]);
    });

    it("renames name to title on every form", () => {
      const { result } = upgradeCompetition(v04Competition, resolverContext);

      expect(result.forms.forms.app).toMatchObject({ id: appFormId, title: "Application" });
      expect(result.forms.forms.budget).toMatchObject({ id: budgetFormId, title: "Budget" });
      expect(result.forms.forms.app).not.toHaveProperty("name");
      expect(result.forms.forms.budget).not.toHaveProperty("name");
    });

    it("keeps the competition title unchanged", () => {
      const { result } = upgradeCompetition(v04Competition, resolverContext);

      expect(result.title).toBe("FY25 Research Competition");
    });

    it("carries resolver identifiers onto the reference", () => {
      const identifiers = { "opp:us:fon": { id: "HHS-2025-001" } };
      const { result } = upgradeCompetition(v04Competition, {
        resolvers: { opportunity: id => ({ id, title: "Research Opportunity", identifiers }) },
      });

      expect(result.opportunity.identifiers).toEqual(identifiers);
    });

    it("keeps the record id and ignores extra keys from the resolver", () => {
      const { result } = upgradeCompetition(v04Competition, {
        resolvers: {
          opportunity: () =>
            ({
              id: "11111111-1111-4111-8111-111111111111",
              title: "Research Opportunity",
              extra: "x",
            }) as OppRef,
        },
      });

      expect(result.opportunity.id).toBe(oppId);
      expect(result.opportunity).not.toHaveProperty("extra");
    });

    it("reports migration.unresolved when there is no context", () => {
      const { result, errors } = upgradeCompetition(v04Competition);

      expect(result.opportunity.id).toBe(oppId);
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({ code: "migration.unresolved", path: "opportunity.title" });
    });

    it("reports migration.unresolved when the resolver returns undefined", () => {
      const { result, errors } = upgradeCompetition(v04Competition, {
        resolvers: { opportunity: () => undefined },
      });

      expect(result.opportunity.id).toBe(oppId);
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({ code: "migration.unresolved", path: "opportunity.title" });
    });

    it("reports migration.unresolved with the cause when the resolver throws", () => {
      const boom = new Error("lookup failed");
      const { result, errors } = upgradeCompetition(v04Competition, {
        resolvers: {
          opportunity: () => {
            throw boom;
          },
        },
      });

      expect(result.opportunity.id).toBe(oppId);
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({ code: "migration.unresolved", path: "opportunity.title" });
      expect(errors[0].cause).toBe(boom);
    });

    it("keeps customFields and out-of-contract properties unchanged", () => {
      const { result } = upgradeCompetition(
        {
          ...v04Competition,
          customFields,
          notInSpec: "kept",
          forms: {
            forms: {
              app: { ...v04Competition.forms.forms.app, formExtra: "kept" },
            },
            formsExtra: "kept",
          },
        },
        resolverContext
      );

      expect(result.customFields).toEqual(customFields);
      expect(result.notInSpec).toBe("kept");
      expect(result.forms.formsExtra).toBe("kept");
      expect(result.forms.forms.app.formExtra).toBe("kept");
    });

    it("still builds the reference when forms is missing", () => {
      const record = without(v04Competition, "forms");
      const { result, errors } = upgradeCompetition(
        record as unknown as CompetitionV04,
        resolverContext
      );

      expect(result.opportunity).toEqual({ id: oppId, title: "Research Opportunity" });
      expect(errors.map(error => error.path)).toEqual(["forms"]);
    });

    it("still renames the other forms when one is null", () => {
      const { result, errors } = upgradeCompetition(
        {
          ...v04Competition,
          forms: { forms: { ...v04Competition.forms.forms, app: null as never } },
        },
        resolverContext
      );

      expect(result.opportunity).toEqual({ id: oppId, title: "Research Opportunity" });
      expect(result.forms.forms.app).toBeNull();
      expect(result.forms.forms.budget).toMatchObject({ id: budgetFormId, title: "Budget" });
      expect(errors.map(error => error.path)).toEqual(["forms.forms.app"]);
    });

    it("renames forms without calling the resolver when opportunityId is missing", () => {
      const opportunity = vi.fn((id: string) => ({ id, title: "Research Opportunity" }));
      const record = without(v04Competition, "opportunityId");
      const { result, errors } = upgradeCompetition(record as unknown as CompetitionV04, {
        resolvers: { opportunity },
      });

      expect(opportunity).not.toHaveBeenCalled();
      expect(result.forms.forms.app).toMatchObject({ id: appFormId, title: "Application" });
      expect(errors.map(error => error.path)).toEqual(["opportunityId", "opportunity"]);
    });

    it("reports existing opportunity and form title values it overwrites", () => {
      const existing = { id: oppId, title: "Old title" };
      const { result, errors } = upgradeCompetition(
        {
          ...v04Competition,
          opportunity: existing,
          forms: { forms: { app: { ...v04Competition.forms.forms.app, title: "Old form" } } },
        },
        resolverContext
      );

      expect(result.opportunity.title).toBe("Research Opportunity");
      expect(result.forms.forms.app.title).toBe("Application");
      expect(errors).toHaveLength(2);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: "forms.forms.app.title",
        sourceValue: "Old form",
      });
      expect(errors[1]).toMatchObject({
        code: "migration.dropped",
        path: "opportunity",
        sourceValue: existing,
      });
    });

    it("upgrades empty forms without errors", () => {
      const { result, errors } = upgradeCompetition(
        { ...v04Competition, forms: { forms: {} } },
        resolverContext
      );

      expect(result.forms.forms).toEqual({});
      expect(errors).toEqual([]);
    });
  });

  // ##########################################################################
  // Competition downgrade
  // ##########################################################################

  describe("Competition downgrade", () => {
    it("flattens opportunity to opportunityId and renames title to name", () => {
      const { result, errors } = downgradeCompetition(v05Competition);

      expect(result.opportunityId).toBe(oppId);
      expect(result).not.toHaveProperty("opportunity");
      expect(result.forms.forms.app).toMatchObject({ id: appFormId, name: "Application" });
      expect(result.forms.forms.budget).toMatchObject({ id: budgetFormId, name: "Budget" });
      expect(result.forms.forms.app).not.toHaveProperty("title");
      expect(result.forms.forms.budget).not.toHaveProperty("title");
      expect(errors).toEqual([]);
    });

    it("reports no errors when the reference has a title and identifiers", () => {
      const { result, errors } = downgradeCompetition({
        ...v05Competition,
        opportunity: {
          id: oppId,
          title: "Research Opportunity",
          identifiers: { "opp:us:fon": { id: "HHS-2025-001" } },
        },
      });

      expect(result.opportunityId).toBe(oppId);
      expect(errors).toEqual([]);
    });

    it("round-trips a 0.4.0 competition through upgrade and downgrade", () => {
      const upgraded = upgradeCompetition(v04Competition, resolverContext).result;

      expect(downgradeCompetition(upgraded).result).toEqual(v04Competition);
    });

    it("keeps customFields and out-of-contract properties unchanged", () => {
      const { result } = downgradeCompetition({
        ...v05Competition,
        customFields,
        notInSpec: "kept",
        forms: {
          forms: { app: { ...v05Competition.forms.forms.app, formExtra: "kept" } },
          formsExtra: "kept",
        },
      });

      expect(result.customFields).toEqual(customFields);
      expect(result.notInSpec).toBe("kept");
      expect(result.forms.formsExtra).toBe("kept");
      expect(result.forms.forms.app.formExtra).toBe("kept");
    });

    it("reports out-of-contract keys on the opportunity reference as dropped", () => {
      const { result, errors } = downgradeCompetition({
        ...v05Competition,
        opportunity: { ...v05Competition.opportunity, notInSpec: "lost" },
      });

      expect(result.opportunityId).toBe(oppId);
      expect(errors).toHaveLength(1);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: "opportunity.notInSpec",
        sourceValue: "lost",
      });
    });

    it("still sets opportunityId when forms is missing", () => {
      const record = without(v05Competition, "forms");
      const { result, errors } = downgradeCompetition(record as unknown as CompetitionV05);

      expect(result.opportunityId).toBe(oppId);
      expect(errors.map(error => error.path)).toEqual(["forms"]);
    });

    it("still renames the other forms when one is null", () => {
      const { result, errors } = downgradeCompetition({
        ...v05Competition,
        forms: { forms: { ...v05Competition.forms.forms, app: null as never } },
      });

      expect(result.opportunityId).toBe(oppId);
      expect(result.forms.forms.app).toBeNull();
      expect(result.forms.forms.budget).toMatchObject({ id: budgetFormId, name: "Budget" });
      expect(errors.map(error => error.path)).toEqual(["forms.forms.app"]);
    });

    it("still renames forms when opportunity is missing", () => {
      const record = without(v05Competition, "opportunity");
      const { result, errors } = downgradeCompetition(record as unknown as CompetitionV05);

      expect(result.forms.forms.app).toMatchObject({ id: appFormId, name: "Application" });
      expect(errors.map(error => error.path)).toEqual(["opportunity", "opportunityId"]);
    });

    it("reports existing opportunityId and form name values it overwrites", () => {
      const { result, errors } = downgradeCompetition({
        ...v05Competition,
        opportunityId: "old-id",
        forms: { forms: { app: { ...v05Competition.forms.forms.app, name: "Old form" } } },
      });

      expect(result.opportunityId).toBe(oppId);
      expect(result.forms.forms.app.name).toBe("Application");
      expect(errors).toHaveLength(2);
      expect(errors[0]).toMatchObject({
        code: "migration.dropped",
        path: "forms.forms.app.name",
        sourceValue: "Old form",
      });
      expect(errors[1]).toMatchObject({
        code: "migration.dropped",
        path: "opportunityId",
        sourceValue: "old-id",
      });
    });

    it("downgrades empty forms without errors", () => {
      const { result, errors } = downgradeCompetition({ ...v05Competition, forms: { forms: {} } });

      expect(result.forms.forms).toEqual({});
      expect(errors).toEqual([]);
    });
  });
});
