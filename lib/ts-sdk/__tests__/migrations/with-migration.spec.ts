import { describe, it, expect, expectTypeOf, vi } from "vitest";
import { z } from "zod";
import { definePlugin, TransformError } from "@/extensions";
import type { Plugin, TransformResult } from "@/extensions";
import {
  chainMigrations,
  defineMigration,
  withMigration,
  MigrationChainError,
  type Migration,
  type MigrationContext,
  type ProtocolVersion,
} from "@/migrations";

// ############################################################################
// Test helpers
// ############################################################################

const SourceOrg = z.object({ sourceId: z.string(), ein: z.string().optional() });
const OrgV4 = z.object({ id: z.string(), ein: z.string().optional() });
const OrgV5 = z.object({
  id: z.string(),
  identifiers: z.record(z.string(), z.object({ id: z.string() })).optional(),
});
const OppV4 = z.object({ id: z.string() });
const OppV5 = z.object({ id: z.string(), title: z.string().optional() });

type SourceOrgType = z.infer<typeof SourceOrg>;
type OrgV4Type = z.infer<typeof OrgV4>;
type OrgV5Type = z.infer<typeof OrgV5>;

const ok = <T>(result: T): TransformResult<T> => ({ result, errors: [] });

/** Plugin bound to `version`; its common schema is the Organization shape of that version. */
function orgPlugin(version: "0.4.0" | "0.5.0" | "0.6.0" | undefined, log: string[]) {
  const atV4 = version === "0.4.0";
  return definePlugin({
    ...(version ? { protocolVersion: version } : {}),
    schemas: {
      Organization: {
        sourceSchema: SourceOrg,
        commonSchema: atV4 ? OrgV4 : OrgV5,
        toCommon: (src: SourceOrgType) => {
          log.push("plugin.toCommon");
          return atV4
            ? ok({ id: src.sourceId, ein: src.ein })
            : ok({
                id: src.sourceId,
                ...(src.ein ? { identifiers: { "org:us:ein": { id: src.ein } } } : {}),
              });
        },
        fromCommon: (common: OrgV4Type & OrgV5Type) => {
          log.push("plugin.fromCommon");
          return ok({
            sourceId: common.id,
            ein: atV4 ? common.ein : common.identifiers?.["org:us:ein"]?.id,
          });
        },
      },
      Competition: {
        sourceSchema: OppV4,
        commonSchema: OppV4,
        toCommon: (src: { id: string }) => ok(src),
        fromCommon: (common: { id: string }) => ok(common),
      },
    },
  });
}

/** A 0.4.0 -> 0.5.0 step with an Organization object whose author fns log their calls. */
function orgStep(
  log: string[],
  fns: {
    upgrade?: (org: OrgV4Type, context?: MigrationContext) => TransformResult<unknown>;
    downgrade?: (org: OrgV5Type, context?: MigrationContext) => TransformResult<unknown>;
  } = {}
) {
  return defineMigration({
    from: "0.4.0",
    to: "0.5.0",
    schemas: {
      Organization: {
        fromSchema: OrgV4,
        toSchema: OrgV5,
        upgrade:
          fns.upgrade ??
          ((org: OrgV4Type) => {
            log.push("step.upgrade");
            return ok({
              id: org.id,
              ...(org.ein ? { identifiers: { "org:us:ein": { id: org.ein } } } : {}),
            });
          }),
        downgrade:
          fns.downgrade ??
          ((org: OrgV5Type) => {
            log.push("step.downgrade");
            return ok({ id: org.id, ein: org.identifiers?.["org:us:ein"]?.id });
          }),
      },
    },
  });
}

// ############################################################################
// withMigration tests
// ############################################################################

