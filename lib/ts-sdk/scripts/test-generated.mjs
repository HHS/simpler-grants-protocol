/**
 * Runs the test suite against the generated v0.5.0 schemas (vitest.generated.config.ts)
 * and compares the failures with __tests__/generated-expected-failures.json.
 *
 * It's a report, not a gate on the hand-written SDK: it passes when every failing
 * test is listed, and fails on any failure that isn't. Listed tests that now pass are
 * printed so stale entries show up, but they don't fail the run.
 */
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative, resolve } from "node:path";
import process from "node:process";

const root = resolve(import.meta.dirname, "..");
const listFile = "__tests__/generated-expected-failures.json";
const expected = JSON.parse(readFileSync(resolve(root, listFile), "utf8")).failures;

/** A test's ID: its file, then its full name, shortened if a title embeds a schema dump. */
function testId(file, fullName) {
  const name = fullName.length > 160 ? `${fullName.slice(0, 160)}…` : fullName;
  return `${relative(root, file)} > ${name}`;
}

const dir = mkdtempSync(join(tmpdir(), "test-generated-"));
const resultsFile = join(dir, "results.json");
try {
  spawnSync(
    "pnpm",
    [
      "exec",
      "vitest",
      "run",
      "--config",
      "vitest.generated.config.ts",
      "--reporter=default",
      "--reporter=json",
      `--outputFile.json=${resultsFile}`,
    ],
    { cwd: root, stdio: "inherit" }
  );
  report(JSON.parse(readFileSync(resultsFile, "utf8")));
} finally {
  rmSync(dir, { recursive: true, force: true });
}

function report(results) {
  const failed = new Set();
  for (const file of results.testResults) {
    if (file.assertionResults.length === 0 && file.status === "failed") {
      failed.add(testId(file.name, "(file failed to load)"));
    }
    for (const test of file.assertionResults) {
      if (test.status === "failed") failed.add(testId(file.name, test.fullName));
    }
  }

  const counts = {};
  for (const id of failed) {
    const group = expected[id]?.group ?? "not listed";
    counts[group] = (counts[group] ?? 0) + 1;
  }
  const out = [`\nFailures on the generated path, by group (${failed.size} in all):`];
  for (const [group, count] of Object.entries(counts).sort()) out.push(`  ${group}: ${count}`);

  const stale = Object.keys(expected).filter(id => !failed.has(id));
  if (stale.length > 0) {
    out.push(`\nListed in ${listFile} but not failing (remove them):`);
    for (const id of stale) out.push(`  ${id}`);
  }
  process.stdout.write(`${out.join("\n")}\n`);

  const unexpected = [...failed].filter(id => !(id in expected));
  if (unexpected.length > 0) {
    process.stderr.write(`\nFailures not listed in ${listFile}:\n`);
    for (const id of unexpected) process.stderr.write(`  ${id}\n`);
    process.exit(1);
  }
  process.stdout.write("\nEvery failure is listed.\n");
}
