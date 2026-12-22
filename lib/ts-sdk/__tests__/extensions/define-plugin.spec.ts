import { describe, it, expect, expectTypeOf } from "vitest";
import { z } from "zod";
import {
  buildTransforms,
  definePlugin,
  type PluginMeta,
  type TransformResult,
  type PluginRoutes,
  type ToCommon,
  type FromCommon,
  TransformError,
  withCustomFields,
} from "@/extensions";
import type { ProtocolVersion } from "@/migrations/types";
import { OpportunityBaseSchema } from "@/schemas/zod/models";
import { AwdRecipientIndividualSchema } from "@/schemas/zod/awards";
import { CustomFieldType } from "@/constants";

// ############################################################################
// Test helpers
// ############################################################################

const LegacyIdValueSchema = z.object({
  system: z.string(),
  id: z.number().int(),
});

const validOpp = {
  id: "573525f2-8e15-4405-83fb-e6523511d893",
  title: "Test Opportunity",
  status: { value: "open" },
  description: "A test opportunity",
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
};

// ############################################################################
// definePlugin tests
// ############################################################################

describe("definePlugin", () => {
  // ############################################################################
  // Basic structure
  // ############################################################################

  describe("basic structure", () => {
    it("should return a Plugin with .schemas", () => {
      const plugin = definePlugin({
        schemas: {
          Opportunity: {
            customFields: {
              legacyId: { fieldType: CustomFieldType.string },
            },
          },
        },
      } as const);

      expect(plugin).toHaveProperty("schemas");
    });

    it("should preserve meta input by reference", () => {
      const meta: PluginMeta = { name: "test", sourceSystem: "test" };

      const plugin = definePlugin({ meta });

      expect(plugin.meta).toBe(meta);
    });
  });

  // ############################################################################
  // Extensible schemas (Opportunity)
  // ############################################################################

  describe("extensible schemas", () => {
    it("should parse payloads with custom fields via plugin.schemas.Opportunity.commonSchema", () => {
      const plugin = definePlugin({
        schemas: {
          Opportunity: {
            customFields: {
              legacyId: {
                fieldType: CustomFieldType.object,
                value: LegacyIdValueSchema,
              },
              category: {
                fieldType: CustomFieldType.string,
                description: "Grant category",
              },
            },
          },
        },
      } as const);

      const result = plugin.schemas.Opportunity.commonSchema.parse({
        ...validOpp,
        customFields: {
          legacyId: {
            name: "legacyId",
            fieldType: "object",
            value: { system: "legacy", id: 42 },
          },
          category: {
            name: "category",
            fieldType: "string",
            value: "STEM",
          },
        },
      });

      expect(result.customFields?.legacyId?.value.system).toBe("legacy");
      expect(result.customFields?.legacyId?.value.id).toBe(42);
      expect(result.customFields?.category?.value).toBe("STEM");
    });

    it("should reject invalid custom field values via safeParse", () => {
      const plugin = definePlugin({
        schemas: {
          Opportunity: {
            customFields: {
              legacyId: {
                fieldType: CustomFieldType.object,
                value: LegacyIdValueSchema,
              },
            },
          },
        },
      } as const);

      const result = plugin.schemas.Opportunity.commonSchema.safeParse({
        ...validOpp,
        customFields: {
          legacyId: {
            name: "legacyId",
            fieldType: "object",
            value: { system: "legacy" }, // missing id
          },
        },
      });

      expect(result.success).toBe(false);
    });
  });

  // ############################################################################
  // Empty schemas
  // ############################################################################

  describe("empty schemas", () => {
    it("should return base schema under .common when no customFields are provided", () => {
      const plugin = definePlugin({});

      expect(plugin.schemas.Opportunity.commonSchema).toBe(OpportunityBaseSchema);
    });

    it("should return base schema under .common when customFields is empty", () => {
      const plugin = definePlugin({
        schemas: { Opportunity: { customFields: {} } },
      });

      expect(plugin.schemas.Opportunity.commonSchema).toBe(OpportunityBaseSchema);
    });
  });

  // ############################################################################
  // Type compatibility
  // ############################################################################

  describe("type compatibility", () => {
    it("should have the expected Plugin shape at runtime", () => {
      const plugin = definePlugin({
        schemas: {
          Opportunity: {
            customFields: {
              legacyId: { fieldType: CustomFieldType.string },
            },
          },
        },
      } as const);

      expect(plugin).toHaveProperty("schemas");
      expect(typeof plugin.schemas).toBe("object");
    });
  });

  // ############################################################################
  // meta
  // ############################################################################

  describe("meta", () => {
    it("preserves meta on the returned plugin", () => {
      const meta: PluginMeta = {
        name: "grants.gov",
        version: "1.0.0",
        sourceSystem: "grants.gov",
        capabilities: ["customFields", "transforms"],
      };

      const plugin = definePlugin({ meta });

      expect(plugin.meta).toBe(meta);
    });

    it("leaves meta undefined when not provided", () => {
      const plugin = definePlugin({});

      expect(plugin.meta).toBeUndefined();
    });
  });

  // ############################################################################
  // protocolVersion
  // ############################################################################

  describe("protocolVersion", () => {
    it("sets protocolVersion on the plugin and on meta, preserving meta fields", () => {
      const meta: PluginMeta = { name: "grants.gov", sourceSystem: "grants.gov" };

      const plugin = definePlugin({ protocolVersion: "0.4.0", meta });

      expect(plugin.protocolVersion).toBe("0.4.0");
      expect(plugin.meta?.protocolVersion).toBe("0.4.0");
      expect(plugin.meta?.name).toBe("grants.gov");
      expect(plugin.meta?.sourceSystem).toBe("grants.gov");
    });

    it("sets only plugin.protocolVersion when meta is not provided", () => {
      const plugin = definePlugin({ protocolVersion: "0.4.0" });

      expect(plugin.protocolVersion).toBe("0.4.0");
      expect(plugin.meta).toBeUndefined();
    });

    it("leaves protocolVersion undefined on the plugin and meta when omitted", () => {
      const plugin = definePlugin({ meta: { name: "test", sourceSystem: "test" } });

      expect(plugin.protocolVersion).toBeUndefined();
      expect(plugin.meta?.protocolVersion).toBeUndefined();
    });

    it("does not mutate the caller's meta object", () => {
      const meta: PluginMeta = { name: "test", sourceSystem: "test" };

      definePlugin({ protocolVersion: "0.4.0", meta });

      expect(meta.protocolVersion).toBeUndefined();
      expect("protocolVersion" in meta).toBe(false);
    });

    it("types protocolVersion as the literal passed in and rejects unknown ones (compile-time)", () => {
      // Compile-time only: the guarded block never executes.
      if (false as boolean) {
        // @ts-expect-error: "9.9.9" is not a ProtocolVersion
        definePlugin({ protocolVersion: "9.9.9" });
      }
      const plugin = definePlugin({ protocolVersion: "0.5.0" });
      expectTypeOf(plugin.protocolVersion).toEqualTypeOf<"0.5.0">();
      expect(plugin.protocolVersion).toBe("0.5.0");
    });

    it("reads protocolVersion from meta when the option is omitted", () => {
      const meta: PluginMeta = { name: "test", sourceSystem: "test", protocolVersion: "0.4.0" };

      const plugin = definePlugin({ meta });

      // Typed wide: the version comes from `meta`, not the option.
      expectTypeOf(plugin.protocolVersion).toEqualTypeOf<ProtocolVersion | undefined>();
      expect(plugin.protocolVersion).toBe("0.4.0");
      expect(plugin.meta).toBe(meta);
    });

    it("accepts matching protocolVersion on the option and meta", () => {
      const meta: PluginMeta = { name: "test", sourceSystem: "test", protocolVersion: "0.4.0" };

      const plugin = definePlugin({ protocolVersion: "0.4.0", meta });

      expect(plugin.protocolVersion).toBe("0.4.0");
      expect(plugin.meta?.protocolVersion).toBe("0.4.0");
    });

    it("throws when the option and meta.protocolVersion conflict", () => {
      const meta: PluginMeta = { name: "test", sourceSystem: "test", protocolVersion: "0.4.0" };

      expect(() => definePlugin({ protocolVersion: "0.5.0", meta })).toThrow(
        /protocolVersion "0.5.0" conflicts with meta.protocolVersion "0.4.0"/
      );
    });
  });

  // ############################################################################
  // routes
  // ############################################################################

  describe("routes", () => {
    it("passes routes through to plugin.routes unchanged", () => {
      const routes: PluginRoutes = {
        opportunities: {
          search: {
            filters: {
              agency: { filterType: "stringArray" },
              fundingProgram: { filterType: "stringComparison", description: "Filter by program" },
            },
          },
        },
      };

      const plugin = definePlugin({ routes } as const);

      expect(plugin.routes).toBe(routes);
    });

    it("plugin.routes is undefined when routes not provided", () => {
      const plugin = definePlugin({});

      expect(plugin.routes).toBeUndefined();
    });

    it("routes are accessible for later filter classification (structure round-trip)", () => {
      const plugin = definePlugin({
        routes: {
          opportunities: {
            search: {
              filters: {
                agency: { filterType: "stringArray" },
              },
            },
          },
        },
      } as const);

      const filterSpec = plugin.routes?.opportunities?.search?.filters?.agency;
      expect(filterSpec?.filterType).toBe("stringArray");
    });
  });

  // ############################################################################
  // schemas (transform callables)
  // ############################################################################

  describe("schemas (transforms)", () => {
    it("exposes toCommon and fromCommon callables on the returned plugin schemas", () => {
      const { toCommon, fromCommon } = buildTransforms(
        { title: { field: "data.opportunity_title" } },
        { data: { opportunity_title: { field: "title" } } }
      );

      const plugin = definePlugin({
        schemas: {
          Opportunity: { sourceSchema: z.object({}).loose(), toCommon, fromCommon },
        },
      });

      // definePlugin wraps callables with schema validation, so the references differ.
      // Verify they are callable functions.
      expect(typeof plugin.schemas.Opportunity.toCommon).toBe("function");
      expect(typeof plugin.schemas.Opportunity.fromCommon).toBe("function");
    });

    it("invokes the stored transform callable via plugin.schemas", () => {
      // Mapping must cover all required OpportunityBaseSchema fields because
      // definePlugin wraps toCommon with commonSchema validation.
      const { toCommon, fromCommon } = buildTransforms(
        {
          id: { field: "native_id" },
          title: { field: "native_title" },
          description: { const: "Test opportunity" },
          createdAt: { const: "2025-01-01T00:00:00Z" },
          lastModifiedAt: { const: "2025-01-01T00:00:00Z" },
          status: { value: { const: "open" } },
        },
        { native_title: { field: "title" }, native_id: { field: "id" } }
      );

      const plugin = definePlugin({
        schemas: {
          Opportunity: { sourceSchema: z.object({}).loose(), toCommon, fromCommon },
        },
      });

      const out = plugin.schemas.Opportunity.toCommon?.({
        native_id: "573525f2-8e15-4405-83fb-e6523511d893",
        native_title: "Hello",
      }) as TransformResult<{ title: string }>;

      expect(out.errors).toEqual([]);
      expect(out.result.title).toBe("Hello");
    });

    it("leaves toCommon and fromCommon undefined when not provided", () => {
      const plugin = definePlugin({});

      expect(plugin.schemas.Opportunity.toCommon).toBeUndefined();
      expect(plugin.schemas.Opportunity.fromCommon).toBeUndefined();
    });

    it("does not expose transform callables as callable on a schema-only entry", () => {
      // A customFields-only entry resolves to the schema-only shape, so calling
      // toCommon is a compile error (not just `undefined` at runtime). The guarded
      // block never executes; the `@ts-expect-error` fails the build if the type
      // ever starts exposing a callable transform here.
      const plugin = definePlugin({
        schemas: { Opportunity: { customFields: { legacyId: { fieldType: "integer" } } } },
      });
      expect(plugin.schemas.Opportunity.commonSchema).toBeDefined();
      expect(plugin.schemas.Opportunity.customFields).toBeDefined();
      if (false as boolean) {
        // @ts-expect-error — toCommon is not callable on a schema-only entry
        plugin.schemas.Opportunity.toCommon({});
      }
    });

    it("rejects hand-written transforms without a sourceSchema (compile-time)", () => {
      const noop = (): TransformResult<unknown> => ({ result: {}, errors: [] });
      definePlugin({
        schemas: {
          // @ts-expect-error — the functions path requires a sourceSchema
          Opportunity: { toCommon: noop, fromCommon: noop },
        },
      });
    });

    it("rejects a single transform direction (compile-time)", () => {
      const noop = (): TransformResult<unknown> => ({ result: {}, errors: [] });
      definePlugin({
        schemas: {
          // @ts-expect-error — the functions path requires both toCommon and fromCommon
          Opportunity: { sourceSchema: z.object({}).loose(), toCommon: noop },
        },
      });
    });

    it("validates fromCommon output against the sourceSchema", () => {
      const sourceSchema = z.object({ native_id: z.string() });
      const plugin = definePlugin({
        schemas: {
          Opportunity: {
            sourceSchema,
            toCommon: (): TransformResult<unknown> => ({ result: validOpp, errors: [] }),
            // Returns a source object missing the required native_id.
            fromCommon: (): TransformResult<unknown> => ({ result: { wrong: true }, errors: [] }),
          },
        },
      });

      const out = plugin.schemas.Opportunity.fromCommon?.({} as never);
      expect(out?.errors.length ?? 0).toBeGreaterThan(0);
    });
  });

  // ############################################################################
  // schemas.customFields — single surface
  // ############################################################################

  describe("schemas.customFields (single surface)", () => {
    it("applies customFields from schemas[obj] to the compiled common schema", () => {
      const plugin = definePlugin({
        schemas: {
          Opportunity: {
            customFields: {
              legacyId: {
                fieldType: CustomFieldType.object,
                value: LegacyIdValueSchema,
              },
            },
          },
        },
      });

      const result = plugin.schemas.Opportunity.commonSchema.parse({
        ...validOpp,
        customFields: {
          legacyId: {
            name: "legacyId",
            fieldType: "object",
            value: { system: "legacy", id: 42 },
          },
        },
      });

      const legacy = result.customFields?.legacyId?.value as { system: string; id: number };
      expect(legacy.system).toBe("legacy");
      expect(legacy.id).toBe(42);
    });

    it("works without a schemas argument at all", () => {
      const plugin = definePlugin({});

      // Common schema defaults to base schema when no customFields provided.
      const result = plugin.schemas.Opportunity.commonSchema.parse(validOpp);
      expect(result.title).toBe("Test Opportunity");
    });
  });
});

