#!/usr/bin/env node
/**
 * Validates serialized Python opportunity fixtures against each protocol version's
 * published OpenAPI document (website/public/openapi/openapi.<version>.yaml).
 *
 * This is the independent per-version oracle for the experimental versioned
 * schemas (`common_grants_sdk.experimental.schemas.v0_3` .. `v0_6`): it never looks
 * at Pydantic's own generated schema. Each case names a protocol version, a
 * component schema in that version's document, the wire JSON a Python model
 * produced (or an explicit invalid control), and the expected result:
 *
 *   [{ "name": "...", "version": "0.4.0",
 *      "schemaName": "CommonGrants.Models.OpportunityBase",
 *      "data": {...}, "expect": "valid" }]
 *
 * `expect` is one of:
 * - `valid` / `invalid`: the unmodified published components must agree.
 * - `plain-time`: the documented upstream discrepancy (#1319). Core declares
 *   `isoTime` as a plain (zone-less) clock time, but the emitted `format: time` is
 *   RFC 3339 full-time, which requires an offset. The case must FAIL strict
 *   validation and PASS a second validator whose only change is a plain-time
 *   `time` format.
 *
 * The OpenAPI 3.0 documents carry `example` objects with `$id` keys (FormBase,
 * CompetitionBase), which AJV reads as duplicate schema ids; `example`/`examples`
 * are stripped before the components are registered. Validation keywords are
 * otherwise untouched.
 *
 * Usage:
 *   node check-versioned-opportunity-fixtures.mjs --fixtures <cases.json> \
 *     [--openapi-dir <dir of openapi.<version>.yaml>]
 *
 * AJV, ajv-formats and js-yaml resolve through the TS SDK's existing locked
 * dev dependencies, so this script adds no dependency of its own.
 */

import { createRequire } from "node:module";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { addEnforcedFormats, compiledSchema, makeFail, runCases } from "./fixture-oracle.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(resolve(here, "../../ts-sdk/package.json"));

const fail = makeFail("check-versioned-opportunity-fixtures");

let Ajv, addFormats, yaml;
try {
  Ajv = require("ajv");
  addFormats = require("ajv-formats");
  yaml = require("js-yaml");
} catch (err) {
  fail(
    `cannot load AJV/ajv-formats/js-yaml from lib/ts-sdk (${err.message}). ` +
      "Install them with `pnpm --filter @common-grants/sdk... install --frozen-lockfile`."
  );
}
Ajv = Ajv.default ?? Ajv;
addFormats = addFormats.default ?? addFormats;

const { values: args } = parseArgs({
  options: {
    "openapi-dir": { type: "string", default: resolve(here, "../../../website/public/openapi") },
    fixtures: { type: "string" },
  },
});
if (!args.fixtures) fail("--fixtures is required");

const VERSIONS = new Set(["0.3.0", "0.4.0", "0.5.0", "0.6.0"]);

function stripExamples(node) {
  if (Array.isArray(node)) return node.map(stripExamples);
  if (node === null || typeof node !== "object") return node;
  const out = {};
  for (const [key, value] of Object.entries(node)) {
    if (key === "example" || key === "examples") continue;
    out[key] = stripExamples(value);
  }
  return out;
}

function loadComponents(version) {
  const file = join(args["openapi-dir"], `openapi.${version}.yaml`);
  if (!existsSync(file)) fail(`OpenAPI document not found: ${file}`);
  const spec = yaml.load(readFileSync(file, "utf-8"));
  const schemas = spec?.components?.schemas;
  if (!schemas || Object.keys(schemas).length === 0) fail(`no components.schemas in ${file}`);
  return stripExamples(schemas);
}

function buildAjv(version, schemas, { plainTime = false } = {}) {
  // OpenAPI 3.0 components are draft-04-ish JSON Schema plus `nullable`; AJV's
  // default draft-07 validator reads them, and `nullable` is supported natively.
  const ajv = new Ajv({ allErrors: true, strict: false, validateFormats: true });
  addEnforcedFormats(ajv, addFormats, fail, { plainTime });
  ajv.addSchema({ components: { schemas } }, `openapi-${version}`);
  return ajv;
}

const ajvs = new Map();
function validatorFor(version, schemaName, { plainTime = false } = {}) {
  const key = `${version}|${plainTime}`;
  if (!ajvs.has(key)) ajvs.set(key, buildAjv(version, loadComponents(version), { plainTime }));
  return compiledSchema(
    ajvs.get(key),
    `openapi-${version}#/components/schemas/${schemaName}`,
    fail
  );
}

runCases(args.fixtures, fail, {
  isWellFormed: c =>
    typeof c.name === "string" &&
    typeof c.schemaName === "string" &&
    VERSIONS.has(c.version) &&
    "data" in c,
  validatorFor: (c, { plainTime }) => validatorFor(c.version, c.schemaName, { plainTime }),
  target: c => c.schemaName,
  tag: c => c.version,
  summary: cases =>
    [...VERSIONS].map(v => `${v}: ${cases.filter(c => c.version === v).length}`).join(", "),
});
