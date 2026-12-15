/**
 * Fails when the committed src/schemas/generated/ differs from a fresh `pnpm run
 * sdkgen` run, including added, deleted, or modified files. Emits into a temp
 * directory so running `pnpm run check:sdkgen` never mutates the working tree.
 */
import { execFileSync } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync, rmSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative, resolve } from "node:path";
import process from "node:process";

const root = resolve(import.meta.dirname, "..");
const targetRel = "src/schemas/generated";
const targetDir = join(root, targetRel);

function listFiles(dir, base = dir) {
  if (!existsSync(dir)) return [];
  const results = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listFiles(full, base));
    } else if (entry.isFile()) {
      results.push(relative(base, full));
    }
  }
  return results.sort();
}

const tempDir = mkdtempSync(join(tmpdir(), "common-grants-sdkgen-check-"));
try {
  execFileSync(
    "pnpm",
    [
      "exec",
      "tsp",
      "compile",
      "sdkgen.tsp",
      "--config",
      "tspconfig.sdkgen.yaml",
      "--option",
      `typespec-sdkgen-zod.emitter-output-dir=${tempDir}`,
    ],
    { cwd: root, stdio: "inherit" }
  );

  const expectedFiles = listFiles(tempDir);
  const actualFiles = listFiles(targetDir);
  const expectedSet = new Set(expectedFiles);
  const actualSet = new Set(actualFiles);

  const diffs = [];
  for (const file of expectedFiles) {
    if (!actualSet.has(file)) {
      diffs.push(`A  ${targetRel}/${file}`);
    } else {
      const a = readFileSync(join(targetDir, file));
      const b = readFileSync(join(tempDir, file));
      if (!a.equals(b)) {
        diffs.push(`M  ${targetRel}/${file}`);
      }
    }
  }
  for (const file of actualFiles) {
    if (!expectedSet.has(file)) {
      diffs.push(`D  ${targetRel}/${file}`);
    }
  }

  if (diffs.length > 0) {
    process.stderr.write(`${targetRel} is out of date with Core or the emitter:\n`);
    for (const line of diffs) {
      process.stderr.write(`  ${line}\n`);
    }
    process.stderr.write("Run `pnpm run sdkgen` in lib/ts-sdk and commit the result.\n");
    process.exit(1);
  }

  process.stdout.write(`${targetRel} is up to date.\n`);
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
