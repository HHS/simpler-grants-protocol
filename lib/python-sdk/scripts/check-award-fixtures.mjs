#!/usr/bin/env node
/**
 * Validates serialized Python award fixtures against the emitted Core JSON Schemas.
 *
 * This is the independent oracle for the Python award models: it never looks at
 * Pydantic's own generated schema. Each fixture case names an emitted schema `$id`,
 * the wire JSON a Python model produced (or an explicit invalid control), and the
 * expected result:
 *
 *   [{ "name": "...", "schemaId": "AwardBase.yaml", "data": {...}, "expect": "valid" }]
 *
 * `expect` is one of:
 * - `valid` / `invalid`: the strict, unmodified emitted schemas must agree.
 * - `plain-time`: a documented upstream discrepancy. Core declares `isoTime` as a
 *   plain (zone-less) clock time, but the emitted `format: time` is RFC 3339
 *   full-time, which requires an offset. The case must FAIL strict validation and
 *   PASS a second validator whose only change is a plain-time `time` format.
 *
 * Usage:
 *   node check-award-fixtures.mjs --schemas <dir of emitted *.yaml> \
 *     --fixtures <cases.json> [--route-schemas <TypeSpec bundle schemas.yaml>]
 *
 * The route bundle (lib/ts-sdk tsp-output) supplies only the concrete award route
 * adapters; any `$id` already loaded from --schemas wins, so award models are always
 * checked against the pinned public schemas.
 *
 * AJV, ajv-formats and js-yaml resolve through the TS SDK's existing locked
 * dev dependencies, so this script adds no dependency of its own.
 */

import { createRequire } from "node:module";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { addEnforcedFormats, compiledSchema, makeFail, runCases } from "./fixture-oracle.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(resolve(here, "../../ts-sdk/package.json"));

const fail = makeFail("check-award-fixtures");

let Ajv2020, addFormats, yaml;
try {
  ({ Ajv2020 } = require("ajv/dist/2020.js"));
  addFormats = require("ajv-formats");
  yaml = require("js-yaml");
} catch (err) {
  fail(
    `cannot load AJV/ajv-formats/js-yaml from lib/ts-sdk (${err.message}). ` +
      "Install them with `pnpm --filter @common-grants/sdk... install --frozen-lockfile`."
  );
}

const { values: args } = parseArgs({
  options: {
    schemas: { type: "string" },
    fixtures: { type: "string" },
    "route-schemas": { type: "string" },
  },
});
if (!args.schemas || !args.fixtures) {
  fail("--schemas and --fixtures are required");
}

function loadSchemas() {
  if (!existsSync(args.schemas)) fail(`schema directory not found: ${args.schemas}`);
  const byId = new Map();
  for (const file of readdirSync(args.schemas).filter(f => f.endsWith(".yaml"))) {
    const schema = yaml.load(readFileSync(join(args.schemas, file), "utf-8"));
    byId.set(schema.$id ?? file, schema);
  }
  if (byId.size === 0) fail(`no *.yaml schemas in ${args.schemas}`);
  const routeBundle = args["route-schemas"];
  if (routeBundle) {
    if (!existsSync(routeBundle)) fail(`route schema bundle not found: ${routeBundle}`);
    const { $defs = {} } = yaml.load(readFileSync(routeBundle, "utf-8"));
    for (const [name, schema] of Object.entries($defs)) {
      const id = schema.$id ?? name;
      if (!byId.has(id)) byId.set(id, schema);
    }
  }
  return byId;
}

function buildAjv(schemas, { plainTime = false } = {}) {
  const ajv = new Ajv2020({ allErrors: true, strict: false, validateFormats: true });
  addEnforcedFormats(ajv, addFormats, fail, { plainTime });
  for (const [id, schema] of schemas) ajv.addSchema(schema, id);
  return ajv;
}

const schemas = loadSchemas();
const strict = buildAjv(schemas);
const sourceAligned = buildAjv(schemas, { plainTime: true });

runCases(args.fixtures, fail, {
  isWellFormed: c => typeof c.name === "string" && typeof c.schemaId === "string" && "data" in c,
  validatorFor: (c, { plainTime }) =>
    compiledSchema(plainTime ? sourceAligned : strict, c.schemaId, fail),
  target: c => c.schemaId,
});
