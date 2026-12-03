/**
 * Tests for the experimental versioned opportunity schemas
 * (`@common-grants/sdk/experimental/schemas/v0.4`, `v0.5`, `v0.6`).
 *
 * Covers the ISO-string date contract, per-version field boundaries, validation
 * of parsed output against the published OpenAPI spec for each version,
 * declared-property parity with that spec, the unchanged unversioned schemas,
 * and the rule that stable SDK code never imports from `experimental/`.
 */

import { describe, it, expect, expectTypeOf } from "vitest";
import { z } from "zod";
import { Ajv, type ValidateFunction } from "ajv";
import addFormatsModule, { type FormatsPlugin } from "ajv-formats";
import * as yaml from "js-yaml";
import * as fs from "fs";
import * as path from "path";

import * as V04 from "@/experimental/schemas/v0_4/index";
import * as V05 from "@/experimental/schemas/v0_5/index";
import * as V06 from "@/experimental/schemas/v0_6/index";
import * as Shared from "@/experimental/schemas/_shared/index";
import { OpportunityBaseSchema as UnversionedOpportunityBaseSchema } from "@/schemas";
import { withCustomFields } from "@/extensions";
import { CustomFieldType } from "@/constants";

const addFormats = addFormatsModule as unknown as FormatsPlugin;

// ############################################################################
// Fixtures
// ############################################################################

const OPP_ID = "ac201443-5480-4e36-9799-a39765225153";
const ORG_ID = "bc201443-5480-4e36-9799-a39765225153";
const AWD_ID = "cc201443-5480-4e36-9799-a39765225153";

/** A rich `v0.4.0` opportunity exercising every field and event kind (no event times). */
const v04Opportunity = {
  id: OPP_ID,
  title: "Small business grant program",
  status: { value: "custom", customValue: "archived", description: "No longer accepting" },
  description: "Funding for small businesses",
  funding: {
    details: "Up to ten awards",
    totalAmountAvailable: { amount: "1000000.00", currency: "USD" },
    minAwardAmount: { amount: "10000", currency: "USD" },
    maxAwardAmount: { amount: "100000.50", currency: "USD" },
    minAwardCount: 1,
    maxAwardCount: 10,
    estimatedAwardCount: 5,
  },
  keyDates: {
    postDate: { name: "Posted", eventType: "singleDate", date: "2025-01-15" },
    closeDate: {
      name: "Application window",
      eventType: "dateRange",
      startDate: "2025-01-15",
      endDate: "2025-03-15",
      description: "Applications accepted",
    },
    otherDates: {
      infoSessions: { name: "Info sessions", eventType: "other", details: "Every Tuesday" },
    },
  },
  acceptedApplicantTypes: [
    { value: "for_profit_small_business" },
    { value: "custom", customValue: "co-op", description: "Cooperatives" },
  ],
  source: "https://example.org/grants/1",
  customFields: {
    legacyId: { name: "legacyId", fieldType: "integer", value: 42, description: "Old id" },
  },
  createdAt: "2025-01-01T17:01:01Z",
  lastModifiedAt: "2025-01-02T12:00:00+05:00",
};

const oppIds = {
  "opp:us:fon": { registry: { code: "opp:us:fon" }, id: "HHS-2025-001" },
  "opp:us:aln": { id: "93.001" },
  systemId: { id: OPP_ID },
};

const funders = {
  primary: {
    id: ORG_ID,
    name: "Example Agency",
    identifiers: { "org:us:ein": { id: "123456789" } },
  },
  otherOrgs: { partner: { id: AWD_ID, name: "Partner Foundation" } },
};

const awards = [
  {
    id: AWD_ID,
    title: "Example award",
    identifiers: { "awd:us:fain": { id: "FAIN-001" } },
  },
];

/** The `v0.5.0` additions to opportunity base. */
const v05Additions = { identifiers: oppIds, funders };

const v05Opportunity = { ...v04Opportunity, ...v05Additions };

const competitions = [{ id: OPP_ID, title: "Round one" }];

const versions = [
  { label: "v0.4", spec: "0.4.0", schemas: V04, hasV05Fields: false },
  { label: "v0.5", spec: "0.5.0", schemas: V05, hasV05Fields: true },
  { label: "v0.6", spec: "0.6.0", schemas: V06, hasV05Fields: true },
] as const;

