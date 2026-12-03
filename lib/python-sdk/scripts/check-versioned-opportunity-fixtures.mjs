#!/usr/bin/env node
/**
 * Validates serialized Python opportunity fixtures against each protocol version's
 * published OpenAPI document (website/public/openapi/openapi.<version>.yaml).
 *
 * This is the independent per-version oracle for the experimental versioned
 * schemas (`common_grants_sdk.experimental.schemas.v0_4` .. `v0_6`): it never looks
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

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(resolve(here, "../../ts-sdk/package.json"));

function fail(message) {
  console.error(`check-versioned-opportunity-fixtures: ${message}`);
  process.exit(1);
}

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

const VERSIONS = new Set(["0.4.0", "0.5.0", "0.6.0"]);

// Core `plainTime`: HH:mm:ss with optional fraction and no offset.
const PLAIN_TIME = /^([01]\d|2[0-3]):[0-5]\d:[0-5]\d(\.\d+)?$/;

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
  addFormats(ajv);
  if (plainTime) ajv.addFormat("time", PLAIN_TIME);
  ajv.addSchema({ components: { schemas } }, `openapi-${version}`);
  // An unenforced format is a silent no-op in AJV, so prove each one bites.
  for (const [format, bad] of [
    ["uuid", "not-a-uuid"],
    ["uri", "not a uri"],
    ["date-time", "2026-01-01T00:00:00"],
    ["date", "2026-13-01"],
    ["time", "25:00:00"],
  ]) {
    if (ajv.validate({ type: "string", format }, bad)) {
      fail(`format "${format}" is not enforced (accepted ${JSON.stringify(bad)})`);
    }
  }
  return ajv;
}

const validators = new Map();
function validatorFor(version, schemaName, { plainTime = false } = {}) {
  const key = `${version}|${plainTime}`;
  if (!validators.has(key)) {
    validators.set(key, buildAjv(version, loadComponents(version), { plainTime }));
  }
  const ajv = validators.get(key);
  const ref = `openapi-${version}#/components/schemas/${schemaName}`;
  let validate;
  try {
    validate = ajv.getSchema(ref);
  } catch (err) {
    fail(`schema ${ref} does not compile (unresolved $ref?): ${err.message}`);
  }
  if (!validate) fail(`schema ${ref} is not loaded`);
  return validate;
}

function describe(errors) {
  return (errors ?? []).map(e => `${e.instancePath || "/"} ${e.message}`).join("; ");
}

if (!existsSync(args.fixtures)) fail(`fixtures file not found: ${args.fixtures}`);
const cases = JSON.parse(readFileSync(args.fixtures, "utf-8"));
if (!Array.isArray(cases) || cases.length === 0) fail("fixtures must be a non-empty array");

const names = new Set();
let mismatches = 0;
for (const c of cases) {
  if (
    typeof c.name !== "string" ||
    typeof c.schemaName !== "string" ||
    !VERSIONS.has(c.version) ||
    !("data" in c)
  ) {
    fail(`malformed case: ${JSON.stringify(c).slice(0, 200)}`);
  }
  if (names.has(c.name)) fail(`duplicate case name: ${c.name}`);
  names.add(c.name);

  const validate = validatorFor(c.version, c.schemaName);
  const strictOk = validate(c.data);
  let ok;
  let note = describe(validate.errors);
  if (c.expect === "valid") ok = strictOk;
  else if (c.expect === "invalid") ok = !strictOk;
  else if (c.expect === "plain-time") {
    const aligned = validatorFor(c.version, c.schemaName, { plainTime: true });
    const alignedOk = aligned(c.data);
    ok = !strictOk && alignedOk;
    note = `strict=${strictOk ? "pass" : "fail"} plain-time=${alignedOk ? "pass" : "fail"}`;
    if (!alignedOk) note += ` (${describe(aligned.errors)})`;
  } else fail(`case ${c.name}: unknown expect ${JSON.stringify(c.expect)}`);

  if (ok) {
    console.log(`ok   [${c.version} ${c.expect}] ${c.name}`);
  } else {
    mismatches += 1;
    console.log(
      `FAIL [${c.version} ${c.expect}] ${c.name} -> ${c.schemaName}: ${note || "validated"}`
    );
  }
}

const tally = ["valid", "invalid", "plain-time"]
  .map(kind => `${cases.filter(c => c.expect === kind).length} ${kind}`)
  .join(", ");
const perVersion = [...VERSIONS]
  .map(v => `${v}: ${cases.filter(c => c.version === v).length}`)
  .join(", ");
console.log(`\n${cases.length} cases (${tally}; ${perVersion}); ${mismatches} mismatches`);
process.exit(mismatches === 0 ? 0 : 1);
