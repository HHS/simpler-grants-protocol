import { describe, it, expect } from "vitest";
import { expectZodMatchesJsonSchema } from "../../helper.js";
import {
  UpcomingDefaultSchema,
  VersionRetirementSchema,
  OperationVersionsSchema,
  VersionDiscoverySchema,
} from "@/schemas";
import type { BoundaryCase } from "../../utils/fuzz-test.js";

// ############################################################################
// UpcomingDefault schema
// ############################################################################

describe("UpcomingDefault Schema", () => {
  const jsonSchemaId = "UpcomingDefault.yaml";

  it("should parse the date to a Date and keep undeclared fields", () => {
    const parsed = UpcomingDefaultSchema.parse({
      version: "0.5.0",
      date: "2027-03-01T00:00:00Z",
      note: "extra",
    });
    expect(parsed.version).toBe("0.5.0");
    expect(parsed.date).toBeInstanceOf(Date);
    expect(parsed.note).toBe("extra");
  });

  it("should reject a bad version or datetime", () => {
    expect(() =>
      UpcomingDefaultSchema.parse({ version: "v0.5.0", date: "2027-03-01T00:00:00Z" })
    ).toThrow();
    expect(() => UpcomingDefaultSchema.parse({ version: "0.5.0", date: "not-a-date" })).toThrow();
  });

  it("should accept every RFC 3339 form and keep the instant", () => {
    const instant = new Date("2027-03-01T00:00:00Z");
    for (const date of [
      "2027-03-01T00:00:00+00:00",
      "2027-03-01T05:00:00+05:00",
      "2027-03-01t00:00:00z",
      "2027-03-01 00:00:00Z",
    ]) {
      expect(UpcomingDefaultSchema.parse({ version: "0.5.0", date }).date).toEqual(instant);
    }
  });

  it("should match UpcomingDefault.yaml", async () => {
    const cases: BoundaryCase[] = [
      { label: "valid", value: { version: "0.5.0", date: "2027-03-01T00:00:00Z" } },
      {
        label: "undeclared key is accepted",
        value: { version: "0.5.0", date: "2027-03-01T00:00:00Z", extra: true },
      },
      { label: "missing version is rejected", value: { date: "2027-03-01T00:00:00Z" } },
      { label: "missing date is rejected", value: { version: "0.5.0" } },
      {
        label: "malformed version is rejected",
        value: { version: "0.05.0", date: "2027-03-01T00:00:00Z" },
      },
      { label: "bad datetime is rejected", value: { version: "0.5.0", date: "2027-03-01" } },
      {
        label: "zero offset is accepted",
        value: { version: "0.5.0", date: "2027-03-01T00:00:00+00:00" },
      },
      {
        label: "non-zero offset is accepted",
        value: { version: "0.5.0", date: "2027-03-01T00:00:00.123-04:30" },
      },
      {
        label: "lowercase designators are accepted",
        value: { version: "0.5.0", date: "2027-03-01t00:00:00z" },
      },
      {
        label: "space separator is accepted",
        value: { version: "0.5.0", date: "2027-03-01 00:00:00Z" },
      },
      {
        label: "datetime without an offset is rejected",
        value: { version: "0.5.0", date: "2027-03-01T00:00:00" },
      },
    ];
    await expectZodMatchesJsonSchema(UpcomingDefaultSchema, jsonSchemaId, cases, 0, true);
  });
});

// ############################################################################
// VersionRetirement schema
// ############################################################################

describe("VersionRetirement Schema", () => {
  const jsonSchemaId = "VersionRetirement.yaml";

  it("should accept an entry without sunset and keep undeclared fields", () => {
    const parsed = VersionRetirementSchema.parse({
      deprecation: "2026-12-01T00:00:00Z",
      note: "extra",
    });
    expect(parsed.deprecation).toBeInstanceOf(Date);
    expect(parsed.sunset).toBeUndefined();
    expect(parsed.note).toBe("extra");
  });

  it("should match VersionRetirement.yaml", async () => {
    const cases: BoundaryCase[] = [
      { label: "deprecation only is accepted", value: { deprecation: "2026-12-01T00:00:00Z" } },
      {
        label: "deprecation and sunset is accepted",
        value: { deprecation: "2026-12-01T00:00:00Z", sunset: "2027-06-01T00:00:00Z" },
      },
      {
        label: "undeclared key is accepted",
        value: { deprecation: "2026-12-01T00:00:00Z", extra: 1 },
      },
      { label: "missing deprecation is rejected", value: { sunset: "2027-06-01T00:00:00Z" } },
      { label: "bad deprecation is rejected", value: { deprecation: "yesterday" } },
      {
        label: "bad sunset is rejected",
        value: { deprecation: "2026-12-01T00:00:00Z", sunset: "soon" },
      },
      {
        label: "offset datetimes are accepted",
        value: { deprecation: "2026-12-01T00:00:00+00:00", sunset: "2027-06-01T02:00:00+02:00" },
      },
    ];
    await expectZodMatchesJsonSchema(VersionRetirementSchema, jsonSchemaId, cases, 0, true);
  });
});