// ############################################################################
// Auto-wiring from mappings
// ############################################################################

// Mappings used across auto-wiring tests. toCommon covers all required fields of
// OpportunityBaseSchema so that Zod validation (run because `common` is passed as
// commonModel in the auto-wiring call) does not produce errors.
// `status: { value: { const: "open" } }` produces `{ value: "open" }` because
// `value` is an output key and `{ const: "open" }` dispatches the const handler.
const autoWireToCommonMapping = {
  id: { field: "native_id" },
  title: { field: "native_title" },
  description: { const: "Test opportunity" },
  createdAt: { const: "2025-01-01T00:00:00Z" },
  lastModifiedAt: { const: "2025-01-01T00:00:00Z" },
  status: { value: { const: "open" } },
};
const autoWireFromCommonMapping = {
  native_title: { field: "title" },
  native_id: { field: "id" },
};
// Transform entries require a sourceSchema. The mappings runtime here doesn't use
// it, so a permissive shape is fine for these tests.
const autoWireSourceSchema = z.object({}).loose();

describe("definePlugin — auto-wiring from mappings", () => {
  it("auto-generates working toCommon/fromCommon from schemas.Opportunity.mappings", () => {
    const plugin = definePlugin({
      schemas: {
        Opportunity: {
          sourceSchema: autoWireSourceSchema,
          mappings: {
            toCommon: autoWireToCommonMapping,
            fromCommon: autoWireFromCommonMapping,
          },
        },
      },
    });

    const sourceData = {
      native_id: "573525f2-8e15-4405-83fb-e6523511d893",
      native_title: "Test Opp",
    };
    const result = plugin.schemas.Opportunity.toCommon?.(sourceData);
    expect(result?.errors).toHaveLength(0);
    expect(result?.result).toMatchObject({
      id: "573525f2-8e15-4405-83fb-e6523511d893",
      title: "Test Opp",
    });
  });

  it("throws when both mappings and explicit toCommon/fromCommon are provided (XOR constraint)", () => {
    const explicitToCommon = (_: unknown): TransformResult<unknown> => ({
      result: { id: "explicit" },
      errors: [],
    });
    const explicitFromCommon = (_: unknown): TransformResult<unknown> => ({
      result: {},
      errors: [],
    });

    expect(() =>
      definePlugin({
        schemas: {
          Opportunity: {
            sourceSchema: autoWireSourceSchema,
            mappings: {
              toCommon: autoWireToCommonMapping,
              fromCommon: autoWireFromCommonMapping,
            },
            // @ts-expect-error — intentionally testing XOR constraint: mappings + explicit callables is invalid
            toCommon: explicitToCommon,
            // @ts-expect-error — intentionally testing XOR constraint: mappings + explicit callables is invalid
            fromCommon: explicitFromCommon,
          },
        },
      })
    ).toThrow(/cannot specify both mappings and explicit toCommon\/fromCommon/);
  });

  it("throws when mappings and a single explicit callable are both provided (XOR constraint)", () => {
    const explicitToCommon = (_: unknown): TransformResult<unknown> => ({
      result: {},
      errors: [],
    });

    expect(() =>
      definePlugin({
        schemas: {
          Opportunity: {
            sourceSchema: autoWireSourceSchema,
            mappings: {
              toCommon: autoWireToCommonMapping,
              fromCommon: autoWireFromCommonMapping,
            },
            // @ts-expect-error — intentionally testing XOR constraint: mappings + explicit callable is invalid
            toCommon: explicitToCommon,
          },
        },
      })
    ).toThrow(/cannot specify both mappings and explicit toCommon\/fromCommon/);
  });

  it("throws at definition time when mappings.fromCommon is absent", () => {
    expect(() =>
      definePlugin({
        schemas: {
          Opportunity: {
            sourceSchema: autoWireSourceSchema,
            mappings: {
              toCommon: autoWireToCommonMapping,
              // fromCommon intentionally absent
            },
          },
        },
      })
    ).toThrow(/Opportunity\.mappings\.fromCommon is required/);
  });

  it("throws at definition time when mappings.toCommon is absent", () => {
    expect(() =>
      definePlugin({
        schemas: {
          Opportunity: {
            sourceSchema: autoWireSourceSchema,
            mappings: {
              // toCommon intentionally absent
              fromCommon: autoWireFromCommonMapping,
            },
          },
        },
      })
    ).toThrow(/Opportunity\.mappings\.toCommon is required/);
  });

  it("auto-wired toCommon rejects unknown output fields via validateOutputPaths", () => {
    expect(() =>
      definePlugin({
        schemas: {
          Opportunity: {
            sourceSchema: autoWireSourceSchema,
            mappings: {
              toCommon: { unknownFieldXyz: { field: "data.x" } },
              fromCommon: autoWireFromCommonMapping,
            },
          },
        },
      })
    ).toThrow(/unknown output fields.*"unknownFieldXyz"/);
  });

  it("preserves source schema on schemas[Name] in the auto-wired branch", () => {
    const sourceSchema = z.object({ native_id: z.string(), native_title: z.string() });

    const plugin = definePlugin({
      schemas: {
        Opportunity: {
          sourceSchema,
          mappings: {
            toCommon: autoWireToCommonMapping,
            fromCommon: autoWireFromCommonMapping,
          },
        },
      },
    });

    expect(plugin.schemas.Opportunity.sourceSchema).toBe(sourceSchema);
  });

  it("no-ops cleanly when schemas is absent entirely", () => {
    const plugin = definePlugin({});
    expect(plugin.schemas.Opportunity.toCommon).toBeUndefined();
    expect(plugin.schemas.Opportunity.fromCommon).toBeUndefined();
  });

  it("no-ops cleanly when schemas has no key for this model name", () => {
    const plugin = definePlugin({ schemas: {} });
    expect(plugin.schemas.Opportunity.toCommon).toBeUndefined();
  });

  it("no-ops cleanly when schemas[Name].mappings is undefined", () => {
    const plugin = definePlugin({
      schemas: { Opportunity: { mappings: undefined } },
    });
    expect(plugin.schemas.Opportunity.toCommon).toBeUndefined();
  });
});

