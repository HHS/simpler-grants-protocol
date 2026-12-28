import { describe, it, expect, expectTypeOf, beforeAll, afterEach, afterAll, vi } from "vitest";
import { z } from "zod";
import { definePlugin, TransformError } from "@/extensions";
import type { Plugin, TransformResult } from "@/extensions";
import {
  defineMigration,
  resolveReference,
  type CompiledMigrationSchemas,
  type MigrationContext,
  type MigrationObjectInput,
  type MigrationPluginInput,
} from "@/migrations";
import type { OppRef } from "@/types";
import { getUnparsedTransform } from "@/migrations/wrap-step";
import { http, HttpResponse, setupServer } from "../utils/mock-fetch.js";

// ############################################################################
// Test helpers
// ############################################################################

const OrgV4 = z.object({ id: z.string(), ein: z.string().optional() });
const OrgV5 = z.object({
  id: z.string(),
  identifiers: z.record(z.string(), z.object({ id: z.string() })).optional(),
});

type OrgV4Type = z.infer<typeof OrgV4>;
type OrgV5Type = z.infer<typeof OrgV5>;

const upgradeOrg = (org: OrgV4Type): TransformResult<unknown> => ({
  result: {
    id: org.id,
    ...(org.ein ? { identifiers: { "org:us:ein": { id: org.ein } } } : {}),
  },
  errors: [],
});

const downgradeOrg = (org: OrgV5Type): TransformResult<unknown> => ({
  result: { id: org.id, ein: org.identifiers?.["org:us:ein"]?.id },
  errors: [],
});

/** Builds a 0.4.0 -> 0.5.0 step with one Organization object and overridable author fns. */
function orgStep(
  overrides: {
    fromSchema?: z.ZodType;
    toSchema?: z.ZodType;
    upgrade?: MigrationObjectInput["upgrade"];
    downgrade?: MigrationObjectInput["downgrade"];
  } = {}
) {
  return defineMigration({
    from: "0.4.0",
    to: "0.5.0",
    schemas: {
      Organization: {
        fromSchema: OrgV4,
        toSchema: OrgV5,
        upgrade: upgradeOrg,
        downgrade: downgradeOrg,
        ...overrides,
      },
    },
  });
}

const server = setupServer();

// ############################################################################
// defineMigration tests
// ############################################################################