// ############################################################################
// OperationVersions schema
// ############################################################################

describe("OperationVersions Schema", () => {
  const jsonSchemaId = "OperationVersions.yaml";

  it("should keep undeclared fields and reject empty versions", () => {
    const parsed = OperationVersionsSchema.parse({
      versions: ["0.4.0", "0.5.0"],
      defaultVersion: "0.4.0",
      note: "extra",
    });
    expect(parsed.note).toBe("extra");
    expect(() =>
      OperationVersionsSchema.parse({ versions: [], defaultVersion: "0.4.0" })
    ).toThrow();
  });

  it("should match OperationVersions.yaml", async () => {
    const cases: BoundaryCase[] = [
      { label: "valid", value: { versions: ["0.4.0"], defaultVersion: "0.4.0" } },
      {
        label: "undeclared key is accepted",
        value: { versions: ["0.4.0"], defaultVersion: "0.4.0", extra: true },
      },
      { label: "empty versions is rejected", value: { versions: [], defaultVersion: "0.4.0" } },
      { label: "missing versions is rejected", value: { defaultVersion: "0.4.0" } },
      { label: "missing defaultVersion is rejected", value: { versions: ["0.4.0"] } },
      {
        label: "malformed version in list is rejected",
        value: { versions: ["v0.4.0"], defaultVersion: "0.4.0" },
      },
      {
        label: "malformed defaultVersion is rejected",
        value: { versions: ["0.4.0"], defaultVersion: "0.4" },
      },
      {
        label: "non-version deprecated key is rejected",
        value: {
          versions: ["0.4.0"],
          defaultVersion: "0.4.0",
          deprecated: { "v0.3.0": { deprecation: "2026-12-01T00:00:00Z" } },
        },
      },
    ];
    await expectZodMatchesJsonSchema(OperationVersionsSchema, jsonSchemaId, cases, 0, true);
  });
});

// ############################################################################
// VersionDiscovery schema
// ############################################################################

