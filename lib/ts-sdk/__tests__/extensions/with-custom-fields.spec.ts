import { describe, it, expect, expectTypeOf } from "vitest";
import { z } from "zod";
import { withCustomFields } from "@/extensions";
import { OpportunityBaseSchema, AwdRecipientIndividualSchema, CustomFieldSchema } from "@/schemas";
import * as V04 from "@/experimental/schemas/v0_4/index";
import * as V06 from "@/experimental/schemas/v0_6/index";
import { CustomFieldType } from "@/constants";

// ############################################################################
// Test schemas
// ############################################################################

// Simple schema with customFields for testing
const SimpleSchemaWithCustomFields = z.object({
  id: z.string(),
  name: z.string(),
  customFields: z.record(z.string(), CustomFieldSchema).nullish(),
});

// Custom value schemas for testing
const LegacyIdValueSchema = z.object({
  system: z.string(),
  id: z.number().int(),
});

const TagsValueSchema = z.array(z.string());

// ############################################################################
// withCustomFields function tests
// ############################################################################

describe("withCustomFields", () => {
  // ############################################################################
  // Basic functionality
  // ############################################################################

  describe("basic functionality", () => {
    it("should extend a schema with typed custom fields", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: {
          fieldType: CustomFieldType.string,
          description: "Test category field",
        },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            name: "category",
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.id).toBe("123");
      expect(result.customFields?.category?.value).toBe("grants");
    });

    it("should work with OpportunityBaseSchema", () => {
      const ExtendedOppSchema = withCustomFields(OpportunityBaseSchema, {
        legacyId: {
          fieldType: CustomFieldType.object,
          value: LegacyIdValueSchema,
          description: "Maps to the opportunity_id in the legacy system",
        },
      } as const);

      const validOpp = {
        id: "573525f2-8e15-4405-83fb-e6523511d893",
        title: "Test Opportunity",
        status: { value: "open" },
        description: "A test opportunity",
        createdAt: "2025-01-01T00:00:00Z",
        lastModifiedAt: "2025-01-01T00:00:00Z",
        customFields: {
          legacyId: {
            name: "legacyId",
            fieldType: "object",
            value: { system: "legacy", id: 12345 },
          },
        },
      };

      const result = ExtendedOppSchema.parse(validOpp);
      expect(result.customFields?.legacyId?.value.system).toBe("legacy");
      expect(result.customFields?.legacyId?.value.id).toBe(12345);
    });
  });

  // ############################################################################
  // Default value schemas
  // ############################################################################

  describe("default value schemas", () => {
    it("should use default string schema when value not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        stringField: { fieldType: CustomFieldType.string },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          stringField: {
            name: "stringField",
            fieldType: "string",
            value: "hello",
          },
        },
      });

      expect(result.customFields?.stringField?.value).toBe("hello");
    });

    it("should use default number schema when value not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        numberField: { fieldType: CustomFieldType.number },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          numberField: {
            name: "numberField",
            fieldType: "number",
            value: 42.5,
          },
        },
      });

      expect(result.customFields?.numberField?.value).toBe(42.5);
    });

    it("should use default integer schema when value not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        integerField: { fieldType: CustomFieldType.integer },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          integerField: {
            name: "integerField",
            fieldType: "integer",
            value: 42,
          },
        },
      });

      expect(result.customFields?.integerField?.value).toBe(42);

      // Should fail for non-integer
      expect(() =>
        ExtendedSchema.parse({
          id: "123",
          name: "Test",
          customFields: {
            integerField: {
              name: "integerField",
              fieldType: "integer",
              value: 42.5,
            },
          },
        })
      ).toThrow();
    });

    it("should use default boolean schema when value not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        boolField: { fieldType: CustomFieldType.boolean },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          boolField: {
            name: "boolField",
            fieldType: "boolean",
            value: true,
          },
        },
      });

      expect(result.customFields?.boolField?.value).toBe(true);
    });

    it("should use default object schema when value not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        objectField: { fieldType: CustomFieldType.object },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          objectField: {
            name: "objectField",
            fieldType: "object",
            value: { foo: "bar", nested: { baz: 123 } },
          },
        },
      });

      expect(result.customFields?.objectField?.value).toEqual({
        foo: "bar",
        nested: { baz: 123 },
      });
    });

    it("should use default array schema when value not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        arrayField: { fieldType: CustomFieldType.array },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          arrayField: {
            name: "arrayField",
            fieldType: "array",
            value: [1, "two", { three: 3 }],
          },
        },
      });

      expect(result.customFields?.arrayField?.value).toEqual([1, "two", { three: 3 }]);
    });
  });

  // ############################################################################
  // Custom value schemas
  // ############################################################################

  describe("custom value schemas", () => {
    it("should use provided value for validation", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        legacyId: {
          fieldType: "object",
          value: LegacyIdValueSchema,
        },
      } as const);

      // Valid value
      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          legacyId: {
            name: "legacyId",
            fieldType: "object",
            value: { system: "legacy", id: 42 },
          },
        },
      });

      expect(result.customFields?.legacyId?.value.system).toBe("legacy");
      expect(result.customFields?.legacyId?.value.id).toBe(42);

      // Invalid value - missing required field
      expect(() =>
        ExtendedSchema.parse({
          id: "123",
          name: "Test",
          customFields: {
            legacyId: {
              name: "legacyId",
              fieldType: "object",
              value: { system: "legacy" }, // missing id
            },
          },
        })
      ).toThrow();
    });

    it("should validate array value schema", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        tags: {
          fieldType: CustomFieldType.array,
          value: TagsValueSchema,
        },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          tags: {
            name: "tags",
            fieldType: "array",
            value: ["tag1", "tag2", "tag3"],
          },
        },
      });

      expect(result.customFields?.tags?.value).toEqual(["tag1", "tag2", "tag3"]);

      // Should fail if array contains non-strings
      expect(() =>
        ExtendedSchema.parse({
          id: "123",
          name: "Test",
          customFields: {
            tags: {
              name: "tags",
              fieldType: "array",
              value: ["tag1", 123, "tag3"],
            },
          },
        })
      ).toThrow();
    });
  });

  // ############################################################################
  // Passthrough for unregistered fields
  // ############################################################################

  describe("passthrough for unregistered fields", () => {
    it("should allow unregistered custom fields to pass through", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        registered: { fieldType: CustomFieldType.string },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          registered: {
            name: "registered",
            fieldType: "string",
            value: "registered value",
          },
          unregistered: {
            name: "unregistered",
            fieldType: "number",
            value: 42,
          },
        },
      });

      expect(result.customFields?.registered?.value).toBe("registered value");
      // Unregistered field should still be accessible
      expect((result.customFields as Record<string, unknown>)?.unregistered).toBeDefined();
    });
  });

  // ############################################################################
  // Edge cases
  // ############################################################################

  describe("edge cases", () => {
    it("should handle empty specs object", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {} as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          anyField: {
            name: "anyField",
            fieldType: "string",
            value: "test",
          },
        },
      });

      expect(result.id).toBe("123");
    });

    it("should handle missing customFields property", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: { fieldType: CustomFieldType.string },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
      });

      expect(result.customFields).toBeUndefined();
    });

    it("should handle null customFields", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: { fieldType: CustomFieldType.string },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: null,
      });

      expect(result.customFields).toBeNull();
    });

    it("should validate fieldType literal on registered fields", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        stringField: { fieldType: CustomFieldType.string },
      } as const);

      // Should fail if fieldType doesn't match
      expect(() =>
        ExtendedSchema.parse({
          id: "123",
          name: "Test",
          customFields: {
            stringField: {
              name: "stringField",
              fieldType: "number", // Wrong type!
              value: "hello",
            },
          },
        })
      ).toThrow();
    });

    it("should reject schemas without customFields at compile time", () => {
      const SimpleSchemaWithoutCustomFields = z.object({
        id: z.string(),
        name: z.string(),
      });

      expect(() =>
        // @ts-expect-error -- schema without customFields should not be accepted
        withCustomFields(SimpleSchemaWithoutCustomFields, {
          category: { fieldType: CustomFieldType.string },
        } as const)
      ).toThrow("Cannot register custom fields on a schema that doesn't support them");
    });
  });

  // ############################################################################
  // Multiple custom fields
  // ############################################################################

  describe("multiple custom fields", () => {
    it("should handle multiple custom field specs", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: { fieldType: CustomFieldType.string },
        priority: { fieldType: CustomFieldType.integer },
        metadata: {
          fieldType: CustomFieldType.object,
          value: z.object({ version: z.number() }),
        },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            name: "category",
            fieldType: "string",
            value: "grants",
          },
          priority: {
            name: "priority",
            fieldType: "integer",
            value: 1,
          },
          metadata: {
            name: "metadata",
            fieldType: "object",
            value: { version: 2 },
          },
        },
      });

      expect(result.customFields?.category?.value).toBe("grants");
      expect(result.customFields?.priority?.value).toBe(1);
      expect(result.customFields?.metadata?.value.version).toBe(2);
    });
  });

  // ############################################################################
  // Spec name and description defaults
  // ############################################################################

  describe("spec name and description defaults", () => {
    it("should use the record key as the default name when spec.name is not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: { fieldType: CustomFieldType.string },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.customFields?.category?.name).toBe("category");
    });

    it("should use spec.name as the default name when provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: {
          fieldType: CustomFieldType.string,
          name: "Grant Category",
        },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.customFields?.category?.name).toBe("Grant Category");
    });

    it("should allow input data to override the default name", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: {
          fieldType: CustomFieldType.string,
          name: "Grant Category",
        },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            name: "Custom Name Override",
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.customFields?.category?.name).toBe("Custom Name Override");
    });

    it("should leave description as nullish when spec.description is not provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: { fieldType: CustomFieldType.string },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.customFields?.category?.description).toBeUndefined();
    });

    it("should use spec.description as the default when provided", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: {
          fieldType: CustomFieldType.string,
          description: "Grant category",
        },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.customFields?.category?.description).toBe("Grant category");
    });

    it("should allow input data to override the default description", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: {
          fieldType: CustomFieldType.string,
          description: "Grant category",
        },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            fieldType: "string",
            value: "grants",
            description: "Custom description override",
          },
        },
      });

      expect(result.customFields?.category?.description).toBe("Custom description override");
    });
  });

  // ############################################################################
  // Using CustomFieldType constant
  // ############################################################################

  describe("using CustomFieldType constant", () => {
    it("should work with CustomFieldType enum constant", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        legacyId: {
          fieldType: CustomFieldType.object,
          value: LegacyIdValueSchema,
        },
        category: { fieldType: CustomFieldType.string },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          legacyId: {
            name: "legacyId",
            fieldType: "object",
            value: { system: "legacy", id: 42 },
          },
          category: {
            name: "category",
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.customFields?.legacyId?.value.id).toBe(42);
      expect(result.customFields?.category?.value).toBe("grants");
    });

    it("should work with string literal fieldType", () => {
      const ExtendedSchema = withCustomFields(SimpleSchemaWithCustomFields, {
        category: { fieldType: "string" },
      } as const);

      const result = ExtendedSchema.parse({
        id: "123",
        name: "Test",
        customFields: {
          category: {
            name: "category",
            fieldType: "string",
            value: "grants",
          },
        },
      });

      expect(result.customFields?.category?.value).toBe("grants");
    });
  });

  // ############################################################################
  // customFields typing follows the base schema's runtime null policy
  // ############################################################################

  describe("customFields typing matches the base's null policy", () => {
    const specs = { category: { fieldType: "string", description: "Category" } } as const;

    /** The inferred `category` field of a schema returned by `withCustomFields()`. */
    type Category<T extends z.ZodType<{ customFields?: { category?: unknown } | null }>> =
      NonNullable<NonNullable<z.output<T>["customFields"]>["category"]>;

    it("uses the drop-null codec for generated bases", () => {
      const V04Opp = withCustomFields(V04.OpportunityBaseSchema, specs);
      const V06Opp = withCustomFields(V06.OpportunityBaseSchema, specs);
      const V04Recipient = withCustomFields(V04.AwdRecipientIndividualSchema, specs);
      const V06Recipient = withCustomFields(V06.AwdRecipientIndividualSchema, specs);

      expectTypeOf(V04Opp.shape.customFields).toExtend<z.ZodCodec>();
      expectTypeOf(V06Opp.shape.customFields).toExtend<z.ZodCodec>();
      expectTypeOf(V04Recipient.shape.customFields).toExtend<z.ZodCodec>();
      expectTypeOf(V06Recipient.shape.customFields).toExtend<z.ZodCodec>();
      expectTypeOf<Category<typeof V04Opp>["description"]>().toEqualTypeOf<string | undefined>();
      expectTypeOf<Category<typeof V06Opp>["description"]>().toEqualTypeOf<string | undefined>();
      expectTypeOf<Category<typeof V04Recipient>["description"]>().toEqualTypeOf<
        string | undefined
      >();
      expectTypeOf<Category<typeof V06Recipient>["description"]>().toEqualTypeOf<
        string | undefined
      >();
      expect(V06Opp.shape.customFields.parse(null)).toBeUndefined();
    });

    it("keeps ZodOptional typing for unversioned bases", () => {
      const Opp = withCustomFields(OpportunityBaseSchema, specs);
      const Recipient = withCustomFields(AwdRecipientIndividualSchema, specs);

      expectTypeOf(Opp.shape.customFields).toExtend<z.ZodOptional>();
      expectTypeOf(Opp.shape.customFields).not.toExtend<z.ZodPipe>();
      expectTypeOf(Recipient.shape.customFields).toExtend<z.ZodOptional>();
      expectTypeOf(Recipient.shape.customFields).not.toExtend<z.ZodPipe>();
      expectTypeOf<Category<typeof Opp>["description"]>().toEqualTypeOf<
        string | null | undefined
      >();
      expectTypeOf<Category<typeof Recipient>["description"]>().toEqualTypeOf<
        string | null | undefined
      >();
    });

    it("keeps ZodOptional typing for a caller-built base whose description is only optional", () => {
      const Base = z.object({
        customFields: z
          .record(z.string(), CustomFieldSchema.extend({ description: z.string().optional() }))
          .optional(),
      });
      const Schema = withCustomFields(Base, specs);

      expectTypeOf(Schema.shape.customFields).toExtend<z.ZodOptional>();
      expectTypeOf(Schema.shape.customFields).not.toExtend<z.ZodPipe>();
      expectTypeOf<Category<typeof Schema>["description"]>().toEqualTypeOf<
        string | null | undefined
      >();
      // Runtime matches: plain optional (no codec), and `description: null` is kept.
      expect(Schema.shape.customFields.def.type).toBe("optional");
      const parsed = Schema.parse({
        customFields: {
          category: { name: "category", fieldType: "string", value: "x", description: null },
        },
      });
      expect(parsed.customFields?.category?.description).toBeNull();
    });

    it("types the codec input and encode output for generated bases", () => {
      const Extended = withCustomFields(V06.OpportunityBaseSchema, {
        legacyId: { fieldType: "integer", value: z.number().int() },
      } as const);
      type CustomFieldsInput = z.input<typeof Extended>["customFields"];

      const nullInput: CustomFieldsInput = null;
      const nullDescription: CustomFieldsInput = {
        legacyId: { name: "legacyId", fieldType: "integer", value: 1, description: null },
      };
      const omittedName: CustomFieldsInput = { legacyId: { fieldType: "integer", value: 1 } };
      // @ts-expect-error customFields input must be a record, null or undefined
      const wrongInput: CustomFieldsInput = 12345;
      const wrongValue: CustomFieldsInput = {
        // @ts-expect-error a registered value must match its value schema's input
        legacyId: { fieldType: "integer", value: "1" },
      };
      expect([nullInput, nullDescription, wrongInput, wrongValue]).toHaveLength(4);
      expect(Extended.shape.customFields.parse(omittedName)?.legacyId?.name).toBe("legacyId");

      const parsed = Extended.parse({
        id: "ac201443-5480-4e36-9799-a39765225153",
        title: "Opportunity",
        description: "Description",
        status: { value: "open" },
        customFields: {
          legacyId: { name: "legacyId", fieldType: "integer", value: 7, description: null },
        },
        createdAt: "2025-01-01T00:00:00Z",
        lastModifiedAt: "2025-01-01T00:00:00Z",
      });
      const encoded = Extended.encode(parsed);
      expectTypeOf(encoded.customFields?.legacyId?.value).toEqualTypeOf<number | undefined>();
      expect(encoded.customFields?.legacyId?.value).toBe(7);
    });

    it("keeps ZodOptional typing for a caller-built base whose customFields is a plain transform", () => {
      const Base = z.object({
        customFields: z
          .record(z.string(), CustomFieldSchema)
          .nullable()
          .optional()
          .transform(v => v ?? undefined),
      });
      const Schema = withCustomFields(Base, specs);

      expectTypeOf(Schema.shape.customFields).toExtend<z.ZodOptional>();
      expectTypeOf(Schema.shape.customFields).not.toExtend<z.ZodPipe>();
      expectTypeOf<Category<typeof Schema>["description"]>().toEqualTypeOf<
        string | null | undefined
      >();
      // Runtime matches: the plain branch, so `customFields` is a nullable optional, not a codec.
      expect(Schema.shape.customFields).not.toBeInstanceOf(z.ZodCodec);
      expect(Schema.shape.customFields.def.type).toBe("optional");
      expect(Schema.parse({ customFields: null }).customFields).toBeNull();
    });

    it("keeps ZodOptional typing for a caller-built base whose customFields is a non-codec pipe", () => {
      const Base = z.object({
        customFields: z
          .record(z.string(), CustomFieldSchema)
          .nullable()
          .optional()
          .pipe(z.record(z.string(), CustomFieldSchema).optional()),
      });
      const Schema = withCustomFields(Base, specs);

      expectTypeOf(Schema.shape.customFields).toExtend<z.ZodOptional>();
      expectTypeOf(Schema.shape.customFields).not.toExtend<z.ZodPipe>();
      // Runtime matches: only codecs take the drop-null branch.
      expect(Schema.shape.customFields).not.toBeInstanceOf(z.ZodCodec);
      expect(Schema.shape.customFields.def.type).toBe("optional");
    });

    it("keeps the drop-null codec when chaining on a generated base", () => {
      const Once = withCustomFields(V06.OpportunityBaseSchema, specs);
      const Twice = withCustomFields(Once, {
        tags: { fieldType: "array", value: z.array(z.string()) },
      } as const);

      expectTypeOf(Twice.shape.customFields).toExtend<z.ZodCodec>();
      type Tags = NonNullable<NonNullable<z.output<typeof Twice>["customFields"]>["tags"]>;
      expectTypeOf<Tags["description"]>().toEqualTypeOf<string | undefined>();
      expectTypeOf<Tags["value"]>().toEqualTypeOf<string[]>();
      expect(Twice.shape.customFields.parse(null)).toBeUndefined();
    });
  });

  // ############################################################################
  // Value schemas run once on every base
  // ############################################################################

  describe("custom-field value schemas run once", () => {
    const bases = [
      { label: "generated v0.6 base", base: V06.AwdRecipientIndividualSchema },
      { label: "unversioned base", base: AwdRecipientIndividualSchema },
    ] as const;

    /** Input record for a single custom field named `amount`. */
    const amountInput = (value: unknown) => ({
      customFields: { amount: { name: "amount", fieldType: "number", value } },
    });

    it.each(bases)("applies a transform once on the $label", ({ base }) => {
      const Schema = withCustomFields(base, {
        amount: { fieldType: "number", value: z.number().transform(n => n * 100) },
      } as const);

      expect(Schema.parse(amountInput(5)).customFields?.amount?.value).toBe(500);
    });

    it.each(bases)("parses a string-to-number transform once on the $label", ({ base }) => {
      const Schema = withCustomFields(base, {
        amount: { fieldType: "number", value: z.string().transform(Number) },
      } as const);

      expect(Schema.parse(amountInput("42")).customFields?.amount?.value).toBe(42);
    });

    it.each(bases)("round-trips a codec value on the $label", ({ base }) => {
      const Schema = withCustomFields(base, {
        amount: {
          fieldType: "number",
          value: z.codec(z.string(), z.number(), { decode: Number, encode: String }),
        },
      } as const);

      const parsed = Schema.parse(amountInput("42"));
      expect(parsed.customFields?.amount?.value).toBe(42);
      // Runtime encode works on both bases. The unversioned branch types its encode
      // result's customFields as unknown, so read it through a narrow cast here; typed
      // encode access on generated bases is covered in the typing tests above.
      const encoded = Schema.encode(parsed) as {
        customFields?: Record<string, { value?: unknown } | undefined>;
      };
      expect(encoded.customFields?.amount?.value).toBe("42");
    });

    it("reports an invalid value at customFields.<key>.value on the generated base", () => {
      const Schema = withCustomFields(V06.AwdRecipientIndividualSchema, {
        amount: { fieldType: "number", value: z.number() },
      } as const);

      const result = Schema.safeParse(amountInput("not a number"));
      expect(result.success).toBe(false);
      expect(result.error?.issues[0]?.path).toEqual(["customFields", "amount", "value"]);
    });
  });
});
