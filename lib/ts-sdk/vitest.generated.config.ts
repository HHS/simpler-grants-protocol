/**
 * Runs the test suite against the generated v0.5.0 schemas instead of the
 * hand-written ones in src/schemas/zod/.
 *
 * Every import of a hand-written schema module (by any path) resolves to a shim.
 * The shim re-exports the hand-written module, then replaces each schema that has a
 * generated counterpart. Schemas with no counterpart (SDK-only route wrappers,
 * date-time helpers) stay hand-written, but they're built from the generated ones
 * they import.
 *
 * Run `pnpm run sdkgen` first; it writes tsp-output/typespec-sdkgen-zod/.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { defineConfig, mergeConfig, type Plugin } from "vitest/config";
import baseConfig from "./vitest.config";

const handWrittenDir = path.resolve(import.meta.dirname, "src/schemas/zod");
const generatedModule = path.resolve(
  import.meta.dirname,
  "tsp-output/typespec-sdkgen-zod/v0_5_0/index.ts"
);
const SHIM_PREFIX = "\0generated-schemas:";

/** Hand-written names whose generated counterpart is spelled differently. */
const RENAMES: Record<string, string> = {
  ISODateSchema: "IsoDateSchema",
  ISOTimeSchema: "IsoTimeSchema",
  SamUeiSchema: "SamUEISchema",
  // The hand-written factories take the generated template's name; the generated
  // name without `T` is the template's non-generic instance.
  OkSchema: "OkTSchema",
  PaginatedSchema: "PaginatedTSchema",
  SortedSchema: "SortedTSchema",
  FilteredSchema: "FilteredTSchema",
  CreatedSchema: "CreatedTSchema",
};

function generatedName(handWritten: string): string {
  return RENAMES[handWritten] ?? handWritten.replace(/Enum$/, "Schema");
}

function exportedConsts(file: string): string[] {
  const source = readFileSync(file, "utf8");
  return [...source.matchAll(/^export const (\w+)/gm)].map(m => m[1]);
}

const generatedNames = new Set(exportedConsts(generatedModule));

function generatedSchemas(): Plugin {
  return {
    name: "generated-schemas",
    enforce: "pre",
    async resolveId(source, importer) {
      if (!importer || importer.startsWith(SHIM_PREFIX)) return null;
      const resolved = await this.resolve(source, importer, { skipSelf: true });
      const file = resolved?.id.split("?")[0];
      if (!file || path.dirname(file) !== handWrittenDir || path.basename(file) === "index.ts") {
        return null;
      }
      return SHIM_PREFIX + file;
    },
    load(id) {
      if (!id.startsWith(SHIM_PREFIX)) return null;
      const file = id.slice(SHIM_PREFIX.length);
      const lines = [`export * from ${JSON.stringify(file)};`];
      for (const name of exportedConsts(file)) {
        const target = generatedName(name);
        if (!generatedNames.has(target)) continue;
        lines.push(`export { ${target} as ${name} } from ${JSON.stringify(generatedModule)};`);
      }
      return lines.join("\n");
    },
  };
}

export default mergeConfig(
  baseConfig,
  defineConfig({
    plugins: [generatedSchemas()],
    test: { coverage: { enabled: false } },
  })
);
