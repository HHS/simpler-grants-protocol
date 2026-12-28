/**
 * Provides the `definePlugin()` utility function.
 *
 * @module @common-grants/sdk/extensions
 */

import { z } from "zod";
import type {
  ExtensibleSchemaName,
  HasCustomFields,
  CustomFieldSpec,
  SchemaInput,
  SchemaMappings,
  PluginMeta,
  PluginRoutes,
  TransformResult,
  TransformSlotName,
  TransformOnlySchemaInput,
} from "./types.js";
import { EXTENSIBLE_SCHEMA_MAP, TRANSFORM_SLOT_NAMES, TransformError } from "./types.js";
import { withCustomFields, type WithCustomFieldsResult } from "./with-custom-fields.js";
import { buildTransforms } from "./transforms.js";
import { validateRoutes } from "./custom-filters.js";
import { buildClientForPlugin } from "../client/resources/builder.js";
import type { BuiltClient } from "../client/resources/builder.js";
import type { ClientConfig } from "../client/config.js";
import type { AuthMethod } from "../client/auth.js";
import type { ProtocolVersion } from "../migrations/types.js";

// ############################################################################
// Public types - PluginSchemasInput, DefinePluginOptions, Plugin
// ############################################################################

/**
 * Per-object schemas input keyed by model name.
 *
 * Extensible models (`ExtensibleSchemaName`) take hand-written or
 * `buildTransforms()`-generated `toCommon` / `fromCommon` callables, an optional
 * `sourceSchema`, and optional `customFields` specs. Transform-only slots
 * (`TransformSlotName`) take a `TransformOnlySchemaInput`. Passed as
 * `DefinePluginOptions.schemas`.
 */
export type PluginSchemasInput = Partial<Record<ExtensibleSchemaName, SchemaInput>> &
  Partial<Record<TransformSlotName, TransformOnlySchemaInput>>;

/**
 * Maps any key of `T` outside the known slot names to `never`, rejecting it at
 * compile time. Index-signature inputs pass through so wide records still compile.
 */
type NoUnknownSlots<T> = string extends keyof T
  ? T
  : T & Record<Exclude<keyof T, keyof PluginSchemasInput>, never>;

/**
 * Options for `definePlugin()`.
 *
 * `schemas` is the single surface for all per-object declarations: custom
 * fields, source schema, declarative `mappings`, and explicit transform
 * callables. Inputs are declarative wherever possible; explicit callables are
 * available when custom code-driven logic is needed.
 *
 * Structured as an options object for forward-compatibility with future
 * properties like `namespace`.
 */
export interface DefinePluginOptions<T extends PluginSchemasInput = PluginSchemasInput> {
  /** Optional plugin identity and capability declaration. */
  meta?: PluginMeta;
  /**
   * Protocol version the plugin is bound to (ADR 0033). Mirrored onto
   * `meta.protocolVersion` when `meta` is supplied; `meta` is never created
   * for it. May instead be given as `meta.protocolVersion`.
   */
  protocolVersion?: ProtocolVersion;
  /**
   * Per-object input — `sourceSchema`, `customFields` specs, declarative
   * `mappings`, and `toCommon` / `fromCommon` callables — for each extensible model.
   * Transform-only slots (`Organization`, `Competition`) instead take a
   * `TransformOnlySchemaInput` with an author-supplied `commonSchema`.
   *
   * `definePlugin()` compiles this into runtime schemas: `commonSchema` is built via
   * `withCustomFields()` when `customFields` are declared; `toCommon` / `fromCommon`
   * are auto-wired from `schemas[Name].mappings` when `mappings` is used. Providing
   * both `mappings` and explicit callables is a runtime error.
   */
  schemas?: T;
  /**
   * Route-keyed custom filter declarations.
   *
   * Passed through unchanged to `Plugin.routes`. Filters attach to resource
   * methods (e.g. `opportunities.search.filters`), not to a schema key — because
   * filters vary asymmetrically across methods.
   *
   * Registration-time validation (`validateRoutes`) and call-time classification
   * (`classifyFilters`) consume these declarations.
   *
   * @example
   * ```typescript
   * definePlugin({
   *   routes: {
   *     opportunities: {
   *       search: {
   *         filters: {
   *           agency: { filterType: "stringArray" },
   *         },
   *       },
   *     },
   *   },
   * } as const)
   * ```
   */
  routes?: PluginRoutes;
}