// ############################################################################
// OpenAPI helpers
// ############################################################################

const OPENAPI_DIR = path.resolve(import.meta.dirname, "../../../../../website/public/openapi");

/** Core `isoTime`: a plain clock time with optional fraction and no offset (see #1319). */
const PLAIN_TIME = /^([01]\d|2[0-3]):[0-5]\d:[0-5]\d(\.\d+)?$/;

type JsonSchema = {
  properties?: Record<string, unknown>;
  required?: string[];
  allOf?: Array<{ $ref?: string }>;
};

type OpenApiSpec = { components: { schemas: Record<string, JsonSchema> } };

/**
 * Remove `example` and `examples` keys everywhere. The published specs embed
 * example objects containing `$id` (e.g. `"formA.json"`), which AJV would treat
 * as duplicate schema ids.
 */
function stripExamples(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stripExamples);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value)
        .filter(([key]) => key !== "example" && key !== "examples")
        .map(([key, child]) => [key, stripExamples(child)])
    );
  }
  return value;
}

function loadSpec(version: string): OpenApiSpec {
  const file = path.join(OPENAPI_DIR, `openapi.${version}.yaml`);
  return yaml.load(fs.readFileSync(file, "utf8")) as OpenApiSpec;
}

/** Build an AJV instance over a spec's component schemas, asserting formats are enforced. */
function buildAjv(spec: OpenApiSpec, id: string, { plainTime = false } = {}): Ajv {
  const ajv = new Ajv({ allErrors: true, strict: false, validateFormats: true });
  addFormats(ajv);
  if (plainTime) ajv.addFormat("time", PLAIN_TIME);
  ajv.addSchema({ components: { schemas: stripExamples(spec.components.schemas) } }, id);

  const probes: Array<[string, string]> = [
    ["uuid", "not-a-uuid"],
    ["uri", "not a uri"],
    ["date-time", "2026-01-01T00:00:00"],
    ["date", "2026-13-01"],
    ["time", "25:00:00"],
  ];
  for (const [format, bad] of probes) {
    if (ajv.validate({ type: "string", format }, bad)) {
      throw new Error(`format "${format}" is not enforced (accepted ${JSON.stringify(bad)})`);
    }
  }
  return ajv;
}

const MODEL = (name: string) => `CommonGrants.Models.${name}`;

function validatorFor(ajv: Ajv, id: string, model: string): ValidateFunction {
  const validate = ajv.getSchema(`${id}#/components/schemas/${MODEL(model)}`);
  if (!validate) throw new Error(`schema ${model} is not loaded from ${id}`);
  return validate;
}

/** Declared property names for a model, following `allOf` refs into the spec. */
function declaredProperties(spec: OpenApiSpec, name: string): string[] {
  const schema = spec.components.schemas[name];
  if (!schema) throw new Error(`missing ${name}`);
  const own = Object.keys(schema.properties ?? {});
  const inherited = (schema.allOf ?? []).flatMap(part =>
    part.$ref ? declaredProperties(spec, part.$ref.replace("#/components/schemas/", "")) : []
  );
  return [...new Set([...inherited, ...own])].sort();
}

/** Declared property names for a Zod object or an intersection of objects. */
function zodProperties(schema: z.ZodType): string[] {
  if (schema instanceof z.ZodObject) return Object.keys(schema.shape).sort();
  if (schema instanceof z.ZodIntersection) {
    const def = schema.def as unknown as { left: z.ZodType; right: z.ZodType };
    return [...new Set([...zodProperties(def.left), ...zodProperties(def.right)])].sort();
  }
  throw new Error("unsupported schema kind");
}

// ############################################################################
// ISO string scalars
// ############################################################################