describe("defineMigration", () => {
  describe("result shape", () => {
    it("binds from, to, and protocolVersion", () => {
      const migration = orgStep();

      expect(migration.from).toBe("0.4.0");
      expect(migration.to).toBe("0.5.0");
      expect(migration.protocolVersion).toBe("0.5.0");
      expect(migration.meta.migratesFrom).toBe("0.4.0");
      expect(migration.meta.protocolVersion).toBe("0.5.0");
    });

    it("defaults meta name and sourceSystem and declares the transforms capability", () => {
      const migration = orgStep();

      expect(migration.meta.name).toBe("commongrants-migration-v0.4-v0.5");
      expect(migration.meta.sourceSystem).toBe("commongrants");
      expect(migration.meta.capabilities).toEqual(["transforms"]);
    });

    it("keeps caller meta and still sets capabilities, migratesFrom, and protocolVersion", () => {
      const migration = defineMigration({
        from: "0.4.0",
        to: "0.5.0",
        schemas: {},
        meta: { name: "my-step", sourceSystem: "my-system", version: "1.2.3" },
      });

      expect(migration.meta.name).toBe("my-step");
      expect(migration.meta.sourceSystem).toBe("my-system");
      expect(migration.meta.version).toBe("1.2.3");
      expect(migration.meta.capabilities).toEqual(["transforms"]);
      expect(migration.meta.migratesFrom).toBe("0.4.0");
      expect(migration.meta.protocolVersion).toBe("0.5.0");
    });

    it("merges partial meta over the defaults", () => {
      const migration = defineMigration({
        from: "0.4.0",
        to: "0.5.0",
        schemas: {},
        meta: { name: "my-step" },
      });

      expect(migration.meta.name).toBe("my-step");
      expect(migration.meta.sourceSystem).toBe("commongrants");
    });

    it("rejects meta fields that defineMigration sets (compile-time)", () => {
      // Compile-time only: the guarded block never executes.
      if (false as boolean) {
        // @ts-expect-error: capabilities is always ["transforms"]
        defineMigration({ from: "0.4.0", to: "0.5.0", schemas: {}, meta: { capabilities: [] } });
        defineMigration({
          from: "0.4.0",
          to: "0.5.0",
          schemas: {},
          // @ts-expect-error: protocolVersion is always `to`
          meta: { protocolVersion: "0.6.0" },
        });
      }
      expect(true).toBe(true);
    });

    it("compiles each declared object into a plugin entry", () => {
      const migration = orgStep();
      const org = migration.schemas.Organization;

      expect(org.sourceSchema).toBe(OrgV4);
      expect(org.commonSchema).toBe(OrgV5);
      expect(org.toCommon({ id: "o1", ein: "12-345" }).result).toEqual({
        id: "o1",
        identifiers: { "org:us:ein": { id: "12-345" } },
      });
      expect(
        org.fromCommon({ id: "o1", identifiers: { "org:us:ein": { id: "12-345" } } }).result
      ).toEqual({ id: "o1", ein: "12-345" });
    });

    it("includes the default schema-only entries", () => {
      const migration = orgStep();

      expect(migration.schemas.Opportunity.commonSchema).toBeDefined();
      expect(migration.schemas.AwdRecipientIndividual.commonSchema).toBeDefined();
    });
  });

  describe("types", () => {
    it("is assignable to a Plugin and types transforms from the schemas", () => {
      const schemasInput = {
        Organization: {
          fromSchema: OrgV4,
          toSchema: OrgV5,
          upgrade: upgradeOrg,
          downgrade: downgradeOrg,
        },
      };
      const migration = defineMigration({ from: "0.4.0", to: "0.5.0", schemas: schemasInput });

      const asPlugin: Plugin<MigrationPluginInput<CompiledMigrationSchemas<typeof schemasInput>>> =
        migration;
      expect(asPlugin).toBe(migration);

      expectTypeOf(migration.schemas.Organization.toCommon).parameter(0).toEqualTypeOf<OrgV4Type>();
      expectTypeOf(migration.schemas.Organization.toCommon).returns.toEqualTypeOf<
        TransformResult<OrgV5Type>
      >();
    });

    it("keeps ADR 0022 definePlugin transforms to one argument", () => {
      const plugin = definePlugin({
        schemas: {
          Organization: {
            sourceSchema: OrgV4,
            commonSchema: OrgV5,
            toCommon: upgradeOrg,
            fromCommon: downgradeOrg,
          },
        },
      });

      expectTypeOf(plugin.schemas.Organization.toCommon).parameters.toEqualTypeOf<[OrgV4Type]>();
    });
  });

  describe("getClient", () => {
    beforeAll(() => server.listen());
    afterEach(() => server.resetHandlers());
    afterAll(() => server.close());

    const capture = () => {
      const seen: { version: string | null } = { version: null };
      server.use(
        http.get("/common-grants/opportunities", ({ request }) => {
          seen.version = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );
      return seen;
    };

    it("sends the to version as CG-Version", async () => {
      const seen = capture();

      const client = orgStep().getClient({ baseUrl: "https://api.example.org" });
      await client.get("/common-grants/opportunities");

      expect(seen.version).toBe("0.5.0");
    });

    it("lets an explicit version override the to version", async () => {
      const seen = capture();

      const client = orgStep().getClient({ baseUrl: "https://api.example.org", version: "0.4.0" });
      await client.get("/common-grants/opportunities");

      expect(seen.version).toBe("0.4.0");
    });
  });

  describe("transform wrapper", () => {
    it("reports source parse failures without a code and continues with the raw input", () => {
      let received: unknown;
      const migration = orgStep({
        upgrade: record => {
          received = record;
          return { result: { id: "o1" }, errors: [] };
        },
      });
      const raw = { id: 7 } as unknown as OrgV4Type;

      const { errors } = migration.schemas.Organization.toCommon(raw);

      expect(received).toBe(raw);
      expect(errors).toHaveLength(1);
      expect(errors[0]).toBeInstanceOf(TransformError);
      expect(errors[0].code).toBeUndefined();
      expect(errors[0].path).toBe("id");
    });

    it("passes the context to the author function by reference", () => {
      let received: MigrationContext | undefined;
      const migration = orgStep({
        upgrade: (_record, context) => {
          received = context;
          return { result: { id: "o1" }, errors: [] };
        },
      });
      const context: MigrationContext = { resolvers: {} };

      migration.schemas.Organization.toCommon({ id: "o1" }, context);

      expect(received).toBe(context);
    });

    it("returns a TransformError with the cause when the author function throws", () => {
      const boom = new Error("boom");
      const migration = orgStep({
        upgrade: () => {
          throw boom;
        },
      });

      const input = { id: "o1" };
      const { result, errors } = migration.schemas.Organization.toCommon(input);

      expect(result).toEqual(input);
      expect(errors).toHaveLength(1);
      expect(errors[0]).toBeInstanceOf(TransformError);
      expect(errors[0].code).toBeUndefined();
      expect(errors[0].cause).toBe(boom);
    });

    it("never throws on the downgrade side when the author function throws", () => {
      const boom = new Error("boom");
      const migration = orgStep({
        downgrade: () => {
          throw boom;
        },
      });

      const { errors } = migration.schemas.Organization.fromCommon({ id: "o1" });

      expect(errors).toHaveLength(1);
      expect(errors[0].cause).toBe(boom);
    });

    it("formats validation error paths in the ADR 0034 format", () => {
      const migration = orgStep({
        upgrade: () => ({
          result: { id: "o1", identifiers: { "org:us:ein": { id: 1 } } },
          errors: [],
        }),
      });

      const { errors } = migration.schemas.Organization.toCommon({ id: "o1" });

      expect(errors).toHaveLength(1);
      expect(errors[0].code).toBeUndefined();
      expect(errors[0].path).toBe('identifiers["org:us:ein"].id');
    });

    it("validates the output even when the author reported errors", () => {
      const reported = new TransformError("dropped", { code: "migration.dropped", path: "ein" });
      const migration = orgStep({
        upgrade: () => ({ result: { id: 1 }, errors: [reported] }),
      });

      const { errors } = migration.schemas.Organization.toCommon({ id: "o1" });

      expect(errors).toHaveLength(2);
      expect(errors[0]).toBe(reported);
      expect(errors[1].path).toBe("id");
    });

    it.each([
      ["a.b", "a.b"],
      ["a.b", "a.b.c"],
      ["a.b", 'a.b["k"]'],
      ["a.b", "a.b[0]"],
    ])("suppresses validation failures at or below the reported path %s (%s)", (_, failing) => {
      const failingSchemas: Record<string, z.ZodType> = {
        "a.b": z.string(),
        "a.b.c": z.object({ c: z.string() }),
        'a.b["k"]': z.object({ k: z.string() }),
        "a.b[0]": z.array(z.string()),
      };
      const schema = z.object({ a: z.object({ b: failingSchemas[failing] }) });
      const outputs: Record<string, unknown> = {
        "a.b": 1,
        "a.b.c": { c: 1 },
        'a.b["k"]': { k: 1 },
        "a.b[0]": [1],
      };
      const reported = new TransformError("unresolved", {
        code: "migration.unresolved",
        path: "a.b",
      });
      const migration = orgStep({
        toSchema: schema,
        upgrade: () => ({ result: { a: { b: outputs[failing] } }, errors: [reported] }),
      });

      const { errors } = migration.schemas.Organization.toCommon({ id: "o1" });

      expect(errors).toEqual([reported]);
    });

    it.each(["migration.dropped", "migration.narrowed"] as const)(
      "keeps a validation failure at a path reported as %s",
      code => {
        const reported = new TransformError("lost", { code, path: "id", sourceValue: "o1" });
        const migration = orgStep({
          upgrade: () => ({ result: { id: 1 }, errors: [reported] }),
        });

        const { errors } = migration.schemas.Organization.toCommon({ id: "o1" });

        expect(errors).toHaveLength(2);
        expect(errors[0]).toBe(reported);
        expect(errors[1].path).toBe("id");
        expect(errors[1].code).toBeUndefined();
      }
    );

    it("does not suppress a failure on a sibling path that shares a prefix (a.bc)", () => {
      const reported = new TransformError("unresolved", {
        code: "migration.unresolved",
        path: "a.b",
      });
      const migration = orgStep({
        toSchema: z.object({ a: z.object({ b: z.string(), bc: z.string() }) }),
        upgrade: () => ({ result: { a: { b: "x", bc: 1 } }, errors: [reported] }),
      });

      const { errors } = migration.schemas.Organization.toCommon({ id: "o1" });

      expect(errors).toHaveLength(2);
      expect(errors[1].path).toBe("a.bc");
    });

    it("returns the parsed value on success, stripping unknown keys", () => {
      const migration = orgStep({
        upgrade: () => ({ result: { id: "o1", extra: "x" }, errors: [] }),
      });

      const { result, errors } = migration.schemas.Organization.toCommon({ id: "o1" });

      expect(errors).toEqual([]);
      expect(result).toEqual({ id: "o1" });
    });

    it("returns the author's raw output on failure, with nothing stripped", () => {
      const migration = orgStep({
        upgrade: () => ({ result: { id: 1, extra: "x" }, errors: [] }),
      });

      const { result, errors } = migration.schemas.Organization.toCommon({ id: "o1" });

      expect(errors).toHaveLength(1);
      expect(result).toEqual({ id: 1, extra: "x" });
    });

    it("wraps fromCommon symmetrically, parsing with the toSchema and validating with the fromSchema", () => {
      const migration = orgStep({
        downgrade: () => ({ result: { id: "o1", ein: 5 }, errors: [] }),
      });

      const { errors } = migration.schemas.Organization.fromCommon({ id: "o1" });

      expect(errors).toHaveLength(1);
      expect(errors[0].path).toBe("ein");
    });
  });
});

// ############################################################################
// getUnparsedTransform tests
// ############################################################################

describe("getUnparsedTransform", () => {
  it("returns a variant of each step transform that skips the input parse", () => {
    const fromSchema = z.object({ id: z.string() });
    const migration = orgStep({
      fromSchema,
      toSchema: z.object({ id: z.string() }),
      upgrade: (record: { id: string }) => ({ result: record, errors: [] }),
    });
    const parse = vi.spyOn(fromSchema, "safeParse");

    const unparsed = getUnparsedTransform(migration.schemas.Organization.toCommon)!;
    const { errors } = unparsed({ id: "o1" });

    expect(errors).toEqual([]);
    expect(parse).not.toHaveBeenCalled();
    expect(getUnparsedTransform(migration.schemas.Organization.fromCommon)).toBeTypeOf("function");
  });

  it("does not report input that would fail the source schema", () => {
    const migration = orgStep({
      fromSchema: z.object({ id: z.string() }),
      toSchema: z.object({ id: z.number() }),
      upgrade: (record: { id: number }) => ({ result: record, errors: [] }),
    });

    const unparsed = getUnparsedTransform(migration.schemas.Organization.toCommon)!;

    expect(unparsed({ id: 1 }).errors).toEqual([]);
  });

  it("returns undefined for a function not built by defineMigration", () => {
    expect(getUnparsedTransform(() => ({ result: null, errors: [] }))).toBeUndefined();
  });
});

// ############################################################################
// resolveReference tests
// ############################################################################

describe("resolveReference", () => {
  const oppRef: OppRef = { id: "573525f2-8e15-4405-83fb-e6523511d893", title: "STEM Grant" };

  it("returns the value when the resolver finds one", () => {
    const context: MigrationContext = { resolvers: { opportunity: () => oppRef } };

    const resolved = resolveReference(context, "opportunity", oppRef.id, "opportunity");

    expect(resolved).toEqual({ value: oppRef });
  });

  it("returns an unresolved error when the context is missing", () => {
    const resolved = resolveReference(undefined, "opportunity", oppRef.id, "opportunity.title");

    expect(resolved.value).toBeUndefined();
    expect(resolved.error).toBeInstanceOf(TransformError);
    expect(resolved.error?.code).toBe("migration.unresolved");
    expect(resolved.error?.path).toBe("opportunity.title");
  });

  it("returns an unresolved error when the resolver is missing", () => {
    const resolved = resolveReference({ resolvers: {} }, "opportunity", oppRef.id, "opportunity");

    expect(resolved.value).toBeUndefined();
    expect(resolved.error?.code).toBe("migration.unresolved");
  });

  it("returns an unresolved error when the resolver returns undefined", () => {
    const context: MigrationContext = { resolvers: { opportunity: () => undefined } };

    const resolved = resolveReference(context, "opportunity", oppRef.id, "opportunity");

    expect(resolved.value).toBeUndefined();
    expect(resolved.error?.code).toBe("migration.unresolved");
  });

  it("returns an unresolved error with the cause when the resolver throws", () => {
    const boom = new Error("lookup failed");
    const context: MigrationContext = {
      resolvers: {
        opportunity: () => {
          throw boom;
        },
      },
    };

    const resolved = resolveReference(context, "opportunity", oppRef.id, "opportunity");

    expect(resolved.value).toBeUndefined();
    expect(resolved.error?.code).toBe("migration.unresolved");
    expect(resolved.error?.path).toBe("opportunity");
    expect(resolved.error?.cause).toBe(boom);
  });

  it("yields exactly one unresolved error for a step that needs a missing opportunity title", () => {
    const CompV4 = z.object({ id: z.string(), opportunityId: z.string() });
    const CompV5 = z.object({
      id: z.string(),
      opportunity: z.object({ id: z.string(), title: z.string() }),
    });
    const migration = defineMigration({
      from: "0.4.0",
      to: "0.5.0",
      schemas: {
        Competition: {
          fromSchema: CompV4,
          toSchema: CompV5,
          upgrade: (record: z.infer<typeof CompV4>, context?: MigrationContext) => {
            const ref = resolveReference(
              context,
              "opportunity",
              record.opportunityId,
              "opportunity.title"
            );
            return {
              result: {
                id: record.id,
                opportunity: { id: record.opportunityId, title: ref.value?.title },
              },
              errors: ref.error ? [ref.error] : [],
            };
          },
          downgrade: (record: z.infer<typeof CompV5>) => ({
            result: { id: record.id, opportunityId: record.opportunity.id },
            errors: [],
          }),
        },
      },
    });

    const { errors } = migration.schemas.Competition.toCommon({ id: "c1", opportunityId: "o1" });

    expect(errors).toHaveLength(1);
    expect(errors[0].code).toBe("migration.unresolved");
    expect(errors[0].path).toBe("opportunity.title");
  });
});
