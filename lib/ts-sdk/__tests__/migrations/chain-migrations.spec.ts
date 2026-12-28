import { describe, it, expect, expectTypeOf, vi } from "vitest";
import { z } from "zod";
import { TransformError } from "@/extensions";
import type { TransformResult } from "@/extensions";
import {
  chainMigrations,
  defineMigration,
  MigrationChainError,
  type Migration,
  type MigrationCode,
  type MigrationContext,
  type MigrationObjectInput,
  type ProtocolVersion,
} from "@/migrations";

// ############################################################################
// Test helpers
// ############################################################################

const Rec = z.object({ id: z.string() });

const passThrough = (record: { id: string }): TransformResult<unknown> => ({
  result: record,
  errors: [],
});

type ObjectOverrides = Partial<MigrationObjectInput>;

/** Builds a step whose declared objects default to identity transforms over `Rec`. */
function step(
  from: ProtocolVersion,
  to: ProtocolVersion,
  objects: Record<string, ObjectOverrides> = { Organization: {} }
): Migration {
  const schemas: Record<string, MigrationObjectInput> = {};
  for (const [name, overrides] of Object.entries(objects)) {
    schemas[name] = {
      fromSchema: Rec,
      toSchema: Rec,
      upgrade: passThrough,
      downgrade: passThrough,
      ...overrides,
    };
  }
  return defineMigration({ from, to, schemas });
}

/** Builds a step whose author fns log `label` and pass the record through. */
function loggingStep(
  log: string[],
  label: string,
  from: ProtocolVersion,
  to: ProtocolVersion,
  objectName = "Organization"
): Migration {
  return step(from, to, {
    [objectName]: {
      upgrade: record => {
        log.push(`up:${label}`);
        return passThrough(record);
      },
      downgrade: record => {
        log.push(`down:${label}`);
        return passThrough(record);
      },
    },
  });
}

const toCommonOf = (migration: Migration, name = "Organization") =>
  (
    migration.schemas as unknown as Record<
      string,
      { toCommon: (r: unknown, c?: unknown) => TransformResult<unknown> }
    >
  )[name].toCommon;

const fromCommonOf = (migration: Migration, name = "Organization") =>
  (
    migration.schemas as unknown as Record<
      string,
      { fromCommon: (r: unknown, c?: unknown) => TransformResult<unknown> }
    >
  )[name].fromCommon;

// ############################################################################
// chainMigrations tests
// ############################################################################