describe("experimental ISO string scalars", () => {
  it("ISODateSchema accepts calendar dates and outputs strings", () => {
    expect(Shared.ISODateSchema.parse("2025-01-15")).toBe("2025-01-15");
    expect(Shared.ISODateSchema.safeParse("2025-13-01").success).toBe(false);
    expect(Shared.ISODateSchema.safeParse("2025-01-15T00:00:00Z").success).toBe(false);
    expect(Shared.ISODateSchema.safeParse(new Date()).success).toBe(false);
  });

  it("ISOTimeSchema accepts plain clock times and rejects UTC offsets", () => {
    expect(Shared.ISOTimeSchema.parse("17:00:00")).toBe("17:00:00");
    expect(Shared.ISOTimeSchema.parse("17:00:00.123")).toBe("17:00:00.123");
    expect(Shared.ISOTimeSchema.safeParse("17:00:00Z").success).toBe(false);
    expect(Shared.ISOTimeSchema.safeParse("17:00:00+05:00").success).toBe(false);
    expect(Shared.ISOTimeSchema.safeParse("25:00:00").success).toBe(false);
  });

  it("UTCDateTimeSchema requires an offset and outputs strings", () => {
    expect(Shared.UTCDateTimeSchema.parse("2025-01-01T17:01:01Z")).toBe("2025-01-01T17:01:01Z");
    expect(Shared.UTCDateTimeSchema.parse("2025-01-01T17:01:01+05:00")).toBe(
      "2025-01-01T17:01:01+05:00"
    );
    expect(Shared.UTCDateTimeSchema.safeParse("2025-01-01T17:01:01").success).toBe(false);
    expect(Shared.UTCDateTimeSchema.safeParse(new Date()).success).toBe(false);
  });

  // Documented behavior (see the #1475 plan's risks): RFC 3339 also allows a
  // lowercase `t`/`z` and a space separator, but `z.iso.datetime()` requires the
  // uppercase ISO 8601 form. Kept visible here in case the team later wants
  // that tolerance from `typespec-sdkgen-zod`.
  it("UTCDateTimeSchema rejects lowercase and space-separated RFC 3339 forms", () => {
    expect(Shared.UTCDateTimeSchema.safeParse("2025-01-01t17:01:01z").success).toBe(false);
    expect(Shared.UTCDateTimeSchema.safeParse("2025-01-01 17:01:01Z").success).toBe(false);
  });

  it("event schemas use plain times and the timeline is sealed", () => {
    expect(
      Shared.EventSchema.parse({
        name: "Deadline",
        eventType: "singleDate",
        date: "2025-03-15",
        time: "17:00:00",
      })
    ).toEqual({ name: "Deadline", eventType: "singleDate", date: "2025-03-15", time: "17:00:00" });
    expect(
      Shared.DateRangeEventSchema.safeParse({
        name: "Window",
        eventType: "dateRange",
        startDate: "2025-01-01",
        startTime: "09:00:00Z",
        endDate: "2025-01-31",
      }).success
    ).toBe(false);
    expect(Shared.OppTimelineSchema.safeParse({ extra: true }).success).toBe(false);
  });
});

// ############################################################################
// Per-version model behavior
// ############################################################################