/**
 * Configuration object returned by `definePlugin()`.
 *
 * - `schemas` — per-object compiled output: `commonSchema` (extended Zod schema),
 *   `sourceSchema`, `toCommon`, and `fromCommon` for each extensible model, plus
 *   each declared transform-only slot (`Organization`, `Competition`)
 * - `meta` — plugin identity passed through from options
 * - `protocolVersion`: the protocol version the plugin is bound to, if declared
 * - `routes` — route-keyed custom filter declarations; when defined `as const`, the
 *   literal `filterType` values are preserved so that `TypedConsumerFilters`
 *   can narrow call-site filter keys, operators, and value shapes.
 *
 * The second generic parameter `TRoutes` captures the literal routes type when the
 * caller uses `as const`. Callers that do not care about typed narrowing can ignore it
 * (the default is `PluginRoutes`).
 */
export interface Plugin<
  T extends PluginSchemasInput = PluginSchemasInput,
  TRoutes extends PluginRoutes = PluginRoutes,
> {
  schemas: PluginSchemas<T>;
  meta?: PluginMeta;
  /** Protocol version the plugin is bound to, if declared. */
  protocolVersion?: ProtocolVersion;
  /** Route-keyed custom filter declarations, passed through unchanged from `DefinePluginOptions.routes`. */
  routes?: TRoutes;
  /**
   * Builds a client pre-bound to this plugin: responses parse with the plugin's
   * compiled schemas by default, and `search({ filters })` types the registered
   * filter names — no constructor `routes` or per-call `schema` needed.
   */
  getClient(config?: ClientConfig & { auth?: AuthMethod }): BuiltClient<T, TRoutes>;
}

/**
 * Narrows `protocolVersion` on a `definePlugin()` result to the literal version
 * passed in, so `withMigration()` can tell which end of a step the plugin is at.
 * Adds nothing when no version is passed, since one may still come from `meta`.
 */
export type PluginProtocolVersion<V extends ProtocolVersion | undefined> = [V] extends [
  ProtocolVersion,
]
  ? { protocolVersion: V }
  : unknown;

// ############################################################################
// Internal helper - wrapWithSchemaValidation
// ############################################################################

/**
 * Wrap a transform callable to validate its output against a Zod schema.
 *
 * If the callable returns errors, those are returned unchanged. Otherwise the
 * output is passed through `schema.safeParse()`; any Zod issues are flattened
 * into `TransformResult.errors`.
 *
 * @internal
 */
function wrapWithSchemaValidation<TIn, TOut>(
  fn: (input: TIn) => TransformResult<TOut>,
  // `any` lets this accept schemas with .transform() whose input type differs
  // from the output type. `unknown` would reject those valid schemas here.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  schema: z.ZodType<TOut, any>
): (input: TIn) => TransformResult<TOut> {
  return (input: TIn): TransformResult<TOut> => {
    const result = fn(input);
    if (result.errors.length > 0) return result;
    const parsed = schema.safeParse(result.result);
    if (parsed.success) return { result: parsed.data, errors: [] };
    const errors = parsed.error.issues.map(issue => {
      const path = issue.path.length > 0 ? issue.path.map(p => String(p)).join(".") : undefined;
      return new TransformError(issue.message, { path });
    });
    return { result: result.result, errors };
  };
}

// ############################################################################
// Public function - definePlugin()
// ############################################################################

