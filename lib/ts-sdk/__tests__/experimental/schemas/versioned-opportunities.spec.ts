/**
 * Tests for the experimental versioned schemas
 * (`@common-grants/sdk/experimental/schemas/v0.3`, `v0.4`, `v0.5`, `v0.6`).
 *
 * Covers the ISO-string date contract, per-version field boundaries, validation
 * of parsed output against the published OpenAPI spec for each version,
 * declared-property parity with that spec, unversioned default schema independence,
 * and the rule that stable SDK code never imports from `experimental/`.
 */

import { describe, it, expect, expectTypeOf } from "vitest";
import { z } from "zod";
import { Ajv, type ValidateFunction } from "ajv";
import addFormatsModule, { type FormatsPlugin } from "ajv-formats";
import * as yaml from "js-yaml";
import * as fs from "fs";
import * as path from "path";

import * as V03 from "@/experimental/schemas/v0_3/index";
import * as V04 from "@/experimental/schemas/v0_4/index";
import * as V05 from "@/experimental/schemas/v0_5/index";
import * as V06 from "@/experimental/schemas/v0_6/index";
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
  { label: "v0.3", spec: "0.3.0", schemas: V03, hasV05Fields: false },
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
  it("IsoDateSchema accepts calendar dates and outputs strings", () => {
    expect(V06.IsoDateSchema.parse("2025-01-15")).toBe("2025-01-15");
    expect(V06.IsoDateSchema.safeParse("2025-13-01").success).toBe(false);
    expect(V06.IsoDateSchema.safeParse("2025-01-15T00:00:00Z").success).toBe(false);
    expect(V06.IsoDateSchema.safeParse(new Date()).success).toBe(false);
  });

  it("IsoTimeSchema accepts clock times without an offset and outputs strings verbatim", () => {
    for (const schemas of [V03, V04, V05, V06]) {
      expect(schemas.IsoTimeSchema.parse("17:00:00")).toBe("17:00:00");
      expect(schemas.IsoTimeSchema.parse("17:00:00.123")).toBe("17:00:00.123");
      expect(schemas.IsoTimeSchema.safeParse("17:00:00Z").success).toBe(false);
      expect(schemas.IsoTimeSchema.safeParse("17:00:00+05:00").success).toBe(false);
      expect(schemas.IsoTimeSchema.safeParse("25:00:00").success).toBe(false);
    }
  });

  it("event times reject a UTC offset", () => {
    const event = { name: "Close", eventType: "singleDate", date: "2025-01-15" } as const;
    expect(V06.SingleDateEventSchema.parse({ ...event, time: "17:00:00" }).time).toBe("17:00:00");
    expect(V06.SingleDateEventSchema.safeParse({ ...event, time: "17:00:00Z" }).success).toBe(
      false
    );
    const range = {
      name: "Window",
      eventType: "dateRange",
      startDate: "2025-01-01",
      endDate: "2025-01-31",
    } as const;
    expect(
      V06.DateRangeEventSchema.safeParse({ ...range, startTime: "09:00:00+05:00" }).success
    ).toBe(false);
    expect(V06.DateRangeEventSchema.safeParse({ ...range, endTime: "17:00:00Z" }).success).toBe(
      false
    );
  });

  it("SystemMetadataSchema requires an offset and outputs strings verbatim", () => {
    const parsed = V06.SystemMetadataSchema.parse({
      createdAt: "2025-01-01T17:01:01Z",
      lastModifiedAt: "2025-01-01T17:01:01+05:00",
    });
    expect(parsed.createdAt).toBe("2025-01-01T17:01:01Z");
    expect(parsed.lastModifiedAt).toBe("2025-01-01T17:01:01+05:00");
    expect(
      V06.SystemMetadataSchema.safeParse({
        createdAt: "2025-01-01T17:01:01",
        lastModifiedAt: "2025-01-01T17:01:01Z",
      }).success
    ).toBe(false);
    expect(
      V06.SystemMetadataSchema.safeParse({
        createdAt: new Date(),
        lastModifiedAt: "2025-01-01T17:01:01Z",
      }).success
    ).toBe(false);
  });

  it("event schemas validate plain times and timeline strips unknown keys", () => {
    expect(
      V06.EventSchema.parse({
        name: "Deadline",
        eventType: "singleDate",
        date: "2025-03-15",
        time: "17:00:00",
      })
    ).toEqual({ name: "Deadline", eventType: "singleDate", date: "2025-03-15", time: "17:00:00" });
    expect(V06.OppTimelineSchema.parse({ extra: true })).toEqual({});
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
    const withIds = schemas.OppRefSchema.parse({ ...ref, identifiers: oppIds });
    expect("identifiers" in withIds).toBe(hasV05Fields);
    if (hasV05Fields) expect(withIds).toEqual({ ...ref, identifiers: oppIds });
    expect(schemas.OppRefSchema.parse({ ...ref, unknown: 1 })).toEqual(ref);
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

  it("handles opportunity details awards per version and strips excluded competitions", () => {
    const parsed = schemas.OpportunityDetailsSchema.parse({
      ...v05Opportunity,
      awards,
      competitions,
    });
    expect("competitions" in parsed).toBe(false);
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
  it("supports drop-null customFields extensions without leaking null optionals", () => {
    const Extended = withCustomFields(schemas.OpportunityBaseSchema, {
      legacyId: {
        fieldType: CustomFieldType.integer,
        value: z.number().int(),
        description: "Legacy integer id",
      },
    } as const);
    const parsed = Extended.parse({
      ...v05Opportunity,
      funding: null,
      customFields: {
        legacyId: { name: "legacyId", fieldType: "integer", value: 42, description: null },
        extraNote: {
          name: "extraNote",
          fieldType: "string",
          value: "hi",
          schema: null,
          description: null,
        },
      },
    });
    const asBase: z.infer<typeof schemas.OpportunityBaseSchema> = parsed;
    expect(asBase.id).toBe(parsed.id);
    expect(parsed.funding).toBeUndefined();
    expect("funding" in JSON.parse(JSON.stringify(parsed))).toBe(false);
    expect(parsed.customFields?.legacyId).toEqual({
      name: "legacyId",
      fieldType: "integer",
      value: 42,
      description: "Legacy integer id",
    });
    expect(parsed.customFields?.extraNote).toEqual({
      name: "extraNote",
      fieldType: "string",
      value: "hi",
    });
    expect("schema" in JSON.parse(JSON.stringify(parsed)).customFields.extraNote).toBe(false);

    const parsedOmitted = Extended.parse({
      ...v05Opportunity,
      customFields: {
        legacyId: { name: "legacyId", fieldType: "integer", value: 42 },
      },
    });
    expect(parsedOmitted.customFields?.legacyId).toEqual({
      name: "legacyId",
      fieldType: "integer",
      value: 42,
      description: "Legacy integer id",
    });

    expect(() => z.toJSONSchema(Extended)).not.toThrow();
    expect(() => z.toJSONSchema(Extended, { io: "input" })).not.toThrow();

    const encoded = Extended.encode(parsed);
    expect(encoded.funding).toBeUndefined();
    expect("funding" in JSON.parse(JSON.stringify(encoded))).toBe(false);

    const constructed: z.output<typeof Extended> = {
      id: v05Opportunity.id,
      title: v05Opportunity.title,
      description: v05Opportunity.description,
      status: { value: "open" },
      createdAt: v05Opportunity.createdAt,
      lastModifiedAt: v05Opportunity.lastModifiedAt,
      customFields: {
        legacyId: { name: "legacyId", fieldType: "integer", value: 42 },
      },
    };
    const encodedDirect = Extended.safeEncode(constructed);
    expect(encodedDirect.success).toBe(true);
    if (encodedDirect.success) {
      expect(
        "description" in JSON.parse(JSON.stringify(encodedDirect.data)).customFields.legacyId
      ).toBe(false);
    }
    const encodedWithUndefinedDesc = Extended.safeEncode({
      ...constructed,
      customFields: {
        legacyId: { name: "legacyId", fieldType: "integer", value: 42, description: undefined },
      },
    });
    expect(encodedWithUndefinedDesc.success).toBe(true);
    if (encodedWithUndefinedDesc.success) {
      expect(
        "description" in
          JSON.parse(JSON.stringify(encodedWithUndefinedDesc.data)).customFields.legacyId
      ).toBe(false);
    }

    expect(
      Extended.safeParse({
        ...v05Opportunity,
        customFields: {
          legacyId: { name: "legacyId", fieldType: "integer", value: 42, schema: "not-a-url" },
        },
      }).success
    ).toBe(false);
    expect(
      Extended.safeParse({
        ...v05Opportunity,
        customFields: {
          extraNote: { name: "extraNote", fieldType: "string", value: "hi", schema: "not-a-url" },
        },
      }).success
    ).toBe(false);

    const cleared = Extended.parse({ ...v05Opportunity, customFields: null });
    expect(cleared.customFields).toBeUndefined();
    expect("customFields" in JSON.parse(JSON.stringify(cleared))).toBe(false);
  });
});

describe("version module relationships", () => {
  it("each version module exposes its own VERSION tag", () => {
    expect(V03.VERSION).toBe("0.3.0");
    expect(V04.VERSION).toBe("0.4.0");
    expect(V05.VERSION).toBe("0.5.0");
    expect(V06.VERSION).toBe("0.6.0");
  });

  it("awards appear starting in v0.4 and version discovery starts in v0.6", () => {
    expect("AwardBaseSchema" in V03).toBe(false);
    expect("AwardBaseSchema" in V04).toBe(true);
    expect("VersionDiscoverySchema" in V05).toBe(false);
    expect("VersionDiscoverySchema" in V06).toBe(true);
  });
});

// ############################################################################
// Compile-time types
// ############################################################################

describe("experimental types", () => {
  it("v0.3 and v0.4 omit v0.5 fields and use string dates", () => {
    expectTypeOf<V03.OpportunityBase>().not.toHaveProperty("funders");
    expectTypeOf<V03.OpportunityBase>().not.toHaveProperty("identifiers");
    expectTypeOf<V04.OpportunityBase>().not.toHaveProperty("funders");
    expectTypeOf<V04.OpportunityBase>().not.toHaveProperty("identifiers");
    expectTypeOf<V04.OpportunityDetails>().not.toHaveProperty("awards");
    expectTypeOf<V04.OppRef>().not.toHaveProperty("identifiers");
    expectTypeOf<V04.OpportunityBase["createdAt"]>().toEqualTypeOf<string>();
    expectTypeOf<V04.IsoDate>().toEqualTypeOf<string>();
    expectTypeOf<V04.IsoTime>().toEqualTypeOf<string>();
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
    const minimalOutput: V04Custom = {
      id: v04Opportunity.id,
      title: v04Opportunity.title,
      description: v04Opportunity.description,
      status: { value: "open" },
      createdAt: v04Opportunity.createdAt,
      lastModifiedAt: v04Opportunity.lastModifiedAt,
    };
    expect(minimalOutput.customFields).toBeUndefined();
    const nullCustomFieldsInput: z.input<typeof V04Schema> = {
      ...minimalOutput,
      customFields: null,
    };
    expect(V04Schema.parse(nullCustomFieldsInput).customFields).toBeUndefined();
    expect(V04Schema.shape.customFields.def.type).toBe("pipe");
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

  it("validates parsed OppRef output when OppRef is in the published OpenAPI spec", () => {
    if (!(MODEL("OppRef") in spec.components.schemas)) return;
    const validate = validatorFor(strict, id, "OppRef");
    const input =
      schemas === V03 || schemas === V04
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

  it("declares the spec's properties (excluding competitions per Core's sdkgen.tsp)", () => {
    if (MODEL("OppRef") in spec.components.schemas) {
      expect(zodProperties(schemas.OppRefSchema)).toEqual(
        declaredProperties(spec, MODEL("OppRef"))
      );
    }
    expect(zodProperties(schemas.OpportunityBaseSchema)).toEqual(
      declaredProperties(spec, MODEL("OpportunityBase"))
    );
    expect(zodProperties(schemas.OpportunityDetailsSchema)).toEqual(
      declaredProperties(spec, MODEL("OpportunityDetails")).filter(p => p !== "competitions")
    );
  });

  it("requires exactly the spec's required properties", () => {
    const names = (["OppRef", "OpportunityBase"] as const).filter(
      name => MODEL(name) in spec.components.schemas
    );
    for (const name of names) {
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

describe("unversioned schemas stay independent of experimental generated v0.6.0", () => {
  it("preserves Date instances and distinct schema reference on default exports", () => {
    expect(UnversionedOpportunityBaseSchema).not.toBe(V06.OpportunityBaseSchema);
    const parsed = UnversionedOpportunityBaseSchema.parse({
      ...v05Opportunity,
      lastModifiedAt: "2025-01-02T07:00:00Z",
    });
    expect(parsed.createdAt).toBeInstanceOf(Date);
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