describe.each(versions)("$label opportunity schemas", ({ schemas, hasV05Fields }) => {
  it("parses dates as strings that survive structuredClone and JSON", () => {
    const parsed = schemas.OpportunityBaseSchema.parse(v05Opportunity);
    expect(typeof parsed.createdAt).toBe("string");
    expect(typeof parsed.lastModifiedAt).toBe("string");
    expect(parsed.createdAt).toBe(v04Opportunity.createdAt);
    const postDate = parsed.keyDates?.postDate;
    expect(postDate?.eventType === "singleDate" && typeof postDate.date).toBe("string");
    expect(structuredClone(parsed)).toEqual(parsed);
    expect(JSON.parse(JSON.stringify(parsed))).toEqual(parsed);
  });

  it("converts to JSON Schema without errors", () => {
    for (const schema of [
      schemas.OpportunityBaseSchema,
      schemas.OpportunityDetailsSchema,
      schemas.OppRefSchema,
    ]) {
      expect(() => z.toJSONSchema(schema)).not.toThrow();
    }
    const jsonSchema = z.toJSONSchema(schemas.OpportunityBaseSchema) as {
      properties: Record<string, { type?: string; format?: string }>;
    };
    expect(jsonSchema.properties.createdAt).toMatchObject({ type: "string", format: "date-time" });
  });

  it("rejects an offset-less createdAt", () => {
    const result = schemas.OpportunityBaseSchema.safeParse({
      ...v04Opportunity,
      createdAt: "2025-01-01T17:01:01",
    });
    expect(result.success).toBe(false);
  });

  it("handles OppRef identifiers per version", () => {
    const ref = { id: OPP_ID, title: "Ref" };
    expect(schemas.OppRefSchema.parse(ref)).toEqual(ref);
    const withIds = schemas.OppRefSchema.safeParse({ ...ref, identifiers: oppIds });
    expect(withIds.success).toBe(hasV05Fields);
    if (hasV05Fields) expect(withIds.data).toEqual({ ...ref, identifiers: oppIds });
    expect(schemas.OppRefSchema.safeParse({ ...ref, unknown: 1 }).success).toBe(false);
  });

  it("handles opportunity identifiers and funders per version", () => {
    const shape = schemas.OpportunityBaseSchema.shape;
    expect("identifiers" in shape).toBe(hasV05Fields);
    expect("funders" in shape).toBe(hasV05Fields);

    const parsed = schemas.OpportunityBaseSchema.parse(v05Opportunity);
    if (hasV05Fields) {
      expect(parsed).toEqual(v05Opportunity);
    } else {
      expect(parsed).toEqual(v04Opportunity);
      expect("identifiers" in parsed).toBe(false);
      expect("funders" in parsed).toBe(false);
    }
  });

  it("validates funders only where they are modeled", () => {
    const result = schemas.OpportunityBaseSchema.safeParse({
      ...v04Opportunity,
      funders: { otherOrgs: {} },
    });
    expect(result.success).toBe(!hasV05Fields);
  });

  it("handles opportunity details awards per version", () => {
    const parsed = schemas.OpportunityDetailsSchema.parse({
      ...v05Opportunity,
      awards,
      competitions,
    });
    expect(parsed.competitions).toEqual(competitions);
    expect("awards" in parsed).toBe(hasV05Fields);
    if (hasV05Fields) expect((parsed as V05.OpportunityDetails).awards).toEqual(awards);

    const malformed = schemas.OpportunityDetailsSchema.safeParse({
      ...v05Opportunity,
      awards: [{ id: "not-a-uuid" }],
    });
    expect(malformed.success).toBe(!hasV05Fields);
  });

  it("works with withCustomFields() and keeps string dates", () => {
    const Schema = withCustomFields(schemas.OpportunityBaseSchema, {
      legacyId: { fieldType: CustomFieldType.integer, value: z.number().int() },
    } as const);
    const parsed = Schema.parse(v05Opportunity);
    expect(parsed.customFields?.legacyId?.value).toBe(42);
    expect(typeof parsed.createdAt).toBe("string");
    expect("funders" in parsed).toBe(hasV05Fields);
  });
});

describe("version module relationships", () => {
  it("v0.6 re-exports the v0.5 schemas unchanged", () => {
    expect(V06.OpportunityBaseSchema).toBe(V05.OpportunityBaseSchema);
    expect(V06.OpportunityDetailsSchema).toBe(V05.OpportunityDetailsSchema);
    expect(V06.OppRefSchema).toBe(V05.OppRefSchema);
    expect(Object.keys(V06).sort()).toEqual(Object.keys(V05).sort());
  });

  it("v0.5 exports every v0.4 name", () => {
    const v05Names = new Set(Object.keys(V05));
    expect(Object.keys(V04).filter(name => !v05Names.has(name))).toEqual([]);
  });

  it("shares date-free sub-schemas across versions", () => {
    expect(V04.MoneySchema).toBe(V05.MoneySchema);
    expect(V04.OppTimelineSchema).toBe(V05.OppTimelineSchema);
    expect(V04.SystemMetadataSchema).toBe(V05.SystemMetadataSchema);
  });
});

// ############################################################################
// Compile-time types
// ############################################################################

