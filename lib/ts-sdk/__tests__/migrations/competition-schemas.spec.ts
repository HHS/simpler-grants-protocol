/**
 * Tests for the hand-written `CompetitionBase` and `FormBase` migration schemas
 * (`@/migrations/v0_4-v0_5/schemas`).
 *
 * Covers the required-field boundaries of each version, parsing of the
 * published OpenAPI `CompetitionBase` and `FormBase` examples, pass-through of
 * properties outside the contract, and that the schemas stay private to the
 * migration steps (not reachable from a `package.json` subpath or public index).
 */

import { describe, it, expect } from "vitest";
import * as fs from "fs";
import * as path from "path";

import { loadExample, without } from "../utils/openapi-examples.js";
import {
  FormV04Schema,
  FormV05Schema,
  CompetitionV04Schema,
  CompetitionV05Schema,
} from "@/migrations/v0_4-v0_5/schemas";

// ############################################################################
// Fixtures
// ############################################################################

const SDK_ROOT = path.resolve(import.meta.dirname, "../..");

const v04Competition = loadExample("0.4.0", "CompetitionBase");
const v05Competition = loadExample("0.5.0", "CompetitionBase");
const v04Form = loadExample("0.4.0", "FormBase");
const v05Form = loadExample("0.5.0", "FormBase");

const COMPETITION_COMMON_REQUIRED = [
  "id",
  "title",
  "status",
  "forms",
  "createdAt",
  "lastModifiedAt",
];

function withForms(
  competition: Record<string, unknown>,
  forms: Record<string, unknown>
): Record<string, unknown> {
  return { ...competition, forms: { forms } };
}

// ############################################################################
// FormV04Schema
// ############################################################################

describe("FormV04Schema", () => {
  it("parses the OpenAPI FormBase example", () => {
    const result = FormV04Schema.safeParse(v04Form);
    expect(result.success).toBe(true);
  });

  it("rejects a form missing name", () => {
    const result = FormV04Schema.safeParse(without(v04Form, "name"));
    expect(result.success).toBe(false);
  });

  it("rejects a form carrying title but no name", () => {
    const result = FormV04Schema.safeParse({ ...without(v04Form, "name"), title: "Form A" });
    expect(result.success).toBe(false);
  });

  it("keeps title as an unknown key when name is present", () => {
    const result = FormV04Schema.parse({ ...v04Form, title: "kept" });
    expect(result).toHaveProperty("title", "kept");
  });

  it("keeps properties outside the contract", () => {
    const result = FormV04Schema.parse({ ...v04Form, unknownKey: "kept" });
    expect(result).toHaveProperty("unknownKey", "kept");
  });
});

// ############################################################################
// FormV05Schema
// ############################################################################

describe("FormV05Schema", () => {
  it("parses the OpenAPI FormBase example", () => {
    const result = FormV05Schema.safeParse(v05Form);
    expect(result.success).toBe(true);
  });

  it("rejects a form missing title", () => {
    const result = FormV05Schema.safeParse(without(v05Form, "title"));
    expect(result.success).toBe(false);
  });

  it("rejects a form carrying name but no title", () => {
    const result = FormV05Schema.safeParse({ ...without(v05Form, "title"), name: "Form A" });
    expect(result.success).toBe(false);
  });

  it("keeps name as an unknown key when title is present", () => {
    const result = FormV05Schema.parse({ ...v05Form, name: "kept" });
    expect(result).toHaveProperty("name", "kept");
  });

  it("keeps properties outside the contract", () => {
    const result = FormV05Schema.parse({ ...v05Form, unknownKey: "kept" });
    expect(result).toHaveProperty("unknownKey", "kept");
  });
});

// ############################################################################
// CompetitionV04Schema
// ############################################################################

describe("CompetitionV04Schema", () => {
  it("parses the OpenAPI CompetitionBase example", () => {
    const result = CompetitionV04Schema.safeParse(v04Competition);
    expect(result.success).toBe(true);
  });

  it.each([...COMPETITION_COMMON_REQUIRED, "opportunityId"])(
    "rejects a competition missing %s",
    key => {
      const result = CompetitionV04Schema.safeParse(without(v04Competition, key));
      expect(result.success).toBe(false);
    }
  );

  it("rejects a competition carrying opportunity but no opportunityId", () => {
    const result = CompetitionV04Schema.safeParse({
      ...without(v04Competition, "opportunityId"),
      opportunity: { id: v04Competition.opportunityId, title: "Opportunity" },
    });
    expect(result.success).toBe(false);
  });

  it("rejects a non-ISO createdAt", () => {
    const result = CompetitionV04Schema.safeParse({ ...v04Competition, createdAt: "yesterday" });
    expect(result.success).toBe(false);
  });

  it("rejects a status value outside the options", () => {
    const result = CompetitionV04Schema.safeParse({
      ...v04Competition,
      status: { value: "bogus" },
    });
    expect(result.success).toBe(false);
  });

  it("rejects a nested form missing name", () => {
    const result = CompetitionV04Schema.safeParse(
      withForms(v04Competition, { formA: without(v04Form, "name") })
    );
    expect(result.success).toBe(false);
  });

  it("parses an empty forms record", () => {
    const result = CompetitionV04Schema.safeParse(withForms(v04Competition, {}));
    expect(result.success).toBe(true);
  });

  it("keeps properties outside the contract on the competition", () => {
    const result = CompetitionV04Schema.parse({ ...v04Competition, unknownKey: "kept" });
    expect(result).toHaveProperty("unknownKey", "kept");
  });

  it("keeps properties outside the contract on the forms wrapper", () => {
    const forms = { ...(v04Competition.forms as object), unknownKey: "kept" };
    const result = CompetitionV04Schema.parse({ ...v04Competition, forms });
    expect(result.forms).toHaveProperty("unknownKey", "kept");
  });

  it("keeps properties outside the contract on a nested form", () => {
    const result = CompetitionV04Schema.parse(
      withForms(v04Competition, { formA: { ...v04Form, unknownKey: "kept" } })
    );
    expect(result.forms.forms.formA).toHaveProperty("unknownKey", "kept");
  });
});

