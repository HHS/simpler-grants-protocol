/**
 * Tests for the hand-written `OrganizationBase` migration schemas
 * (`@/migrations/v0_3-v0_4/schemas`, `@/migrations/v0_4-v0_5/schemas`).
 *
 * Covers the 0.3.0 legacy identifier fields, the 0.4.0 / 0.5.0 declared-key
 * boundaries, parsing of the published OpenAPI `OrganizationBase` example for
 * each version, and pass-through of properties outside the contract.
 */

import { describe, it, expect } from "vitest";
import * as yaml from "js-yaml";
import * as fs from "fs";
import * as path from "path";

import { OrganizationV03Schema, OrganizationV04Schema } from "@/migrations/v0_3-v0_4/schemas";
import { OrganizationV05Schema } from "@/migrations/v0_4-v0_5/schemas";

// ############################################################################
// Fixtures
// ############################################################################

const OPENAPI_DIR = path.resolve(import.meta.dirname, "../../../../website/public/openapi");

type OpenApiSpec = {
  components: { schemas: Record<string, { example?: Record<string, unknown> }> };
};

/** Reads the `OrganizationBase` example from the published OpenAPI spec for a version. */
function loadOrganizationExample(version: string): Record<string, unknown> {
  const file = path.join(OPENAPI_DIR, `openapi.${version}.yaml`);
  const spec = yaml.load(fs.readFileSync(file, "utf8")) as OpenApiSpec;
  const example = spec.components.schemas["CommonGrants.Models.OrganizationBase"].example;
  if (!example) throw new Error(`No OrganizationBase example in openapi.${version}.yaml`);
  return example;
}

const v04Example = loadOrganizationExample("0.4.0");
const v05Example = loadOrganizationExample("0.5.0");

/** Returns a shallow copy of a record without the given key. */
function without(record: Record<string, unknown>, key: string): Record<string, unknown> {
  const copy = { ...record };
  delete copy[key];
  return copy;
}

// openapi.0.3.0.yaml has no OrganizationBase, so the 0.3.0 fixture is hand-written.
// Identifier values come from the `exampleOrg` in `@common-grants/core@0.3.5`.
const v03Organization: Record<string, unknown> = {
  ...without(v04Example, "identifiers"),
  ein: "12-3456789",
  uei: "AB1234567890",
  duns: "123456789012",
};

const declaredKeys = (schema: { shape: Record<string, unknown> }) => Object.keys(schema.shape);

// ############################################################################
// 0.3.0 schema
// ############################################################################

describe("OrganizationV03Schema", () => {
  it("parses an organization with ein, uei and duns", () => {
    const result = OrganizationV03Schema.safeParse(v03Organization);
    expect(result.success).toBe(true);
  });

  it("parses an organization with only id and name", () => {
    const result = OrganizationV03Schema.safeParse({ id: v03Organization.id, name: "Bare Org" });
    expect(result.success).toBe(true);
  });

  it("declares no identifiers", () => {
    expect(declaredKeys(OrganizationV03Schema)).not.toContain("identifiers");
  });

  it("rejects an invalid EIN", () => {
    const result = OrganizationV03Schema.safeParse({ ...v03Organization, ein: "12-345" });
    expect(result.success).toBe(false);
  });

  it("rejects an EIN in the 0.4.0 normalized format", () => {
    const result = OrganizationV03Schema.safeParse({ ...v03Organization, ein: "123456789" });
    expect(result.success).toBe(false);
  });

  it("rejects an invalid UEI", () => {
    const result = OrganizationV03Schema.safeParse({ ...v03Organization, uei: "not-a-uei" });
    expect(result.success).toBe(false);
  });

  it("rejects an organization missing name", () => {
    const withoutName = without(v03Organization, "name");
    const result = OrganizationV03Schema.safeParse(withoutName);
    expect(result.success).toBe(false);
  });

  it("passes identifiers on a 0.3 record through untouched", () => {
    const result = OrganizationV03Schema.safeParse({
      ...v03Organization,
      identifiers: v04Example.identifiers,
    });
    expect(result.success).toBe(true);
    expect(result.data).toHaveProperty("identifiers", v04Example.identifiers);
  });

  it("keeps properties outside the contract", () => {
    const result = OrganizationV03Schema.parse({ ...v03Organization, unknownKey: "kept" });
    expect(result).toHaveProperty("unknownKey", "kept");
  });
});

// ############################################################################
// 0.4.0 schema
// ############################################################################

describe("OrganizationV04Schema", () => {
  it("parses the OpenAPI OrganizationBase example", () => {
    const result = OrganizationV04Schema.safeParse(v04Example);
    expect(result.success).toBe(true);
  });

  it("declares identifiers and no ein, uei or duns", () => {
    const keys = declaredKeys(OrganizationV04Schema);
    expect(keys).toContain("identifiers");
    expect(keys).not.toContain("ein");
    expect(keys).not.toContain("uei");
    expect(keys).not.toContain("duns");
  });

  it("rejects an organization missing name", () => {
    const withoutName = without(v04Example, "name");
    const result = OrganizationV04Schema.safeParse(withoutName);
    expect(result.success).toBe(false);
  });

  it("keeps properties outside the contract", () => {
    const result = OrganizationV04Schema.parse({ ...v04Example, unknownKey: "kept" });
    expect(result).toHaveProperty("unknownKey", "kept");
  });

  it("rejects unknown keys inside identifiers, as the spec does", () => {
    const identifiers = { ...(v04Example.identifiers as object), unknownKey: "rejected" };
    const result = OrganizationV04Schema.safeParse({ ...v04Example, identifiers });
    expect(result.success).toBe(false);
  });
});

// ############################################################################
// 0.5.0 schema
// ############################################################################

describe("OrganizationV05Schema", () => {
  it("parses the OpenAPI OrganizationBase example", () => {
    const result = OrganizationV05Schema.safeParse(v05Example);
    expect(result.success).toBe(true);
  });

  it("declares identifiers plus status, aliases and relationships", () => {
    const keys = declaredKeys(OrganizationV05Schema);
    expect(keys).toContain("identifiers");
    expect(keys).toContain("status");
    expect(keys).toContain("aliases");
    expect(keys).toContain("relationships");
    expect(keys).not.toContain("ein");
  });

  it("rejects an organization missing name", () => {
    const withoutName = without(v05Example, "name");
    const result = OrganizationV05Schema.safeParse(withoutName);
    expect(result.success).toBe(false);
  });

  it("keeps properties outside the contract", () => {
    const result = OrganizationV05Schema.parse({ ...v05Example, unknownKey: "kept" });
    expect(result).toHaveProperty("unknownKey", "kept");
  });

  it("keeps unknown keys inside status", () => {
    const result = OrganizationV05Schema.parse({
      ...v05Example,
      status: { value: "active", unknownKey: "kept" },
    });
    expect(result.status).toHaveProperty("unknownKey", "kept");
  });

  it("rejects a status value outside the options", () => {
    const result = OrganizationV05Schema.safeParse({ ...v05Example, status: { value: "bogus" } });
    expect(result.success).toBe(false);
  });

  it("rejects an empty alias", () => {
    const result = OrganizationV05Schema.safeParse({ ...v05Example, aliases: [""] });
    expect(result.success).toBe(false);
  });
});