describe("experimental types", () => {
  it("v0.4 omits v0.5 fields and uses string dates", () => {
    expectTypeOf<V04.OpportunityBase>().not.toHaveProperty("funders");
    expectTypeOf<V04.OpportunityBase>().not.toHaveProperty("identifiers");
    expectTypeOf<V04.OpportunityDetails>().not.toHaveProperty("awards");
    expectTypeOf<V04.OppRef>().not.toHaveProperty("identifiers");
    expectTypeOf<V04.OpportunityBase["createdAt"]>().toEqualTypeOf<string>();
    expectTypeOf<V04.ISODate>().toEqualTypeOf<string>();
    expectTypeOf<V04.ISOTime>().toEqualTypeOf<string>();
    expectTypeOf<V04.UTCDateTime>().toEqualTypeOf<string>();
    expectTypeOf<V04.SingleDateEvent["date"]>().toEqualTypeOf<string>();
  });

  it("v0.5 and v0.6 include v0.5 fields and use string dates", () => {
    expectTypeOf<V05.OpportunityBase>().toHaveProperty("funders");
    expectTypeOf<V05.OpportunityBase>().toHaveProperty("identifiers");
    expectTypeOf<V05.OpportunityDetails>().toHaveProperty("awards");
    expectTypeOf<V05.OppRef>().toHaveProperty("identifiers");
    expectTypeOf<V05.OpportunityBase["createdAt"]>().toEqualTypeOf<string>();
    expectTypeOf<V06.OpportunityBase>().toEqualTypeOf<V05.OpportunityBase>();
    expectTypeOf<V06.OpportunityDetails>().toEqualTypeOf<V05.OpportunityDetails>();
  });

  it("withCustomFields infers string dates and version-appropriate fields", () => {
    const specs = {
      legacyId: { fieldType: CustomFieldType.integer, value: z.number().int() },
    } as const;
    const V04Schema = withCustomFields(V04.OpportunityBaseSchema, specs);
    const V05Schema = withCustomFields(V05.OpportunityBaseSchema, specs);
    type V04Custom = z.infer<typeof V04Schema>;
    type V05Custom = z.infer<typeof V05Schema>;
    expectTypeOf<V04Custom["createdAt"]>().toEqualTypeOf<string>();
    expectTypeOf<V05Custom["createdAt"]>().toEqualTypeOf<string>();
    expectTypeOf<V04Custom>().not.toHaveProperty("funders");
    expectTypeOf<V05Custom>().toHaveProperty("funders");
    expectTypeOf<
      NonNullable<NonNullable<V04Custom["customFields"]>["legacyId"]>["value"]
    >().toEqualTypeOf<number>();
    expect(V04Schema.parse(v04Opportunity).customFields?.legacyId?.value).toBe(42);
    expect(V05Schema.parse(v05Opportunity).funders).toEqual(funders);
  });
});

// ############################################################################
// Published OpenAPI validation and property parity
// ############################################################################

describe.each(versions)("$label against openapi.$spec.yaml", ({ spec: version, schemas }) => {
  const spec = loadSpec(version);
  const id = `openapi-${version}`;
  const strict = buildAjv(spec, id);
  const plainTime = buildAjv(spec, id, { plainTime: true });

  const detailsInput = { ...v05Opportunity, awards, competitions: [] };

  it("validates parsed OpportunityBase output", () => {
    const validate = validatorFor(strict, id, "OpportunityBase");
    const parsed = schemas.OpportunityBaseSchema.parse(v05Opportunity);
    expect(validate(parsed), JSON.stringify(validate.errors)).toBe(true);
  });

  it("validates parsed OpportunityDetails output", () => {
    const validate = validatorFor(strict, id, "OpportunityDetails");
    const parsed = schemas.OpportunityDetailsSchema.parse(detailsInput);
    expect(validate(parsed), JSON.stringify(validate.errors)).toBe(true);
  });

  it("validates parsed OppRef output", () => {
    const validate = validatorFor(strict, id, "OppRef");
    const input =
      schemas === V04
        ? { id: OPP_ID, title: "Ref" }
        : { id: OPP_ID, title: "Ref", identifiers: oppIds };
    const parsed = schemas.OppRefSchema.parse(input);
    expect(validate(parsed), JSON.stringify(validate.errors)).toBe(true);
  });

  it("rejects an invalid opportunity (negative control)", () => {
    const validate = validatorFor(strict, id, "OpportunityBase");
    const invalid = { ...schemas.OpportunityBaseSchema.parse(v04Opportunity), id: "not-a-uuid" };
    expect(validate(invalid)).toBe(false);
    const missingStatus: Record<string, unknown> = { ...v04Opportunity };
    delete missingStatus.status;
    expect(validate(missingStatus)).toBe(false);
  });

  // Core declares `isoTime` as a plain clock time, but the published spec's
  // `format: time` is RFC 3339 full-time, which requires an offset (#1319).
  it("validates plain event times only under the plain-time format", () => {
    const withTime = schemas.OpportunityBaseSchema.parse({
      ...v04Opportunity,
      keyDates: {
        postDate: { name: "Posted", eventType: "singleDate", date: "2025-01-15", time: "17:00:00" },
      },
    });
    expect(validatorFor(strict, id, "OpportunityBase")(withTime)).toBe(false);
    const aligned = validatorFor(plainTime, id, "OpportunityBase");
    expect(aligned(withTime), JSON.stringify(aligned.errors)).toBe(true);
  });

  it("declares exactly the spec's properties", () => {
    expect(zodProperties(schemas.OppRefSchema)).toEqual(declaredProperties(spec, MODEL("OppRef")));
    expect(zodProperties(schemas.OpportunityBaseSchema)).toEqual(
      declaredProperties(spec, MODEL("OpportunityBase"))
    );
    expect(zodProperties(schemas.OpportunityDetailsSchema)).toEqual(
      declaredProperties(spec, MODEL("OpportunityDetails"))
    );
  });

  it("requires exactly the spec's required properties", () => {
    for (const name of ["OppRef", "OpportunityBase"] as const) {
      const schema = schemas[`${name}Schema` as "OppRefSchema" | "OpportunityBaseSchema"];
      const required = Object.entries(schema.shape)
        .filter(([, field]) => !(field as z.ZodType).safeParse(undefined).success)
        .map(([key]) => key)
        .sort();
      expect(required).toEqual([...(spec.components.schemas[MODEL(name)].required ?? [])].sort());
    }
  });
});

