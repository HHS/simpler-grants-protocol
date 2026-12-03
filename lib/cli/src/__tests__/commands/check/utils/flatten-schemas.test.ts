import { vi } from "vitest";
import { deepFlattenAllOf } from "../../../../commands/check/utils/flatten-schemas";
import { OpenAPIV3 } from "openapi-types";

describe("Schema Flattening", () => {
  // ############################################################
  // Root level allOf flattening
  // ############################################################

  it("should flatten allOf schemas at the root level", () => {
    // Arrange - Create schema with allOf at root level
    const schema: OpenAPIV3.SchemaObject = {
      allOf: [
        {
          type: "object",
          properties: {
            name: { type: "string" },
          },
        },
        {
          type: "object",
          properties: {
            age: { type: "number" },
          },
        },
      ],
    };

    // Act
    const flattened = deepFlattenAllOf(schema);

    // Assert - Properties from both schemas should be merged
    expect(flattened.type).toBe("object");
    expect(flattened.properties).toEqual({
      name: { type: "string" },
      age: { type: "number" },
    });
  });

  // ############################################################
  // Nested object allOf flattening
  // ############################################################

  it("should flatten allOf schemas in a nested object", () => {
    // Arrange - Create schema with allOf in nested property
    const schema: OpenAPIV3.SchemaObject = {
      type: "object",
      properties: {
        user: {
          allOf: [
            {
              type: "object",
              properties: {
                name: { type: "string" },
              },
            },
            {
              type: "object",
              properties: {
                age: { type: "number" },
              },
            },
          ],
        } as OpenAPIV3.SchemaObject,
      },
    };

    // Act
    const flattened = deepFlattenAllOf(schema);

    // Assert - Nested allOf should be flattened
    const userSchema = flattened.properties?.user as OpenAPIV3.SchemaObject;
    expect(userSchema).toBeDefined();
    expect(userSchema.type).toBe("object");
    expect(userSchema.properties).toEqual({
      name: { type: "string" },
      age: { type: "number" },
    });
  });

  // ############################################################
  // Array allOf flattening
  // ############################################################

  it("should flatten allOf schemas in an array", () => {
    // Arrange - Create schema with allOf in array items
    const schema: OpenAPIV3.ArraySchemaObject = {
      type: "array",
      items: {
        allOf: [
          {
            type: "object",
            properties: {
              name: { type: "string" },
            },
          },
          {
            type: "object",
            properties: {
              age: { type: "number" },
            },
          },
        ],
      } as OpenAPIV3.SchemaObject,
    };

    // Act
    const flattened = deepFlattenAllOf(schema) as OpenAPIV3.ArraySchemaObject;

    // Assert - Array items should have flattened schema
    expect(flattened.type).toBe("array");
    expect(flattened.items).toBeDefined();
    const itemSchema = flattened.items as OpenAPIV3.SchemaObject;
    expect(itemSchema.type).toBe("object");
    expect(itemSchema.properties).toEqual({
      name: { type: "string" },
      age: { type: "number" },
    });
  });

  // ############################################################
  // Deeply nested array allOf flattening
  // ############################################################

  it("should flatten allOf schemas in a nested array", () => {
    // Arrange - Create schema with allOf in deeply nested array
    const schema: OpenAPIV3.SchemaObject = {
      type: "object",
      properties: {
        users: {
          type: "array",
          items: {
            allOf: [
              {
                type: "object",
                properties: {
                  name: { type: "string" },
                },
              },
              {
                type: "object",
                properties: {
                  contacts: {
                    type: "array",
                    items: {
                      allOf: [
                        {
                          type: "object",
                          properties: {
                            email: { type: "string" },
                          },
                        },
                        {
                          type: "object",
                          properties: {
                            phone: { type: "string" },
                          },
                        },
                      ],
                    } as OpenAPIV3.SchemaObject,
                  } as OpenAPIV3.ArraySchemaObject,
                },
              },
            ],
          } as OpenAPIV3.SchemaObject,
        } as OpenAPIV3.ArraySchemaObject,
      },
    };

    // Act
    const flattened = deepFlattenAllOf(schema);

    // Assert - Both levels of nested arrays should have flattened schemas
    const usersArray = flattened.properties?.users as OpenAPIV3.ArraySchemaObject;
    const userSchema = usersArray.items as OpenAPIV3.SchemaObject;
    const contactsArray = userSchema.properties?.contacts as OpenAPIV3.ArraySchemaObject;
    const contactSchema = contactsArray.items as OpenAPIV3.SchemaObject;

    // Check user schema
    expect(userSchema.type).toBe("object");
    expect(userSchema.properties?.name).toEqual({ type: "string" });

    // Check contact schema
    expect(contactSchema.type).toBe("object");
    expect(contactSchema.properties).toEqual({
      email: { type: "string" },
      phone: { type: "string" },
    });
  });

  // ############################################################
  // Conflicting example values
  // ############################################################

  it("should flatten allOf schemas whose members have different examples", () => {
    // Arrange - Mirror core v0.5, where a $ref'd model and its wrapper carry different examples
    const mockConsoleWarn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const schema: OpenAPIV3.SchemaObject = {
      allOf: [
        {
          type: "object",
          properties: {
            id: { type: "string" },
          },
          example: { id: "123456789" },
        },
        {
          type: "object",
          properties: {
            name: { type: "string" },
          },
          example: { id: "582345679", name: "Example Org" },
        },
      ],
    };

    // Act
    const flattened = deepFlattenAllOf(schema);

    // Assert - Properties from both members are kept and the first example wins
    expect(flattened.properties).toEqual({
      id: { type: "string" },
      name: { type: "string" },
    });
    expect(flattened.example).toEqual({ id: "123456789" });
    expect(mockConsoleWarn).not.toHaveBeenCalled();
    mockConsoleWarn.mockRestore();
  });

  // ############################################################
  // Integer and number types
  // ############################################################

  it("should merge an inherited integer property narrowed to a number literal", () => {
    // Arrange - Mirror core v0.6, where a version error narrows Error's int32 status to 400
    const mockConsoleWarn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const schema = {
      allOf: [
        {
          type: "object",
          properties: {
            status: { type: "integer", format: "int32", example: 400 },
            message: { type: "string" },
          },
        },
        {
          type: "object",
          properties: {
            status: { type: "number", enum: [400], example: 400 },
            errors: { type: "array", items: {}, minItems: 1 },
          },
        },
      ],
    } as OpenAPIV3.SchemaObject;

    // Act
    const flattened = deepFlattenAllOf(schema);

    // Assert - The narrower integer type wins and Error's message is kept
    const status = flattened.properties?.status as OpenAPIV3.SchemaObject;
    expect(status.type).toBe("integer");
    expect(status.format).toBe("int32");
    expect(status.enum).toEqual([400]);
    expect(flattened.properties?.message).toEqual({ type: "string" });
    expect(flattened.properties?.errors).toBeDefined();
    expect(mockConsoleWarn).not.toHaveBeenCalled();
    mockConsoleWarn.mockRestore();
  });

  it("should merge type lists that share a number or integer type", () => {
    // Arrange - A nullable integer intersected with a number
    const mockConsoleWarn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const schema = {
      allOf: [{ type: ["integer", "null"] }, { type: "number" }],
    } as unknown as OpenAPIV3.SchemaObject;

    // Act
    const flattened = deepFlattenAllOf(schema);

    // Assert
    expect(flattened.type).toBe("integer");
    expect(mockConsoleWarn).not.toHaveBeenCalled();
    mockConsoleWarn.mockRestore();
  });

  it.each([
    ["string", "integer"],
    ["object", "array"],
    ["integer", "boolean"],
  ])("should still refuse to merge %s with %s", (first, second) => {
    // Arrange
    const mockConsoleWarn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const schema = {
      allOf: [
        { properties: { value: { type: first } } },
        { properties: { value: { type: second } } },
      ],
    } as OpenAPIV3.SchemaObject;

    // Act
    const flattened = deepFlattenAllOf(schema);

    // Assert - The merge fails as before instead of silently picking one type
    expect(mockConsoleWarn).toHaveBeenCalledWith(
      "Failed to merge allOf, keeping original schema:",
      expect.objectContaining({
        message: expect.stringContaining(
          'Could not resolve values for path:"properties.value.type"'
        ),
      })
    );
    expect(flattened.properties).toBeUndefined();
    mockConsoleWarn.mockRestore();
  });
});