describe("withMigration", () => {
  describe("plugin at the chain's from version", () => {
    it("toCommon runs the plugin then the chain's toCommon", () => {
      const log: string[] = [];
      const wrapped = withMigration(orgPlugin("0.4.0", log), orgStep(log));

      const { result, errors } = wrapped.Organization.toCommon({ sourceId: "o1", ein: "12-345" });

      expect(log).toEqual(["plugin.toCommon", "step.upgrade"]);
      expect(result).toEqual({ id: "o1", identifiers: { "org:us:ein": { id: "12-345" } } });
      expect(errors).toEqual([]);
    });

    it("fromCommon runs the chain's fromCommon then the plugin", () => {
      const log: string[] = [];
      const wrapped = withMigration(orgPlugin("0.4.0", log), orgStep(log));

      const { result } = wrapped.Organization.fromCommon({
        id: "o1",
        identifiers: { "org:us:ein": { id: "12-345" } },
      });

      expect(log).toEqual(["step.downgrade", "plugin.fromCommon"]);
      expect(result).toEqual({ sourceId: "o1", ein: "12-345" });
    });
  });

  describe("plugin at the chain's to version", () => {
    it("toCommon runs the plugin then the chain's fromCommon", () => {
      const log: string[] = [];
      const wrapped = withMigration(orgPlugin("0.5.0", log), orgStep(log));

      const { result } = wrapped.Organization.toCommon({ sourceId: "o1", ein: "12-345" });

      expect(log).toEqual(["plugin.toCommon", "step.downgrade"]);
      expect(result).toEqual({ id: "o1", ein: "12-345" });
    });

    it("fromCommon runs the chain's toCommon then the plugin", () => {
      const log: string[] = [];
      const wrapped = withMigration(orgPlugin("0.5.0", log), orgStep(log));

      const { result } = wrapped.Organization.fromCommon({ id: "o1", ein: "12-345" });

      expect(log).toEqual(["step.upgrade", "plugin.fromCommon"]);
      expect(result).toEqual({ sourceId: "o1", ein: "12-345" });
    });
  });

  describe("plugin at the end of a multi-step chain", () => {
    const OrgV6 = z.object({
      id: z.string(),
      identifiers: OrgV5.shape.identifiers,
      kind: z.string(),
    });
    type OrgV6Type = z.infer<typeof OrgV6>;
    const v5ToV6 = (log: string[]) =>
      defineMigration({
        from: "0.5.0",
        to: "0.6.0",
        schemas: {
          Organization: {
            fromSchema: OrgV5,
            toSchema: OrgV6,
            upgrade: (org: OrgV5Type) => {
              log.push("v5ToV6.upgrade");
              return ok({ ...org, kind: "org" });
            },
            downgrade: ({ kind: _, ...org }: OrgV6Type) => {
              log.push("v5ToV6.downgrade");
              return ok(org);
            },
          },
        },
      });

    it("runs every step up from the chain's from end", () => {
      const log: string[] = [];
      const chain = chainMigrations(orgStep(log), v5ToV6(log));
      const wrapped = withMigration(orgPlugin("0.4.0", log), chain);

      const { result, errors } = wrapped.Organization.toCommon({ sourceId: "o1", ein: "12-345" });

      expect(log).toEqual(["plugin.toCommon", "step.upgrade", "v5ToV6.upgrade"]);
      expect(result).toEqual({
        id: "o1",
        identifiers: { "org:us:ein": { id: "12-345" } },
        kind: "org",
      });
      expect(errors).toEqual([]);
    });

    it("runs every step down from the chain's to end", () => {
      const log: string[] = [];
      const chain = chainMigrations(orgStep(log), v5ToV6(log));
      const pluginV6 = definePlugin({
        protocolVersion: "0.6.0",
        schemas: {
          Organization: {
            sourceSchema: SourceOrg,
            commonSchema: OrgV6,
            toCommon: (src: SourceOrgType) => {
              log.push("plugin.toCommon");
              return ok({
                id: src.sourceId,
                kind: "org",
                ...(src.ein ? { identifiers: { "org:us:ein": { id: src.ein } } } : {}),
              });
            },
            fromCommon: (common: OrgV6Type) => ok({ sourceId: common.id }),
          },
        },
      });
      const wrapped = withMigration(pluginV6, chain);

      const { result } = wrapped.Organization.toCommon({ sourceId: "o1", ein: "12-345" });

      expect(log).toEqual(["plugin.toCommon", "v5ToV6.downgrade", "step.downgrade"]);
      expect(result).toEqual({ id: "o1", ein: "12-345" });
    });
  });

  describe("context", () => {
    it("forwards the exact context to the chain's functions in both directions", () => {
      const upgrade = vi.fn((org: OrgV4Type) => ok({ id: org.id }));
      const downgrade = vi.fn((org: OrgV5Type) => ok({ id: org.id }));
      const wrapped = withMigration(orgPlugin("0.4.0", []), orgStep([], { upgrade, downgrade }));
      const context: MigrationContext = { resolvers: { opportunity: () => undefined } };

      wrapped.Organization.toCommon({ sourceId: "o1" }, context);
      wrapped.Organization.fromCommon({ id: "o1" }, context);

      expect((upgrade.mock.calls[0] as unknown[])[1]).toBe(context);
      expect((downgrade.mock.calls[0] as unknown[])[1]).toBe(context);
    });
  });

  describe("errors", () => {
    const pluginError = new TransformError("plugin lost a field", { path: "ein" });
    const stepError = new TransformError("step lost a field", { code: "migration.dropped" });

    function erroringPlugin() {
      return definePlugin({
        protocolVersion: "0.4.0",
        schemas: {
          Organization: {
            sourceSchema: SourceOrg,
            commonSchema: OrgV4,
            toCommon: (src: SourceOrgType) => ({
              result: { id: src.sourceId },
              errors: [pluginError],
            }),
            fromCommon: (common: OrgV4Type) => ({
              result: { sourceId: common.id },
              errors: [pluginError],
            }),
          },
        },
      });
    }

    const erroringStep = () =>
      orgStep([], {
        upgrade: (org: OrgV4Type) => ({ result: { id: org.id }, errors: [stepError] }),
        downgrade: (org: OrgV5Type) => ({ result: { id: org.id }, errors: [stepError] }),
      });

    it("toCommon puts the plugin's errors first and still runs the chain", () => {
      const wrapped = withMigration(erroringPlugin(), erroringStep());

      const { result, errors } = wrapped.Organization.toCommon({ sourceId: "o1" });

      expect(result).toEqual({ id: "o1" });
      expect(errors).toEqual([pluginError, stepError]);
    });

    it("fromCommon puts the chain's errors first and still runs the plugin", () => {
      const wrapped = withMigration(erroringPlugin(), erroringStep());

      const { result, errors } = wrapped.Organization.fromCommon({ id: "o1" });

      expect(result).toEqual({ sourceId: "o1" });
      expect(errors).toEqual([stepError, pluginError]);
    });
  });

  describe("plugin transforms that throw", () => {
    const boom = new TypeError("cannot read title");
    const unresolved = new TransformError("no title", {
      code: "migration.unresolved",
      path: "title",
    });

    function throwingPlugin() {
      return definePlugin({
        protocolVersion: "0.4.0",
        schemas: {
          Organization: {
            sourceSchema: SourceOrg,
            commonSchema: OrgV4,
            toCommon: (): TransformResult<unknown> => {
              throw boom;
            },
            fromCommon: (): TransformResult<unknown> => {
              throw boom;
            },
          },
        },
      });
    }

    it("fromCommon keeps the migration's errors and reports the throw with its cause", () => {
      const step = orgStep([], {
        downgrade: (org: OrgV5Type) => ({ result: { id: org.id }, errors: [unresolved] }),
      });
      const wrapped = withMigration(throwingPlugin(), step);

      const { result, errors } = wrapped.Organization.fromCommon({ id: "o1" });

      expect(result).toEqual({});
      expect(errors).toHaveLength(2);
      expect(errors[0]).toBe(unresolved);
      expect(errors[1]).toBeInstanceOf(TransformError);
      expect(errors[1].cause).toBe(boom);
      // The thrown message may embed source data, so it stays on `cause`.
      expect(errors[1].message).not.toContain(boom.message);
    });

    it("toCommon reports the throw and skips the migration", () => {
      const upgrade = vi.fn((org: OrgV4Type) => ok(org));
      const wrapped = withMigration(throwingPlugin(), orgStep([], { upgrade }));

      const { result, errors } = wrapped.Organization.toCommon({ sourceId: "o1" });

      expect(result).toEqual({});
      expect(errors).toHaveLength(1);
      expect(errors[0].cause).toBe(boom);
      expect(upgrade).not.toHaveBeenCalled();
    });
  });

  describe("exposed objects", () => {
    it("omits an object the plugin declares but the migration does not", () => {
      const wrapped = withMigration(orgPlugin("0.4.0", []), orgStep([]));

      expect(Object.keys(wrapped)).not.toContain("Competition");
      expectTypeOf(wrapped).not.toHaveProperty("Competition");
    });

    it("omits an object the migration declares but the plugin leaves schema-only", () => {
      const step = defineMigration({
        from: "0.4.0",
        to: "0.5.0",
        schemas: {
          Organization: {
            fromSchema: OrgV4,
            toSchema: OrgV5,
            upgrade: (org: OrgV4Type) => ok(org),
            downgrade: (org: OrgV5Type) => ok(org),
          },
          Opportunity: {
            fromSchema: OppV4,
            toSchema: OppV5,
            upgrade: (opp: { id: string }) => ok(opp),
            downgrade: (opp: { id: string }) => ok(opp),
          },
        },
      });

      const wrapped = withMigration(orgPlugin("0.4.0", []), step);

      expect(Object.keys(wrapped)).toEqual(["Organization"]);
      expectTypeOf<keyof typeof wrapped>().toEqualTypeOf<"Organization">();
    });

    it("is not a plugin", () => {
      const wrapped = withMigration(orgPlugin("0.4.0", []), orgStep([]));

      expect(wrapped).not.toHaveProperty("schemas");
      expect(wrapped).not.toHaveProperty("meta");
      expect(wrapped).not.toHaveProperty("getClient");
      expectTypeOf(wrapped).not.toMatchTypeOf<Plugin>();
    });
  });

  describe("types", () => {
    /** A plain `definePlugin()` plugin declaring transforms for Organization at `version`. */
    function plainOrgPlugin<const V extends ProtocolVersion>(version: V) {
      return definePlugin({
        protocolVersion: version,
        schemas: {
          Organization: {
            sourceSchema: SourceOrg,
            commonSchema: OrgV4,
            toCommon: (src: SourceOrgType) => ok({ id: src.sourceId }),
            fromCommon: (common: OrgV4Type) => ok({ sourceId: common.id }),
          },
        },
      });
    }

    it("narrows the target to the other end of the step for a definePlugin() plugin", () => {
      const atFrom = withMigration(
        definePlugin({
          protocolVersion: "0.4.0",
          schemas: {
            Organization: {
              sourceSchema: SourceOrg,
              commonSchema: OrgV4,
              toCommon: (src: SourceOrgType) => ok({ id: src.sourceId }),
              fromCommon: (common: OrgV4Type) => ok({ sourceId: common.id }),
            },
          },
        }),
        orgStep([])
      );
      const atTo = withMigration(plainOrgPlugin("0.5.0"), orgStep([]));

      expectTypeOf(atFrom.Organization.toCommon).parameter(0).toEqualTypeOf<SourceOrgType>();
      expectTypeOf(atFrom.Organization.toCommon).returns.toEqualTypeOf<
        TransformResult<OrgV5Type>
      >();
      expectTypeOf(atTo.Organization.toCommon).returns.toEqualTypeOf<TransformResult<OrgV4Type>>();
    });

    it("types the target as either side of the step when the plugin's version is wide", () => {
      const wrapped = withMigration(plainOrgPlugin<ProtocolVersion>("0.4.0"), orgStep([]));

      expectTypeOf(wrapped.Organization.toCommon).returns.toEqualTypeOf<
        TransformResult<OrgV4Type | OrgV5Type>
      >();
    });

    it("falls back to either side when the migration's ends are not literal types", () => {
      type OrgStep = ReturnType<typeof orgStep>;
      const step: Migration<ProtocolVersion, ProtocolVersion, OrgStep["schemas"]> = orgStep([]);
      const wrapped = withMigration(
        { ...orgPlugin("0.4.0", []), protocolVersion: "0.4.0" as const },
        step
      );

      expectTypeOf(wrapped.Organization.toCommon).returns.toEqualTypeOf<
        TransformResult<OrgV4Type | OrgV5Type>
      >();
    });
  });

  describe("version check", () => {
    it("throws MigrationChainError version-mismatch when the plugin has no protocolVersion", () => {
      const attempt = () => withMigration(orgPlugin(undefined, []), orgStep([]));

      expect(attempt).toThrow(MigrationChainError);
      try {
        attempt();
      } catch (error) {
        expect((error as MigrationChainError).reason).toBe("version-mismatch");
        expect((error as MigrationChainError).message).toContain("0.4.0");
        expect((error as MigrationChainError).message).toContain("0.5.0");
      }
    });

    it("throws MigrationChainError version-mismatch when the plugin matches neither end", () => {
      const attempt = () => withMigration(orgPlugin("0.6.0", []), orgStep([]));

      expect(attempt).toThrow(MigrationChainError);
      try {
        attempt();
      } catch (error) {
        expect((error as MigrationChainError).reason).toBe("version-mismatch");
        expect((error as MigrationChainError).message).toContain("0.6.0");
        expect((error as MigrationChainError).message).toContain("0.4.0");
        expect((error as MigrationChainError).message).toContain("0.5.0");
      }
    });
  });
});
