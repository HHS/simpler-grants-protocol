/**
 * Shared pieces of the schema oracles that check serialized Python fixtures with
 * AJV (`check-award-fixtures.mjs`, `check-versioned-opportunity-fixtures.mjs`).
 * Each oracle loads its own schemas and AJV dialect; this module owns the
 * format-enforcement probe, the #1319 plain-time format, and the case loop.
 */

import { existsSync, readFileSync } from "node:fs";

/** A `fail(message)` that prints with the oracle's name and exits 1. */
export function makeFail(name) {
  return message => {
    console.error(`${name}: ${message}`);
    process.exit(1);
  };
}

// Core `plainTime`: HH:mm:ss with optional fraction and no offset.
export const PLAIN_TIME = /^([01]\d|2[0-3]):[0-5]\d:[0-5]\d(\.\d+)?$/;

/**
 * Adds the standard formats (and, for the source-aligned validator, a plain-time
 * `time` format), then proves each format bites: an unenforced format is a silent
 * no-op in AJV.
 */
export function addEnforcedFormats(ajv, addFormats, fail, { plainTime = false } = {}) {
  addFormats(ajv);
  if (plainTime) ajv.addFormat("time", PLAIN_TIME);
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

/** The compiled validator for `ref`, failing if it is missing or won't compile. */
export function compiledSchema(ajv, ref, fail) {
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

/**
 * Runs every fixture case and exits 0 only when each one matches its `expect`:
 * - `valid` / `invalid`: the strict, unmodified schemas must agree.
 * - `plain-time`: the documented upstream discrepancy (#1319). Core declares
 *   `isoTime` as a plain (zone-less) clock time, but the emitted `format: time` is
 *   RFC 3339 full-time, which requires an offset. The case must FAIL strict
 *   validation and PASS a validator whose only change is a plain-time `time` format.
 *
 * The oracle supplies:
 * - `isWellFormed(c)`: its own case-shape check;
 * - `validatorFor(c, { plainTime })`: the compiled validator for the case;
 * - `target(c)`: the schema named in a FAIL line;
 * - `tag(c)` (optional): a prefix inside the `[expect]` label, such as a version;
 * - `summary(cases)` (optional): extra text after the tally.
 */
export function runCases(fixtures, fail, { isWellFormed, validatorFor, target, tag, summary }) {
  if (!existsSync(fixtures)) fail(`fixtures file not found: ${fixtures}`);
  const cases = JSON.parse(readFileSync(fixtures, "utf-8"));
  if (!Array.isArray(cases) || cases.length === 0) fail("fixtures must be a non-empty array");

  const names = new Set();
  let mismatches = 0;
  for (const c of cases) {
    if (!isWellFormed(c)) fail(`malformed case: ${JSON.stringify(c).slice(0, 200)}`);
    if (names.has(c.name)) fail(`duplicate case name: ${c.name}`);
    names.add(c.name);

    const validate = validatorFor(c, { plainTime: false });
    const strictOk = validate(c.data);
    let ok;
    let note = describe(validate.errors);
    if (c.expect === "valid") ok = strictOk;
    else if (c.expect === "invalid") ok = !strictOk;
    else if (c.expect === "plain-time") {
      const aligned = validatorFor(c, { plainTime: true });
      const alignedOk = aligned(c.data);
      ok = !strictOk && alignedOk;
      note = `strict=${strictOk ? "pass" : "fail"} plain-time=${alignedOk ? "pass" : "fail"}`;
      if (!alignedOk) note += ` (${describe(aligned.errors)})`;
    } else fail(`case ${c.name}: unknown expect ${JSON.stringify(c.expect)}`);

    const label = tag ? `${tag(c)} ${c.expect}` : c.expect;
    if (ok) {
      console.log(`ok   [${label}] ${c.name}`);
    } else {
      mismatches += 1;
      console.log(`FAIL [${label}] ${c.name} -> ${target(c)}: ${note || "validated"}`);
    }
  }

  const tally = ["valid", "invalid", "plain-time"]
    .map(kind => `${cases.filter(c => c.expect === kind).length} ${kind}`)
    .join(", ");
  const extra = summary ? `; ${summary(cases)}` : "";
  console.log(`\n${cases.length} cases (${tally}${extra}); ${mismatches} mismatches`);
  process.exit(mismatches === 0 ? 0 : 1);
}