/**
 * Creates a `Plugin` from the given options.
 *
 * Iterates over extensible schemas. For each model, looks up `customFields`
 * specs from `schemas[name].customFields`. When specs are present, applies
 * `withCustomFields()` to produce a typed `commonSchema`; otherwise the base
 * schema passes through unchanged. The per-object result is wrapped under
 * `.commonSchema` alongside any `sourceSchema`, `toCommon`, and `fromCommon` provided.
 * Declared transform-only slots are then compiled from their author-supplied
 * `commonSchema` and `sourceSchema`, with both transform outputs validated.
 *
 * @param options - Options containing `schemas` (per-object input), optional `meta`, and optional `protocolVersion`
 * @returns A `Plugin` with `.schemas`, optional `.meta`, and optional `.protocolVersion` (typed as the literal version passed in)
 *
 * @example
 * ```typescript
 * const plugin = definePlugin({
 *   schemas: {
 *     Opportunity: {
 *       customFields: {
 *         legacyId: { fieldType: "string" },
 *         category: { fieldType: "string", description: "Grant category" },
 *       },
 *       toCommon,
 *       fromCommon,
 *     },
 *   },
 * } as const);
 *
 * // Access the extended Zod schema:
 * const opp = plugin.schemas.Opportunity.commonSchema.parse(rawData);
 * // Access the transform callables:
 * const result = plugin.schemas.Opportunity.toCommon?.(sourceData);
 * ```
 */
export function definePlugin<
  const T extends PluginSchemasInput,
  const TRoutes extends PluginRoutes = PluginRoutes,
  const V extends ProtocolVersion | undefined = undefined,