// ############################################################################
// Unversioned compatibility and import boundary
// ############################################################################

describe("unversioned schemas are unchanged", () => {
  it("still output Date objects and keep v0.5 fields", () => {
    // The unversioned UTCDateTimeSchema accepts only a `Z` offset today.
    const parsed = UnversionedOpportunityBaseSchema.parse({
      ...v05Opportunity,
      lastModifiedAt: "2025-01-02T07:00:00Z",
    });
    expect(parsed.createdAt).toBeInstanceOf(Date);
    const postDate = parsed.keyDates?.postDate;
    expect(postDate?.eventType === "singleDate" && postDate.date).toBeInstanceOf(Date);
    expect(parsed.funders).toEqual(funders);
    expect(parsed.identifiers).toEqual(oppIds);
  });
});

describe("stable SDK code never imports experimental", () => {
  const srcDir = path.resolve(import.meta.dirname, "../../../src");
  const stableDirs = ["client", "constants", "extensions", "schemas", "types", "utils"];

  function stableFiles(): string[] {
    const files: string[] = [];
    for (const name of stableDirs) {
      for (const candidate of [path.join(srcDir, name), path.join(srcDir, `${name}.ts`)]) {
        if (!fs.existsSync(candidate)) continue;
        if (fs.statSync(candidate).isFile()) {
          files.push(candidate);
          continue;
        }
        for (const entry of fs.readdirSync(candidate, { recursive: true })) {
          const file = path.join(candidate, String(entry));
          if (file.endsWith(".ts") && fs.statSync(file).isFile()) files.push(file);
        }
      }
    }
    return files;
  }

  it("scans the stable source tree", () => {
    const files = stableFiles();
    expect(files.length).toBeGreaterThan(20);
    expect(files.some(file => file.endsWith(path.join("src", "types.ts")))).toBe(true);
    expect(files.some(file => file.includes(`${path.sep}experimental${path.sep}`))).toBe(false);
  });

  it("finds no import from experimental/", () => {
    const importPattern = /(?:from\s+|import\s*\(\s*|import\s+)["']([^"']+)["']/g;
    const offenders: string[] = [];
    for (const file of stableFiles()) {
      const source = fs.readFileSync(file, "utf8");
      for (const match of source.matchAll(importPattern)) {
        if (/(^|\/)experimental(\/|$)/.test(match[1])) {
          offenders.push(`${path.relative(srcDir, file)}: ${match[1]}`);
        }
      }
    }
    expect(offenders).toEqual([]);
  });
});