// ############################################################################
// AwdRecipientIndividual: the nested award extension surface registered by #1156
// ############################################################################

// A structured custom-field value schema for the recipient individual.
const ClearanceValueSchema = z.object({
  level: z.string(),
  expiresOn: z.string(),
});

// A valid customFields payload matching the specs declared in the tests below.
const validRecipientCustomFields = {
  vendorId: { name: "vendorId", fieldType: "string", value: "V-123" },
  clearance: {
    name: "clearance",
    fieldType: "object",
    value: { level: "secret", expiresOn: "2030-01-01" },
  },
} as const;

// Source-system shape for the recipient transform tests. Only the two name
// parts are modeled; the recipient has no other required fields.
const recipientSourceSchema = z.object({
  given: z.string(),
  family: z.string(),
});
const recipientToCommonMapping = {
  name: {
    firstName: { field: "given" },
    lastName: { field: "family" },
  },
};
const recipientFromCommonMapping = {
  given: { field: "name.firstName" },
  family: { field: "name.lastName" },
};

describe("definePlugin: AwdRecipientIndividual", () => {
  // ############################################################################
  // customFields: validation and inferred value types
  // ############################################################################

  it("validates recipient custom fields and preserves inferred value types", () => {
    const plugin = definePlugin({
      schemas: {
        AwdRecipientIndividual: {
          customFields: {
            vendorId: { fieldType: CustomFieldType.string },
            clearance: {
              fieldType: CustomFieldType.object,
              value: ClearanceValueSchema,
            },
          },
        },
      },
    } as const);

    const result = plugin.schemas.AwdRecipientIndividual.commonSchema.parse({
      customFields: validRecipientCustomFields,
    });

    expect(result.customFields?.vendorId?.value).toBe("V-123");
    expect(result.customFields?.clearance?.value.level).toBe("secret");
    // Compile-time: structured custom-field value is typed, not `unknown`.
    const level: string = result.customFields?.clearance?.value.level ?? "";
    expect(level).toBe("secret");
  });

  it("rejects invalid recipient custom field values via safeParse", () => {
    const plugin = definePlugin({
      schemas: {
        AwdRecipientIndividual: {
          customFields: {
            clearance: {
              fieldType: CustomFieldType.object,
              value: ClearanceValueSchema,
            },
          },
        },
      },
    } as const);

    const result = plugin.schemas.AwdRecipientIndividual.commonSchema.safeParse({
      customFields: {
        clearance: {
          name: "clearance",
          fieldType: "object",
          value: { level: "secret" }, // missing expiresOn
        },
      },
    });

    expect(result.success).toBe(false);
  });

  // ############################################################################
  // Base-schema fallback
  // ############################################################################

  it("falls back to AwdRecipientIndividualSchema when the entry is absent", () => {
    const plugin = definePlugin({});
    expect(plugin.schemas.AwdRecipientIndividual.commonSchema).toBe(AwdRecipientIndividualSchema);
  });

  it("falls back to AwdRecipientIndividualSchema when customFields is empty", () => {
    const plugin = definePlugin({
      schemas: { AwdRecipientIndividual: { customFields: {} } },
    });
    expect(plugin.schemas.AwdRecipientIndividual.commonSchema).toBe(AwdRecipientIndividualSchema);
  });

  // ############################################################################
  // Transforms: both authoring paths, both directions
  // ############################################################################

  it("runs both transform directions through the mappings path", () => {
    const plugin = definePlugin({
      schemas: {
        AwdRecipientIndividual: {
          sourceSchema: recipientSourceSchema,
          mappings: {
            toCommon: recipientToCommonMapping,
            fromCommon: recipientFromCommonMapping,
          },
        },
      },
    });

    const toCommon = plugin.schemas.AwdRecipientIndividual.toCommon?.({
      given: "Ada",
      family: "Lovelace",
    });
    expect(toCommon?.errors).toEqual([]);
    expect(toCommon?.result).toMatchObject({ name: { firstName: "Ada", lastName: "Lovelace" } });

    const fromCommon = plugin.schemas.AwdRecipientIndividual.fromCommon?.({
      name: { firstName: "Ada", lastName: "Lovelace" },
    });
    expect(fromCommon?.errors).toEqual([]);
    expect(fromCommon?.result).toEqual({ given: "Ada", family: "Lovelace" });
  });

  it("runs both transform directions through the explicit functions path", () => {
    const plugin = definePlugin({
      schemas: {
        AwdRecipientIndividual: {
          sourceSchema: recipientSourceSchema,
          toCommon: (source): TransformResult<unknown> => ({
            result: { name: { firstName: source.given, lastName: source.family } },
            errors: [],
          }),
          fromCommon: (common): TransformResult<unknown> => ({
            result: { given: common.name.firstName, family: common.name.lastName },
            errors: [],
          }),
        },
      },
    });

    const toCommon = plugin.schemas.AwdRecipientIndividual.toCommon?.({
      given: "Ada",
      family: "Lovelace",
    });
    expect(toCommon?.errors).toEqual([]);
    expect(toCommon?.result).toMatchObject({ name: { firstName: "Ada", lastName: "Lovelace" } });

    const fromCommon = plugin.schemas.AwdRecipientIndividual.fromCommon?.({
      name: { firstName: "Ada", lastName: "Lovelace" },
    } as never);
    expect(fromCommon?.errors).toEqual([]);
    expect(fromCommon?.result).toEqual({ given: "Ada", family: "Lovelace" });
  });

  // ############################################################################
  // Invalid output → TransformError against the appropriate schema
  // ############################################################################

  it("reports a TransformError when toCommon output fails the common schema", () => {
    const plugin = definePlugin({
      schemas: {
        AwdRecipientIndividual: {
          sourceSchema: recipientSourceSchema,
          mappings: {
            // firstName is forced to a number, which NameSchema rejects.
            toCommon: { name: { firstName: { const: 42 }, lastName: { field: "family" } } },
            fromCommon: recipientFromCommonMapping,
          },
        },
      },
    });

    const result = plugin.schemas.AwdRecipientIndividual.toCommon?.({
      given: "Ada",
      family: "Lovelace",
    });
    expect(result?.errors.length ?? 0).toBeGreaterThan(0);
    expect(result?.errors[0]?.path).toBe("name.firstName");
  });

  it("does not flag reverse-mapping keys a loose source schema accepts", () => {
    // A loose source schema models only `given` but accepts any other key. The
    // reverse mapping also produces `extra`, which the loose catchall permits,
    // so validateOutputPaths must neither throw at build time nor report an
    // error when fromCommon runs.
    const looseSource = z.object({ given: z.string() }).loose();

    const plugin = definePlugin({
      schemas: {
        AwdRecipientIndividual: {
          sourceSchema: looseSource,
          mappings: {
            toCommon: recipientToCommonMapping,
            fromCommon: {
              given: { field: "name.firstName" },
              extra: { const: "x" },
            },
          },
        },
      },
    });

    const result = plugin.schemas.AwdRecipientIndividual.fromCommon?.({
      name: { firstName: "Ada", lastName: "Lovelace" },
    });
    expect(result?.errors).toEqual([]);
    expect(result?.result).toMatchObject({ given: "Ada", extra: "x" });
  });

  it("reports a TransformError when fromCommon output fails the source schema", () => {
    // The source schema requires a `region` the reverse mapping never produces,
    // so fromCommon output is validated against it and flagged. This exercises
    // the sourceSchema now forwarded to buildTransforms in the mappings path.
    const strictRecipientSource = z.object({
      given: z.string(),
      family: z.string(),
      region: z.string(),
    });

    const plugin = definePlugin({
      schemas: {
        AwdRecipientIndividual: {
          sourceSchema: strictRecipientSource,
          mappings: {
            toCommon: recipientToCommonMapping,
            fromCommon: recipientFromCommonMapping,
          },
        },
      },
    });

    const result = plugin.schemas.AwdRecipientIndividual.fromCommon?.({
      name: { firstName: "Ada", lastName: "Lovelace" },
    });
    expect(result?.errors.length ?? 0).toBeGreaterThan(0);
    expect(result?.errors.some(e => e.path === "region")).toBe(true);
  });

  // ############################################################################
  // Independence from the Opportunity entry
  // ############################################################################

  it("keeps recipient and opportunity schemas and transforms independent", () => {
    const plugin = definePlugin({
      schemas: {
        Opportunity: {
          customFields: {
            legacyId: { fieldType: CustomFieldType.object, value: LegacyIdValueSchema },
          },
        },
        AwdRecipientIndividual: {
          customFields: {
            vendorId: { fieldType: CustomFieldType.string },
            clearance: { fieldType: CustomFieldType.object, value: ClearanceValueSchema },
          },
        },
      },
    } as const);

    // The opportunity schema still parses its own custom field.
    const opp = plugin.schemas.Opportunity.commonSchema.parse({
      ...validOpp,
      customFields: {
        legacyId: { name: "legacyId", fieldType: "object", value: { system: "legacy", id: 7 } },
      },
    });
    expect(opp.customFields?.legacyId?.value.id).toBe(7);

    // The recipient schema parses its own custom fields.
    const recipient = plugin.schemas.AwdRecipientIndividual.commonSchema.parse({
      customFields: validRecipientCustomFields,
    });
    expect(recipient.customFields?.vendorId?.value).toBe("V-123");

    // A recipient custom field is not accepted as an opportunity top-level field,
    // and vice versa; the two schemas do not share a shape.
    expect("recipientIndividual" in opp).toBe(false);
    expect("funding" in recipient).toBe(false);
  });

  // ############################################################################
  // Compile-time: ToCommon / FromCommon helpers resolve the recipient types
  // ############################################################################

  it("types hand-written recipient transforms via the ToCommon/FromCommon helpers", () => {
    type RecipientTransform = {
      model: "AwdRecipientIndividual";
      sourceSchema: typeof recipientSourceSchema;
      customFields: {
        vendorId: { fieldType: "string" };
        clearance: { fieldType: "object"; value: typeof ClearanceValueSchema };
      };
    };

    const toCommon: ToCommon<RecipientTransform> = source => ({
      // `source.given` is typed from recipientSourceSchema; the returned
      // customFields value types are checked against the specs.
      result: {
        name: { firstName: source.given, lastName: source.family },
        customFields: validRecipientCustomFields,
      },
      errors: [],
    });

    const fromCommon: FromCommon<RecipientTransform> = common => ({
      result: { given: common.name?.firstName ?? "", family: common.name?.lastName ?? "" },
      errors: [],
    });

    expect(typeof toCommon).toBe("function");
    expect(typeof fromCommon).toBe("function");
  });
});