>(
  options: Omit<DefinePluginOptions<T>, "protocolVersion"> & {
    schemas?: NoUnknownSlots<T>;
    routes?: TRoutes;
    protocolVersion?: V;
  }
): Plugin<T, TRoutes> & PluginProtocolVersion<V> {
  const { meta, schemas: schemasInput, routes } = options;

  if (
    options.protocolVersion !== undefined &&
    meta?.protocolVersion !== undefined &&
    options.protocolVersion !== meta.protocolVersion
  ) {
    throw new Error(
      `definePlugin: protocolVersion "${options.protocolVersion}" conflicts with ` +
        `meta.protocolVersion "${meta.protocolVersion}".`
    );
  }
  const protocolVersion = options.protocolVersion ?? meta?.protocolVersion;

  // Runtime backstop for plain-JS authors: a misspelled route or an invalid
  // filter registration throws here, at the definition site.
  if (routes) validateRoutes(routes);

  const schemas: Record<string, object> = {};

  for (const [name, extensibleSchema] of Object.entries(EXTENSIBLE_SCHEMA_MAP) as [
    ExtensibleSchemaName,
    HasCustomFields,
  ][]) {
    const specs = schemasInput?.[name]?.customFields;
    const commonSchema =
      specs && Object.keys(specs).length > 0
        ? withCustomFields(extensibleSchema, specs)
        : extensibleSchema;

    const explicitToCommon = schemasInput?.[name]?.toCommon;
    const explicitFromCommon = schemasInput?.[name]?.fromCommon;
    const mappings = schemasInput?.[name]?.mappings;
    const sourceSchema = schemasInput?.[name]?.sourceSchema;

    // XOR: providing both mappings AND explicit callables is an error.
    const hasMappings = mappings !== undefined;
    const hasCallables = explicitToCommon !== undefined || explicitFromCommon !== undefined;
    if (hasMappings && hasCallables) {
      throw new Error(
        `definePlugin: ${name} cannot specify both mappings and explicit toCommon/fromCommon. ` +
          `Use mappings for declarative transforms or provide explicit callables, not both.`
      );
    }

    let toCommon = explicitToCommon;
    let fromCommon = explicitFromCommon;

    if (hasMappings) {
      // Mappings path: validate both directions are present, then auto-wire.
      if (mappings!.toCommon === undefined) {
        throw new Error(
          `definePlugin: ${name}.mappings.toCommon is required when auto-generating transforms. ` +
            `Either provide both mapping directions or pass explicit toCommon/fromCommon callables.`
        );
      }
      if (mappings!.fromCommon === undefined) {
        throw new Error(
          `definePlugin: ${name}.mappings.fromCommon is required when auto-generating transforms. ` +
            `Either provide both mapping directions or pass explicit toCommon/fromCommon callables.`
        );
      }
      // Pass `commonSchema` so validateOutputPaths runs against the fully-resolved
      // schema (base or extended with customFields). This catches typo'd output keys
      // at definition time rather than at first invocation.
      const built = buildTransforms(
        mappings!.toCommon,
        mappings!.fromCommon,
        undefined,
        commonSchema,
        sourceSchema
      );
      // The specific (TSource, TCommon) types for this entry were erased when it
      // was stored in PluginSchemasInput above. Cast needed so the compiled transform
      // can be assigned back to the schema entry's callable slots.
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      toCommon = built.toCommon as any;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      fromCommon = built.fromCommon as any;
    } else if (hasCallables) {
      // Explicit callables path: validate each direction's output. toCommon is
      // checked against the commonSchema and fromCommon against the sourceSchema
      if (toCommon !== undefined) {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        toCommon = wrapWithSchemaValidation(toCommon as any, commonSchema as any) as any;
      }
      if (fromCommon !== undefined) {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        fromCommon = wrapWithSchemaValidation(fromCommon as any, sourceSchema as any) as any;
      }
    }

    schemas[name] = {
      commonSchema,
      sourceSchema,
      // Keep customFields and mappings on the compiled entry so consumers can
      // inspect what was used to build the schema and transforms.
      customFields: specs && Object.keys(specs).length > 0 ? specs : undefined,
      mappings: hasMappings ? mappings : undefined,
      toCommon,
      fromCommon,
    };
  }

  // Transform-only slots have no base schema, so only declared entries are compiled.
  for (const name of TRANSFORM_SLOT_NAMES) {
    const entry = schemasInput?.[name];
    if (entry === undefined) continue;
    // Runtime backstop for plain-JS authors; the input type already enforces this shape.
    if (
      entry.customFields !== undefined ||
      entry.mappings !== undefined ||
      entry.sourceSchema === undefined ||
      entry.commonSchema === undefined ||
      typeof entry.toCommon !== "function" ||
      typeof entry.fromCommon !== "function"
    ) {
      throw new Error(
        `definePlugin: ${name} is a transform-only slot. ` +
          `Provide sourceSchema, commonSchema, toCommon, and fromCommon, without customFields or mappings.`
      );
    }
    const { sourceSchema, commonSchema } = entry;
    schemas[name] = {
      commonSchema,
      sourceSchema,
      toCommon: wrapWithSchemaValidation(entry.toCommon, commonSchema),
      fromCommon: wrapWithSchemaValidation(entry.fromCommon, sourceSchema),
    };
  }

  // Cast is safe — the runtime loop mirrors the PluginSchemas<T> mapped type,
  // but TypeScript can't verify that from the dynamic Object.entries() iteration.
  // The second generic TRoutes preserves the literal routes type from `as const` calls.
  const plugin = {
    schemas,
    // Copy rather than mutate so the caller's meta object stays unchanged.
    meta:
      meta && protocolVersion !== undefined && meta.protocolVersion === undefined
        ? { ...meta, protocolVersion }
        : meta,
    protocolVersion,
    routes,
    getClient(config?: ClientConfig & { auth?: AuthMethod }) {
      return buildClientForPlugin(plugin, config);
    },
  } as Plugin<T, TRoutes>;
  return plugin as Plugin<T, TRoutes> & PluginProtocolVersion<V>;
}

// ############################################################################
// Internal - type inference utilities
// ############################################################################

/** Looks up the base Zod schema for an extensible model name. */
type BaseZodSchema<K extends ExtensibleSchemaName> = (typeof EXTENSIBLE_SCHEMA_MAP)[K];

/**
 * Extracts the `customFields` record from `T[K]`, or `never` if absent.
 *
 * Used to feed the custom-fields spec into `WithCustomFieldsResult` while
 * keeping the base schema as the fallback when no specs are declared.
 */
type ExtractCustomFields<
  K extends ExtensibleSchemaName,
  T extends PluginSchemasInput,
> = K extends keyof T
  ? NonNullable<T[K]> extends { customFields?: infer CF }
    ? CF extends Record<string, CustomFieldSpec>
      ? CF
      : never
    : never
  : never;

/** Resolves the `commonSchema` Zod schema for a single model. */
type ResolveCommonSchema<K extends ExtensibleSchemaName, T extends PluginSchemasInput> = [
  ExtractCustomFields<K, T>,
] extends [never]
  ? BaseZodSchema<K>
  : WithCustomFieldsResult<BaseZodSchema<K>, ExtractCustomFields<K, T>>;