describe("VersionDiscovery Schema", () => {
  const jsonSchemaId = "VersionDiscovery.yaml";

  const perOperationExample = {
    versions: ["0.4.0"],
    defaultVersion: "0.4.0",
    operations: {
      "GET /common-grants/forms": { versions: ["0.5.0"], defaultVersion: "0.5.0" },
      "GET /common-grants/forms/{formId}": {
        versions: ["0.4.0", "0.5.0"],
        defaultVersion: "0.4.0",
      },
    },
  };

  const lifecycleExample = {
    versions: ["0.3.0", "0.4.0", "0.5.0"],
    defaultVersion: "0.4.0",
    upcomingDefault: { version: "0.5.0", date: "2027-03-01T00:00:00Z" },
    deprecated: {
      "0.3.0": { deprecation: "2026-12-01T00:00:00Z", sunset: "2027-06-01T00:00:00Z" },
    },
  };

  it("should parse the per-operation core example", () => {
    expect(VersionDiscoverySchema.parse(perOperationExample)).toEqual(perOperationExample);
  });

  it("should parse the lifecycle core example with Date fields", () => {
    const parsed = VersionDiscoverySchema.parse(lifecycleExample);
    expect(parsed.upcomingDefault?.date).toEqual(new Date("2027-03-01T00:00:00Z"));
    expect(parsed.deprecated?.["0.3.0"].deprecation).toEqual(new Date("2026-12-01T00:00:00Z"));
    expect(parsed.deprecated?.["0.3.0"].sunset).toEqual(new Date("2027-06-01T00:00:00Z"));
  });

  it("should accept a deprecated version with no sunset", () => {
    const parsed = VersionDiscoverySchema.parse({
      versions: ["0.3.0", "0.4.0"],
      defaultVersion: "0.4.0",
      deprecated: { "0.3.0": { deprecation: "2026-12-01T00:00:00Z" } },
    });
    expect(parsed.deprecated?.["0.3.0"].sunset).toBeUndefined();
  });

  it("should keep undeclared fields at every level", () => {
    const parsed = VersionDiscoverySchema.parse({
      versions: ["0.3.0", "0.4.0"],
      defaultVersion: "0.4.0",
      topExtra: "a",
      upcomingDefault: { version: "0.4.0", date: "2027-03-01T00:00:00Z", upcomingExtra: "b" },
      deprecated: {
        "0.3.0": { deprecation: "2026-12-01T00:00:00Z", retirementExtra: "c" },
      },
      operations: {
        "GET /x": { versions: ["0.4.0"], defaultVersion: "0.4.0", operationExtra: "d" },
      },
    });
    expect(parsed.topExtra).toBe("a");
    expect(parsed.upcomingDefault?.upcomingExtra).toBe("b");
    expect(parsed.deprecated?.["0.3.0"].retirementExtra).toBe("c");
    expect(parsed.operations?.["GET /x"].operationExtra).toBe("d");
  });

  it("should reject a deprecated key that is not a protocol version", () => {
    for (const key of ["v0.3.0", "0.03.0", "0.3"]) {
      expect(() =>
        VersionDiscoverySchema.parse({
          versions: ["0.4.0"],
          defaultVersion: "0.4.0",
          deprecated: { [key]: { deprecation: "2026-12-01T00:00:00Z" } },
        })
      ).toThrow();
    }
  });

  it("should reject empty versions", () => {
    expect(() => VersionDiscoverySchema.parse({ versions: [], defaultVersion: "0.4.0" })).toThrow();
  });

  it("should match VersionDiscovery.yaml", async () => {
    const base = { versions: ["0.4.0"], defaultVersion: "0.4.0" };
    const retirement = { deprecation: "2026-12-01T00:00:00Z" };
    const cases: BoundaryCase[] = [
      { label: "per-operation example is accepted", value: perOperationExample },
      { label: "lifecycle example is accepted", value: lifecycleExample },
      { label: "undeclared top-level key is accepted", value: { ...base, extra: true } },
      {
        label: "undeclared key in upcomingDefault is accepted",
        value: {
          ...base,
          upcomingDefault: { version: "0.5.0", date: "2027-03-01T00:00:00Z", extra: true },
        },
      },
      {
        label: "undeclared key in a retirement is accepted",
        value: { ...base, deprecated: { "0.3.0": { ...retirement, extra: true } } },
      },
      {
        label: "undeclared key in an operation is accepted",
        value: { ...base, operations: { "GET /x": { ...base, extra: true } } },
      },
      {
        label: "deprecated entry without sunset is accepted",
        value: { ...base, deprecated: { "0.3.0": retirement } },
      },
      {
        label: "v-prefixed deprecated key is rejected",
        value: { ...base, deprecated: { "v0.3.0": retirement } },
      },
      {
        label: "leading-zero deprecated key is rejected",
        value: { ...base, deprecated: { "0.03.0": retirement } },
      },
      {
        label: "two-segment deprecated key is rejected",
        value: { ...base, deprecated: { "0.3": retirement } },
      },
      { label: "empty versions is rejected", value: { versions: [], defaultVersion: "0.4.0" } },
      { label: "missing versions is rejected", value: { defaultVersion: "0.4.0" } },
      { label: "missing defaultVersion is rejected", value: { versions: ["0.4.0"] } },
      { label: "malformed version is rejected", value: { ...base, versions: ["0.4"] } },
      {
        label: "bad datetime in upcomingDefault is rejected",
        value: { ...base, upcomingDefault: { version: "0.5.0", date: "March" } },
      },
      {
        label: "bad datetime in a retirement is rejected",
        value: { ...base, deprecated: { "0.3.0": { deprecation: "later" } } },
      },
      {
        label: "operation with empty versions is rejected",
        value: { ...base, operations: { "GET /x": { versions: [], defaultVersion: "0.4.0" } } },
      },
      {
        label: "non-version deprecated key in an operation is rejected",
        value: {
          ...base,
          operations: { "GET /x": { ...base, deprecated: { "0.3": retirement } } },
        },
      },
      {
        label: "version deprecated key in an operation is accepted",
        value: {
          ...base,
          operations: { "GET /x": { ...base, deprecated: { "0.3.0": retirement } } },
        },
      },
    ];
    await expectZodMatchesJsonSchema(VersionDiscoverySchema, jsonSchemaId, cases, 0, true);
  });
});