describe("chainMigrations", () => {
  describe("result shape", () => {
    it("binds from to the first step and to to the last step", () => {
      const chain = chainMigrations(step("0.3.0", "0.4.0"), step("0.4.0", "0.5.0"));

      expect(chain.from).toBe("0.3.0");
      expect(chain.to).toBe("0.5.0");
      expect(chain.protocolVersion).toBe("0.5.0");
      expect(chain.meta.migratesFrom).toBe("0.3.0");
      expect(chain.meta.protocolVersion).toBe("0.5.0");
    });

    it("names the chain after its version span and declares the transforms capability", () => {
      const chain = chainMigrations(step("0.3.0", "0.4.0"), step("0.4.0", "0.5.0"));

      expect(chain.meta.name).toBe("commongrants-migration-v0.3-v0.5");
      expect(chain.meta.capabilities).toEqual(["transforms"]);
    });

    it("declares entries only for objects at least one step declares", () => {
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", { Organization: {} }),
        step("0.4.0", "0.5.0", { Organization: {} })
      );
      const schemas = chain.schemas as unknown as Record<string, { toCommon?: unknown }>;

      expect(schemas.Organization.toCommon).toBeTypeOf("function");
      expect(schemas.Opportunity.toCommon).toBeUndefined();
      expect(schemas.AwdRecipientIndividual.toCommon).toBeUndefined();
    });

    it("uses the first declaring step's fromSchema and the last declaring step's toSchema", () => {
      const first = z.object({ id: z.string(), a: z.string().optional() });
      const middleOut = z.object({ id: z.string(), b: z.string().optional() });
      const last = z.object({ id: z.string(), c: z.string().optional() });
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", { Organization: { fromSchema: first, toSchema: middleOut } }),
        step("0.4.0", "0.5.0", { Organization: { fromSchema: middleOut, toSchema: last } })
      );
      const org = (
        chain.schemas as unknown as Record<string, { sourceSchema: unknown; commonSchema: unknown }>
      ).Organization;

      expect(org.sourceSchema).toBe(first);
      expect(org.commonSchema).toBe(last);
    });

    it("works for a single step and is still a Migration", () => {
      const only = step("0.4.0", "0.5.0");

      const chain = chainMigrations(only);

      expect(chain.from).toBe("0.4.0");
      expect(chain.to).toBe("0.5.0");
      expect(toCommonOf(chain)({ id: "o1" })).toEqual({ result: { id: "o1" }, errors: [] });
      expect(fromCommonOf(chain)({ id: "o1" })).toEqual({ result: { id: "o1" }, errors: [] });
    });
  });

  describe("transform order and context", () => {
    it("runs declaring steps in order on upgrade and in reverse on downgrade", () => {
      const log: string[] = [];
      const chain = chainMigrations(
        loggingStep(log, "a", "0.3.0", "0.4.0"),
        loggingStep(log, "b", "0.4.0", "0.5.0")
      );

      toCommonOf(chain)({ id: "o1" });
      expect(log).toEqual(["up:a", "up:b"]);

      log.length = 0;
      fromCommonOf(chain)({ id: "o1" });
      expect(log).toEqual(["down:b", "down:a"]);
    });

    it("passes the exact same context object to every step", () => {
      const upgradeA = vi.fn(passThrough);
      const upgradeB = vi.fn(passThrough);
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", { Organization: { upgrade: upgradeA } }),
        step("0.4.0", "0.5.0", { Organization: { upgrade: upgradeB } })
      );
      const context: MigrationContext = { resolvers: {} };

      toCommonOf(chain)({ id: "o1" }, context);

      expect((upgradeA.mock.calls[0] as unknown[])[1]).toBe(context);
      expect((upgradeB.mock.calls[0] as unknown[])[1]).toBe(context);
    });

    it("runs only the middle step for an object only the middle step declares", () => {
      const log: string[] = [];
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", {}),
        loggingStep(log, "b", "0.4.0", "0.5.0", "Competition"),
        step("0.5.0", "0.6.0", {})
      );

      toCommonOf(chain, "Competition")({ id: "c1" });
      fromCommonOf(chain, "Competition")({ id: "c1" });

      expect(log).toEqual(["up:b", "down:b"]);
    });

    it("runs only declaring steps when an object is declared by steps 1 and 3", () => {
      const log: string[] = [];
      const chain = chainMigrations(
        loggingStep(log, "a", "0.3.0", "0.4.0"),
        step("0.4.0", "0.5.0", {}),
        loggingStep(log, "c", "0.5.0", "0.6.0")
      );

      toCommonOf(chain)({ id: "o1" });
      expect(log).toEqual(["up:a", "up:c"]);

      log.length = 0;
      fromCommonOf(chain)({ id: "o1" });
      expect(log).toEqual(["down:c", "down:a"]);
    });
  });

  describe("validation and errors", () => {
    it("passes the raw output of a step that failed validation to the next step without re-parsing", () => {
      const nextFrom = z.object({ id: z.string() });
      const parse = vi.spyOn(nextFrom, "safeParse");
      const nextUpgrade = vi.fn((record: unknown) => ({
        result: { id: (record as { id: unknown }).id, n: "x" },
        errors: [],
      }));
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", {
          Organization: { upgrade: () => ({ result: { id: 1 }, errors: [] }) },
        }),
        step("0.4.0", "0.5.0", {
          Organization: {
            fromSchema: nextFrom,
            toSchema: z.object({ id: z.unknown(), n: z.number() }),
            upgrade: nextUpgrade,
          },
        })
      );

      const { errors } = toCommonOf(chain)({ id: "o1" });

      expect(nextUpgrade.mock.calls[0][0]).toEqual({ id: 1 });
      expect(parse).not.toHaveBeenCalled();
      expect(errors.map(e => e.path)).toEqual(["id", "n"]);
    });

    it("falls back to the parsing transform for a step not built by defineMigration", () => {
      const seen: unknown[] = [];
      const handWritten = step("0.4.0", "0.5.0");
      const schemas = handWritten.schemas as unknown as Record<string, { toCommon: unknown }>;
      schemas.Organization = {
        ...schemas.Organization,
        toCommon: (record: unknown) => {
          seen.push(record);
          return { result: record, errors: [] };
        },
      };
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", {
          Organization: { upgrade: () => ({ result: { id: 1 }, errors: [] }) },
        }),
        handWritten
      );

      const { result, errors } = toCommonOf(chain)({ id: "o1" });

      expect(seen).toEqual([{ id: 1 }]);
      expect(result).toEqual({ id: 1 });
      expect(errors.map(e => e.path)).toEqual(["id"]);
    });

    it("still parses the input in the first declaring step and reports code-less errors", () => {
      const chain = chainMigrations(step("0.3.0", "0.4.0"), step("0.4.0", "0.5.0"));

      const { errors } = toCommonOf(chain)({ id: 7 });

      expect(errors).toHaveLength(1);
      expect(errors[0]).toBeInstanceOf(TransformError);
      expect(errors[0].code).toBeUndefined();
      expect(errors[0].path).toBe("id");
    });

    describe("suppression across steps", () => {
      const Next = z.object({ id: z.string(), x: z.object({ y: z.string() }), xy: z.string() });
      const reportAtX = (code: MigrationCode) =>
        step("0.3.0", "0.4.0", {
          Organization: {
            toSchema: z.object({ id: z.string(), x: z.object({}) }),
            upgrade: (record: { id: string }) => ({
              result: { id: record.id, x: {} },
              errors: [new TransformError(code, { code, path: "x" })],
            }),
          },
        });
      const validateNext = (from: ProtocolVersion, to: ProtocolVersion) =>
        step(from, to, {
          Organization: { fromSchema: z.object({ id: z.string() }).loose(), toSchema: Next },
        });

      it("leaves out a later failure below a path an earlier step left unresolved, but not a sibling", () => {
        const chain = chainMigrations(
          reportAtX("migration.unresolved"),
          validateNext("0.4.0", "0.5.0")
        );

        const { errors } = toCommonOf(chain)({ id: "o1" });

        expect(errors.map(e => [e.code, e.path])).toEqual([
          ["migration.unresolved", "x"],
          [undefined, "xy"],
        ]);
      });

      it.each(["migration.dropped", "migration.narrowed"] as const)(
        "keeps a later failure below a path an earlier step reported as %s",
        code => {
          const chain = chainMigrations(reportAtX(code), validateNext("0.4.0", "0.5.0"));

          const { errors } = toCommonOf(chain)({ id: "o1" });

          expect(errors.map(e => e.path)).toEqual(["x", "x.y", "xy"]);
        }
      );

      it("carries earlier errors into a nested chain", () => {
        const chain = chainMigrations(
          reportAtX("migration.unresolved"),
          chainMigrations(validateNext("0.4.0", "0.5.0"), step("0.5.0", "0.6.0"))
        );

        const { errors } = toCommonOf(chain)({ id: "o1" });

        expect(errors.map(e => e.path)).toEqual(["x", "xy"]);
      });
    });

    it("concatenates errors in step order with unprefixed paths", () => {
      const dropped = new TransformError("dropped", {
        code: "migration.dropped",
        path: "identifiers",
      });
      const narrowed = new TransformError("narrowed", { code: "migration.narrowed", path: "name" });
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", {
          Organization: { upgrade: record => ({ result: record, errors: [dropped] }) },
        }),
        step("0.4.0", "0.5.0", {
          Organization: { upgrade: record => ({ result: record, errors: [narrowed] }) },
        })
      );

      const { errors } = toCommonOf(chain)({ id: "o1" });

      expect(errors).toHaveLength(2);
      expect(errors[0]).toBe(dropped);
      expect(errors[1]).toBe(narrowed);
      expect(errors.map(e => e.path)).toEqual(["identifiers", "name"]);
    });

    it("concatenates downgrade errors in reverse step order", () => {
      const first = new TransformError("a", { code: "migration.dropped", path: "a" });
      const second = new TransformError("b", { code: "migration.dropped", path: "b" });
      const chain = chainMigrations(
        step("0.3.0", "0.4.0", {
          Organization: { downgrade: record => ({ result: record, errors: [first] }) },
        }),
        step("0.4.0", "0.5.0", {
          Organization: { downgrade: record => ({ result: record, errors: [second] }) },
        })
      );

      const { errors } = fromCommonOf(chain)({ id: "o1" });

      expect(errors).toEqual([second, first]);
    });
  });

  describe("nested chains", () => {
    it("accepts a chain as an input and behaves like the flat chain", () => {
      const logNested: string[] = [];
      const logFlat: string[] = [];
      const build = (log: string[]) => [
        loggingStep(log, "a", "0.3.0", "0.4.0"),
        loggingStep(log, "b", "0.4.0", "0.5.0"),
        loggingStep(log, "c", "0.5.0", "0.6.0"),
      ];
      const [a1, b1, c1] = build(logNested);
      const [a2, b2, c2] = build(logFlat);

      const nested = chainMigrations(chainMigrations(a1, b1), c1);
      const flat = chainMigrations(a2, b2, c2);

      expect(nested.from).toBe(flat.from);
      expect(nested.to).toBe(flat.to);
      expect(nested.meta.name).toBe(flat.meta.name);

      toCommonOf(nested)({ id: "o1" });
      fromCommonOf(nested)({ id: "o1" });
      toCommonOf(flat)({ id: "o1" });
      fromCommonOf(flat)({ id: "o1" });
      expect(logNested).toEqual(logFlat);
      expect(logNested).toEqual(["up:a", "up:b", "up:c", "down:c", "down:b", "down:a"]);
    });

    it("does not re-parse in an inner chain that is not first", () => {
      const innerFrom = z.object({ id: z.string() });
      const parse = vi.spyOn(innerFrom, "safeParse");
      const inner = chainMigrations(
        step("0.4.0", "0.5.0", { Organization: { fromSchema: innerFrom } }),
        step("0.5.0", "0.6.0")
      );
      const outer = chainMigrations(step("0.3.0", "0.4.0"), inner);

      toCommonOf(outer)({ id: "o1" });

      expect(parse).not.toHaveBeenCalled();
    });
  });

  describe("adjacency", () => {
    it("throws not-adjacent at compose time naming both versions", () => {
      const compose = () => chainMigrations(step("0.3.0", "0.4.0"), step("0.5.0", "0.6.0"));

      expect(compose).toThrow(MigrationChainError);
      try {
        compose();
      } catch (error) {
        expect(error).toBeInstanceOf(MigrationChainError);
        expect((error as MigrationChainError).reason).toBe("not-adjacent");
        expect((error as MigrationChainError).name).toBe("MigrationChainError");
        expect((error as MigrationChainError).message).toContain("0.4.0");
        expect((error as MigrationChainError).message).toContain("0.5.0");
      }
    });

    it("throws not-adjacent when the steps are in reverse order", () => {
      const compose = () => chainMigrations(step("0.4.0", "0.5.0"), step("0.3.0", "0.4.0"));

      expect(compose).toThrow(MigrationChainError);
      expect(() => compose()).toThrow(expect.objectContaining({ reason: "not-adjacent" }));
    });

    it("throws empty when given no steps", () => {
      expect(() => chainMigrations()).toThrow(MigrationChainError);
      expect(() => chainMigrations()).toThrow(expect.objectContaining({ reason: "empty" }));
    });
  });

  describe("types", () => {
    it("keeps the from and to literal types and the first step's input type", () => {
      const OrgV3 = z.object({ id: z.string(), ein: z.string().optional() });
      const OrgV4 = z.object({ id: z.string(), tax: z.string().optional() });
      const OrgV5 = z.object({ id: z.string(), identifiers: z.record(z.string(), z.string()) });
      const unused = (): TransformResult<unknown> => ({ result: null, errors: [] });
      const a = defineMigration({
        from: "0.3.0",
        to: "0.4.0",
        schemas: {
          Organization: { fromSchema: OrgV3, toSchema: OrgV4, upgrade: unused, downgrade: unused },
        },
      });
      const b = defineMigration({
        from: "0.4.0",
        to: "0.5.0",
        schemas: {
          Organization: { fromSchema: OrgV4, toSchema: OrgV5, upgrade: unused, downgrade: unused },
        },
      });

      const chain = chainMigrations(a, b);

      expectTypeOf(chain.from).toEqualTypeOf<"0.3.0">();
      expectTypeOf(chain.to).toEqualTypeOf<"0.5.0">();
      expectTypeOf(chain.schemas.Organization.toCommon)
        .parameter(0)
        .toEqualTypeOf<z.infer<typeof OrgV3>>();
    });
  });
});