/**
 * Returns `true` when `T[K]` has transforms: either a `mappings` entry or an
 * explicit `toCommon` callable. Used to produce the right callable type on the
 * compiled output — the input's `toCommon` is `never` in the mappings branch
 * of the `SchemaInput` XOR union, so we cannot just read `T[K]["toCommon"]`
 * directly for mappings-based entries.
 */
type EntryHasTransforms<
  K extends ExtensibleSchemaName,
  T extends PluginSchemasInput,
> = K extends keyof T
  ? NonNullable<T[K]> extends { mappings: SchemaMappings }
    ? true
    : // eslint-disable-next-line @typescript-eslint/no-explicit-any
      NonNullable<T[K]> extends { toCommon: (...args: any[]) => any }
      ? true
      : false
  : false;

/**
 * Extracts the source `TSource` from the entry's `sourceSchema`, or `unknown`.
 */
type ExtractSourceType<
  K extends ExtensibleSchemaName,
  T extends PluginSchemasInput,
> = K extends keyof T
  ? NonNullable<T[K]>["sourceSchema"] extends z.ZodType<infer S>
    ? S
    : unknown
  : unknown;

/** Compiled `plugin.schemas`: every extensible model plus each declared transform-only slot. */
type PluginSchemas<T extends PluginSchemasInput> = ExtensibleSchemas<T> & TransformSlotSchemas<T>;

/** Reads the output type of the Zod schema stored at `T[K][P]`, or `unknown`. */
type SlotSchemaType<T, K extends keyof T, P extends "sourceSchema" | "commonSchema"> =
  NonNullable<T[K]> extends { [Q in P]: z.ZodType<infer O> } ? O : unknown;

/**
 * Maps each declared transform-only slot to its compiled output. Key remapping
 * over `keyof T` keeps undeclared slots off the type entirely.
 */
type TransformSlotSchemas<T extends PluginSchemasInput> = {
  [K in keyof T as K extends TransformSlotName ? K : never]: {
    commonSchema: NonNullable<T[K]> extends { commonSchema: infer S } ? S : never;
    sourceSchema: NonNullable<T[K]> extends { sourceSchema: infer S } ? S : never;
    toCommon: (
      source: SlotSchemaType<T, K, "sourceSchema">
    ) => TransformResult<SlotSchemaType<T, K, "commonSchema">>;
    fromCommon: (
      common: SlotSchemaType<T, K, "commonSchema">
    ) => TransformResult<SlotSchemaType<T, K, "sourceSchema">>;
  };
};

/**
 * Maps each extensible model to its compiled per-object output.
 *
 * When the entry has transforms (mappings or explicit callables), both
 * `toCommon` and `fromCommon` are present and callable. When it is schema-only
 * (no transforms configured) they are absent. `customFields` and `mappings`
 * are kept for consumer inspection regardless of which path was used.
 */
type ExtensibleSchemas<T extends PluginSchemasInput> = {
  [K in ExtensibleSchemaName]: EntryHasTransforms<K, T> extends true
    ? {
        commonSchema: ResolveCommonSchema<K, T>;
        sourceSchema: K extends keyof T ? NonNullable<T[K]>["sourceSchema"] : undefined;
        customFields: K extends keyof T ? NonNullable<T[K]>["customFields"] : undefined;
        mappings: K extends keyof T ? NonNullable<T[K]>["mappings"] : undefined;
        toCommon: (
          source: ExtractSourceType<K, T>
        ) => TransformResult<z.infer<ResolveCommonSchema<K, T>>>;
        fromCommon: (
          common: z.infer<ResolveCommonSchema<K, T>>
        ) => TransformResult<ExtractSourceType<K, T>>;
      }
    : {
        commonSchema: ResolveCommonSchema<K, T>;
        sourceSchema?: undefined;
        customFields: K extends keyof T ? NonNullable<T[K]>["customFields"] : undefined;
        mappings?: undefined;
        toCommon?: undefined;
        fromCommon?: undefined;
      };
};