// ############################################################################
// CompetitionV05Schema
// ############################################################################

describe("CompetitionV05Schema", () => {
  it("parses the OpenAPI CompetitionBase example", () => {
    const result = CompetitionV05Schema.safeParse(v05Competition);
    expect(result.success).toBe(true);
  });

  it("rejects an opportunity missing title", () => {
    const opportunity = without(v05Competition.opportunity as Record<string, unknown>, "title");
    const result = CompetitionV05Schema.safeParse({ ...v05Competition, opportunity });
    expect(result.success).toBe(false);
  });

  it("rejects an opportunity missing id", () => {
    const opportunity = without(v05Competition.opportunity as Record<string, unknown>, "id");
    const result = CompetitionV05Schema.safeParse({ ...v05Competition, opportunity });
    expect(result.success).toBe(false);
  });

  it.each([...COMPETITION_COMMON_REQUIRED, "opportunity"])(
    "rejects a competition missing %s",
    key => {
      const result = CompetitionV05Schema.safeParse(without(v05Competition, key));
      expect(result.success).toBe(false);
    }
  );

  it("rejects a competition carrying opportunityId but no opportunity", () => {
    const opportunity = v05Competition.opportunity as Record<string, unknown>;
    const result = CompetitionV05Schema.safeParse({
      ...without(v05Competition, "opportunity"),
      opportunityId: opportunity.id,
    });
    expect(result.success).toBe(false);
  });

  it("rejects a nested form missing title", () => {
    const result = CompetitionV05Schema.safeParse(
      withForms(v05Competition, { formA: without(v05Form, "title") })
    );
    expect(result.success).toBe(false);
  });

  it("parses an empty forms record", () => {
    const result = CompetitionV05Schema.safeParse(withForms(v05Competition, {}));
    expect(result.success).toBe(true);
  });

  it("keeps properties outside the contract on the competition", () => {
    const result = CompetitionV05Schema.parse({ ...v05Competition, unknownKey: "kept" });
    expect(result).toHaveProperty("unknownKey", "kept");
  });

  it("keeps properties outside the contract on the forms wrapper", () => {
    const forms = { ...(v05Competition.forms as object), unknownKey: "kept" };
    const result = CompetitionV05Schema.parse({ ...v05Competition, forms });
    expect(result.forms).toHaveProperty("unknownKey", "kept");
  });

  it("keeps properties outside the contract on a nested form", () => {
    const result = CompetitionV05Schema.parse(
      withForms(v05Competition, { formA: { ...v05Form, unknownKey: "kept" } })
    );
    expect(result.forms.forms.formA).toHaveProperty("unknownKey", "kept");
  });

  it("keeps unknown keys inside opportunity and its identifiers", () => {
    const identifiers = { "opp:ca:ref": { id: "kept" } };
    const opportunity = {
      ...(v05Competition.opportunity as object),
      identifiers,
      unknownKey: "kept",
    };
    const result = CompetitionV05Schema.parse({ ...v05Competition, opportunity });
    expect(result.opportunity).toHaveProperty("unknownKey", "kept");
    expect(result.opportunity.identifiers).toEqual(identifiers);
  });
});

// ############################################################################
// Privacy
// ############################################################################

const MIGRATIONS_DIR = path.join(SDK_ROOT, "src", "migrations");

/** A path into a step's private schema module, e.g. `v0_3-v0_4/schemas`. */
const STEP_SCHEMAS = /v0_\d+-v0_\d+\/schemas/;

/** Recursively lists every `.ts` file under a directory, skipping the step directories. */
function findSourceFiles(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap(entry => {
    const full = path.join(dir, entry.name);
    if (path.dirname(full) === MIGRATIONS_DIR && /^v0_\d+-v0_\d+$/.test(entry.name)) return [];
    if (entry.isDirectory()) return findSourceFiles(full);
    return entry.name.endsWith(".ts") ? [full] : [];
  });
}

describe("migration schema privacy", () => {
  it("exposes no package.json export that points at a step's schemas", () => {
    const pkg = JSON.parse(fs.readFileSync(path.join(SDK_ROOT, "package.json"), "utf8")) as {
      exports?: unknown;
    };
    expect(pkg.exports).toBeDefined();
    const entries = JSON.stringify(Object.entries(pkg.exports as Record<string, unknown>));
    expect(entries).not.toMatch(STEP_SCHEMAS);
  });

  it("imports no step's schemas from outside the step directories", () => {
    const sourceFiles = findSourceFiles(path.join(SDK_ROOT, "src"));
    expect(sourceFiles.length).toBeGreaterThan(0);
    for (const file of sourceFiles) {
      expect(fs.readFileSync(file, "utf8"), file).not.toMatch(STEP_SCHEMAS);
    }
  });
});
