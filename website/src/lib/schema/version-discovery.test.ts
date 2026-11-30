import { describe, it, expect, beforeAll, afterAll } from "vitest";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as yaml from "js-yaml";
import Ajv2020 from "ajv/dist/2020";
import { compile, NodeHost } from "@typespec/compiler";
import { Paths } from "./paths";

/**
 * The `deprecated` map on the version discovery models only accepts protocol
 * versions as keys. The key rule is written as a raw `propertyNames`
 * extension, which the JSON Schema emitter copies as-is, so it must not point
 * at another schema file by name: a `$ref` to `protocolVersion.yaml` isn't
 * rewritten for JSON output, where that file is `protocolVersion.json`. The
 * bundled checks guard the SDK's settings against the same mistake.
 */

const MODELS = ["VersionDiscovery", "OperationVersions"] as const;
const VALID_KEYS = ["0.3.0", "0.10.0"];
const INVALID_KEYS = ["v0.3", "0.3", "00.3.0"];

/** A discovery document that is valid apart from its `deprecated` key */
const withDeprecatedKey = (key: string) => ({
  versions: ["0.3.0"],
  defaultVersion: "0.3.0",
  deprecated: { [key]: { deprecation: "2026-12-01T00:00:00Z" } },
});

const newAjv = () => new Ajv2020({ strict: false, validateFormats: false });

/** Every `propertyNames` value anywhere in a schema tree */
const findPropertyNames = (node: unknown): unknown[] => {
  if (!node || typeof node !== "object") return [];
  const own =
    "propertyNames" in node
      ? [(node as { propertyNames: unknown }).propertyNames]
      : [];
  return [...own, ...Object.values(node).flatMap(findPropertyNames)];
};

describe("version discovery deprecated keys in the published schemas", () => {
  const ajv = newAjv();
  for (const file of fs.readdirSync(Paths.SCHEMAS_DIR)) {
    if (!file.endsWith(".yaml")) continue;
    const schema = yaml.load(
      fs.readFileSync(path.join(Paths.SCHEMAS_DIR, file), "utf-8"),
    ) as { $id?: string };
    ajv.addSchema(schema, schema.$id ?? file);
  }

  for (const model of MODELS) {
    const validate = ajv.getSchema(`${model}.yaml`)!;

    it.each(VALID_KEYS)(`${model} accepts the key %s`, (key) => {
      expect(
        validate(withDeprecatedKey(key)),
        JSON.stringify(validate.errors),
      ).toBe(true);
    });

    it.each(INVALID_KEYS)(`${model} rejects the key %s`, (key) => {
      expect(validate(withDeprecatedKey(key))).toBe(false);
    });
  }
});

describe("version discovery deprecated keys in other emitter modes", () => {
  let outDir: string;
  let bundle: { $defs: Record<string, unknown> };
  let jsonFiles: Record<string, unknown>;

  /** Compiles the core library with the JSON Schema emitter and the given options */
  const emit = async (name: string, options: Record<string, unknown>) => {
    const dir = path.join(outDir, name);
    const program = await compile(
      NodeHost,
      path.join(Paths.TYPESPEC_SOURCE_DIR, "main.tsp"),
      {
        emit: ["@typespec/json-schema"],
        options: {
          "@typespec/json-schema": { ...options, "emitter-output-dir": dir },
        },
      },
    );
    const errors = program.diagnostics.filter((d) => d.severity === "error");
    expect(errors.map((d) => d.message)).toEqual([]);
    return dir;
  };

  beforeAll(async () => {
    outDir = fs.mkdtempSync(path.join(os.tmpdir(), "cg-version-discovery-"));

    // The SDK's settings (lib/ts-sdk/tspconfig.yaml)
    const bundled = await emit("bundled", {
      bundleId: "schemas.yaml",
      "seal-object-schemas": true,
    });
    bundle = yaml.load(
      fs.readFileSync(path.join(bundled, "schemas.yaml"), "utf-8"),
    ) as typeof bundle;

    const json = await emit("json", { "file-type": "json" });
    jsonFiles = Object.fromEntries(
      fs
        .readdirSync(json)
        .map((file) => [
          file,
          JSON.parse(fs.readFileSync(path.join(json, file), "utf-8")),
        ]),
    );
  }, 120_000);

  afterAll(() => {
    if (outDir) fs.rmSync(outDir, { recursive: true, force: true });
  });

  it("emits no .yaml $ref under propertyNames when bundled", () => {
    const refs = findPropertyNames(bundle).filter((schema) =>
      JSON.stringify(schema).includes(".yaml"),
    );
    expect(refs).toEqual([]);
  });

  it("emits no .yaml $ref under propertyNames in JSON mode", () => {
    const refs = findPropertyNames(jsonFiles).filter((schema) =>
      JSON.stringify(schema).includes(".yaml"),
    );
    expect(refs).toEqual([]);
  });

  for (const model of MODELS) {
    it(`${model} validates from the bundle alone`, () => {
      const ajv = newAjv();
      ajv.addSchema(bundle);
      const validate = ajv.getSchema(`schemas.yaml#/$defs/${model}`)!;
      expect(validate(withDeprecatedKey("0.3.0"))).toBe(true);
      expect(validate(withDeprecatedKey("v0.3"))).toBe(false);
    });

    it(`${model} validates from the JSON files`, () => {
      const ajv = newAjv();
      for (const schema of Object.values(jsonFiles)) {
        ajv.addSchema(schema as object);
      }
      const validate = ajv.getSchema(`${model}.json`)!;
      expect(validate(withDeprecatedKey("0.3.0"))).toBe(true);
      expect(validate(withDeprecatedKey("v0.3"))).toBe(false);
    });
  }
});
