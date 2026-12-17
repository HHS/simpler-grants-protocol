/**
 * Helpers for reading model examples from the published, versioned OpenAPI
 * specs in `website/public/openapi/`.
 */

import * as yaml from "js-yaml";
import * as fs from "fs";
import * as path from "path";

const OPENAPI_DIR = path.resolve(import.meta.dirname, "../../../../website/public/openapi");

export type OpenApiSpec = {
  components: { schemas: Record<string, { example?: Record<string, unknown> }> };
};

/** Reads a model's example from the published OpenAPI spec for a version, e.g. `("0.5.0", "FormBase")`. */
export function loadExample(version: string, model: string): Record<string, unknown> {
  const file = path.join(OPENAPI_DIR, `openapi.${version}.yaml`);
  const spec = yaml.load(fs.readFileSync(file, "utf8")) as OpenApiSpec;
  const example = spec.components.schemas[`CommonGrants.Models.${model}`].example;
  if (!example) throw new Error(`No ${model} example in openapi.${version}.yaml`);
  return example;
}

/** Returns a shallow copy of a record without the given key. */
export function without(record: Record<string, unknown>, key: string): Record<string, unknown> {
  const copy = { ...record };
  delete copy[key];
  return copy;
}