// ############################################################################
// Transform-only slots: Organization, Competition
// ############################################################################

const OrgSourceSchema = z.object({ org_name: z.string() });
const OrgCommonSchema = z.object({ name: z.string() });
const CompSourceSchema = z.object({ comp_title: z.string() });
const CompCommonSchema = z.object({ title: z.string() });

const orgToCommon = (source: { org_name: string }): TransformResult<unknown> => ({
  result: { name: source.org_name },
  errors: [],
});
const orgFromCommon = (common: { name: string }): TransformResult<unknown> => ({
  result: { org_name: common.name },
  errors: [],
});
const compToCommon = (source: { comp_title: string }): TransformResult<unknown> => ({
  result: { title: source.comp_title },
  errors: [],
});
const compFromCommon = (common: { title: string }): TransformResult<unknown> => ({
  result: { comp_title: common.title },
  errors: [],
});

const orgSlot = {
  sourceSchema: OrgSourceSchema,
  commonSchema: OrgCommonSchema,
  toCommon: orgToCommon,
  fromCommon: orgFromCommon,
};
const compSlot = {
  sourceSchema: CompSourceSchema,
  commonSchema: CompCommonSchema,
  toCommon: compToCommon,
  fromCommon: compFromCommon,
};

describe("definePlugin: transform-only slots (Organization, Competition)", () => {
  it("runs transforms and round-trips for Organization and Competition declared together", () => {
    const plugin = definePlugin({
      schemas: { Organization: orgSlot, Competition: compSlot },
    });

    const org = plugin.schemas.Organization.toCommon({ org_name: "Acme" });
    expect(org).toEqual({ result: { name: "Acme" }, errors: [] });
    expect(plugin.schemas.Organization.fromCommon(org.result)).toEqual({
      result: { org_name: "Acme" },
      errors: [],
    });

    const comp = plugin.schemas.Competition.toCommon({ comp_title: "Round 1" });
    expect(comp).toEqual({ result: { title: "Round 1" }, errors: [] });
    expect(plugin.schemas.Competition.fromCommon(comp.result)).toEqual({
      result: { comp_title: "Round 1" },
      errors: [],
    });

    expect(plugin.schemas.Organization.commonSchema).toBe(OrgCommonSchema);
    expect(plugin.schemas.Organization.sourceSchema).toBe(OrgSourceSchema);
    expect(plugin.schemas.Competition.commonSchema).toBe(CompCommonSchema);
    expect(plugin.schemas.Competition.sourceSchema).toBe(CompSourceSchema);
  });

  it("types transform outputs from the author's schemas", () => {
    const plugin = definePlugin({ schemas: { Organization: orgSlot } });

    const out = plugin.schemas.Organization.toCommon({ org_name: "Acme" });
    // Compile-time: result is typed from commonSchema, not `unknown`.
    const name: string = out.result.name;
    expect(name).toBe("Acme");

    const back = plugin.schemas.Organization.fromCommon({ name: "Acme" });
    const orgName: string = back.result.org_name;
    expect(orgName).toBe("Acme");

    expect("Competition" in plugin.schemas).toBe(false);
    if (false as boolean) {
      // @ts-expect-error: source is typed from sourceSchema
      plugin.schemas.Organization.toCommon({ org_name: 42 });
    }
  });

  it("keeps the author's concrete schema types on the compiled slot", () => {
    const plugin = definePlugin({ schemas: { Organization: orgSlot } });

    // Compile-time: `.shape` only exists on the concrete ZodObject, not on `z.ZodType`.
    expect(plugin.schemas.Organization.commonSchema.shape.name).toBe(OrgCommonSchema.shape.name);
    expect(plugin.schemas.Organization.sourceSchema.shape.org_name).toBe(
      OrgSourceSchema.shape.org_name
    );
  });

  it("reports a TransformError when toCommon output fails the commonSchema", () => {
    const plugin = definePlugin({
      schemas: {
        Organization: {
          ...orgSlot,
          toCommon: (): TransformResult<unknown> => ({ result: { name: 42 }, errors: [] }),
        },
      },
    });

    const out = plugin.schemas.Organization.toCommon({ org_name: "Acme" });
    expect(out.errors.length).toBeGreaterThan(0);
    expect(out.errors[0]).toBeInstanceOf(TransformError);
  });

  it("reports a TransformError when fromCommon output fails the sourceSchema", () => {
    const plugin = definePlugin({
      schemas: {
        Competition: {
          ...compSlot,
          fromCommon: (): TransformResult<unknown> => ({ result: { wrong: true }, errors: [] }),
        },
      },
    });

    const out = plugin.schemas.Competition.fromCommon({ title: "Round 1" });
    expect(out.errors.length).toBeGreaterThan(0);
    expect(out.errors[0]).toBeInstanceOf(TransformError);
  });

  it("rejects invalid slot declarations (compile-time)", () => {
    // Compile-time only: the guarded block never executes. Each `@ts-expect-error`
    // fails the build if the type ever starts accepting the declaration.
    if (false as boolean) {
      definePlugin({
        schemas: {
          Organization: orgSlot,
          // @ts-expect-error: Form is not a known slot
          Form: orgSlot,
        },
      });
      definePlugin({
        schemas: {
          Organization: {
            ...orgSlot,
            // @ts-expect-error: Organization is transform-only; customFields is not allowed
            customFields: { tier: { fieldType: CustomFieldType.string } },
          },
        },
      });
      definePlugin({
        schemas: {
          Competition: {
            ...compSlot,
            // @ts-expect-error: Competition is transform-only; mappings is not allowed
            mappings: { toCommon: {}, fromCommon: {} },
          },
        },
      });
      definePlugin({
        schemas: {
          // @ts-expect-error: fromCommon is required
          Organization: {
            sourceSchema: OrgSourceSchema,
            commonSchema: OrgCommonSchema,
            toCommon: orgToCommon,
          },
        },
      });
      definePlugin({
        schemas: {
          // @ts-expect-error: commonSchema is required
          Organization: {
            sourceSchema: OrgSourceSchema,
            toCommon: orgToCommon,
            fromCommon: orgFromCommon,
          },
        },
      });
    }
    // Runtime anchor so the test is not empty.
    expect(true).toBe(true);
  });

  it("omits undeclared transform slots from plugin.schemas", () => {
    const plugin = definePlugin({
      schemas: { Opportunity: { customFields: { legacyId: { fieldType: "integer" } } } },
    });

    expect("Organization" in plugin.schemas).toBe(false);
    expect("Competition" in plugin.schemas).toBe(false);
    if (false as boolean) {
      // @ts-expect-error: Organization is not declared, so it is absent from the type
      void plugin.schemas.Organization;
    }
  });

  it("keeps existing slots present when only a transform slot is declared", () => {
    const plugin = definePlugin({ schemas: { Organization: orgSlot } });

    expect(plugin.schemas.Opportunity.commonSchema).toBeDefined();
  });

  it("throws at definition time on a malformed transform slot from a plain-JS author", () => {
    const withCustomFieldsEntry = { ...orgSlot, customFields: {} } as never;
    const withMappingsEntry = { ...compSlot, mappings: {} } as never;
    const missingFromCommon = { ...orgSlot, fromCommon: undefined } as never;
    const missingCommonSchema = { ...compSlot, commonSchema: undefined } as never;

    expect(() => definePlugin({ schemas: { Organization: withCustomFieldsEntry } })).toThrow(
      /Organization is a transform-only slot/
    );
    expect(() => definePlugin({ schemas: { Competition: withMappingsEntry } })).toThrow(
      /Competition is a transform-only slot/
    );
    expect(() => definePlugin({ schemas: { Organization: missingFromCommon } })).toThrow(
      /Organization is a transform-only slot/
    );
    expect(() => definePlugin({ schemas: { Competition: missingCommonSchema } })).toThrow(
      /Competition is a transform-only slot/
    );
  });

  it("still accepts a wide index-signature schemas record", () => {
    const wide: Record<string, { customFields?: Record<string, never> }> = {};
    expect(() => definePlugin({ schemas: wide })).not.toThrow();
  });

  it("keeps withCustomFields() limited to schemas with customFields", () => {
    if (false as boolean) {
      // @ts-expect-error: OrgCommonSchema has no customFields, so it is not extensible
      withCustomFields(OrgCommonSchema, { tier: { fieldType: CustomFieldType.string } });
    }
    expect(true).toBe(true);
  });
});
