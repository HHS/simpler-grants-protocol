import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import process from "node:process";
import semver from "semver";

/**
 * Packs the CLI the way `pnpm publish` does (running `prepare`, which compiles
 * TypeScript but never regenerates the bundled specs), installs the tarball in
 * a workspace-external directory, and checks that the installed package ships
 * the committed specs unchanged and that `cg check spec` works against them.
 */

const root = resolve(import.meta.dirname, "..");
const repoOpenapiDir = join(root, "lib", "openapi");
const expectedVersion = JSON.parse(readFileSync(join(root, "package.json"), "utf8")).version;

const VALID_SPEC_MESSAGE = "Spec is valid and compliant with base spec";

// Bound every spawned subprocess so a hung pack, install, or probe fails the
// check instead of stalling CI indefinitely.
const SUBPROCESS_TIMEOUT_MS = 120_000;

// The registry install fetches runtime dependencies over the network, so give
// it a wider ceiling than the local pack/probe steps.
const INSTALL_TIMEOUT_MS = 300_000;

/** An environment without inherited loader flags, so tsx/ts-node can't mask a broken build. */
function cleanEnv() {
  const env = { ...process.env };
  delete env.NODE_OPTIONS;
  return env;
}

/**
 * Run a subprocess, surfacing its captured output when it fails so CI logs
 * show the underlying error rather than an opaque non-zero exit.
 */
function run(command, args, options = {}) {
  try {
    return execFileSync(command, args, {
      stdio: "pipe",
      timeout: SUBPROCESS_TIMEOUT_MS,
      env: cleanEnv(),
      ...options,
    });
  } catch (error) {
    if (error.stdout) process.stderr.write(error.stdout);
    if (error.stderr) process.stderr.write(error.stderr);
    throw error;
  }
}

/** Pack the CLI with pnpm and install the tarball with lifecycle scripts disabled. */
function installPackedCli(dir) {
  run("pnpm", ["pack", "--pack-destination", dir], { cwd: root });

  const tarball = readdirSync(dir).find(file => file.endsWith(".tgz"));
  assert(tarball, "pnpm pack did not create a CLI tarball");

  writeFileSync(
    join(dir, "package.json"),
    JSON.stringify({ name: "cli-package-consumer", private: true })
  );
  run("npm", ["install", "--ignore-scripts", "--no-audit", "--no-fund", join(dir, tarball)], {
    cwd: dir,
    timeout: INSTALL_TIMEOUT_MS,
  });

  return join(dir, "node_modules", "@common-grants", "cli");
}

/** The `openapi.<v>.yaml` filenames in a directory, sorted. */
function openapiFiles(dir) {
  return readdirSync(dir)
    .filter(file => /^openapi\..+\.yaml$/.test(file))
    .sort();
}

/**
 * Check the installed files: the entry point, man page, and TypeSpec entry are
 * present, every committed bundled spec ships byte-for-byte, and compiled
 * tests are excluded.
 */
function inspectInstalledPackage(packageDir) {
  for (const file of ["dist/index.js", "man/cg.1", "lib/main.tsp"]) {
    assert(existsSync(join(packageDir, file)), `${file} must ship in the package`);
  }

  const committed = openapiFiles(repoOpenapiDir);
  assert(committed.length > 0, "no committed bundled specs found in lib/openapi/");
  const installedOpenapiDir = join(packageDir, "lib", "openapi");
  assert.deepEqual(
    openapiFiles(installedOpenapiDir),
    committed,
    "the package must ship exactly the committed bundled specs"
  );
  for (const file of committed) {
    assert(
      readFileSync(join(installedOpenapiDir, file)).equals(
        readFileSync(join(repoOpenapiDir, file))
      ),
      `lib/openapi/${file} in the package must match the committed copy byte-for-byte`
    );
  }

  assert.equal(
    existsSync(join(packageDir, "dist", "__tests__")),
    false,
    "compiled tests must be absent from the published package"
  );
}

/** Run the installed CLI with native Node and return its exit status and output. */
function runCli(packageDir, cwd, args) {
  const result = spawnSync(process.execPath, [join(packageDir, "dist", "index.js"), ...args], {
    cwd,
    env: cleanEnv(),
    encoding: "utf8",
    timeout: SUBPROCESS_TIMEOUT_MS,
  });
  if (result.error) throw result.error;
  return result;
}

/** The highest valid semver `openapi.<v>.yaml` version in `dir`, matching CLI default selection. */
function latestBundledVersion(dir) {
  const versions = openapiFiles(dir)
    .map(file => file.slice("openapi.".length, -".yaml".length))
    .filter(version => semver.valid(version) === version)
    .sort(semver.rcompare);
  assert(versions.length > 0, "no valid semver bundled specs found in lib/openapi/");
  return versions[0];
}

/** Exercise `--version` and `check spec` against the installed bundled specs. */
function probeCli(packageDir, cwd) {
  const version = runCli(packageDir, cwd, ["--version"]);
  assert.equal(version.status, 0, `cg --version failed:\n${version.stderr}`);
  assert.equal(
    version.stdout.trim(),
    expectedVersion,
    "cg --version must print the package version"
  );

  const latestVersion = latestBundledVersion(repoOpenapiDir);
  const installedSpec = v => join(packageDir, "lib", "openapi", `openapi.${v}.yaml`);
  const cases = [
    ["check", "spec", installedSpec("0.5.0"), "--protocol-version", "0.5.0"],
    ["check", "spec", installedSpec(latestVersion), "--protocol-version", latestVersion],
    ["check", "spec", installedSpec(latestVersion)],
  ];
  for (const args of cases) {
    const result = runCli(packageDir, cwd, args);
    const label = `cg ${args.join(" ")}`;
    assert.equal(result.status, 0, `${label} failed:\n${result.stdout}\n${result.stderr}`);
    assert(
      result.stdout.includes(VALID_SPEC_MESSAGE),
      `${label} must print "${VALID_SPEC_MESSAGE}":\n${result.stdout}`
    );
  }
}

const dir = mkdtempSync(join(tmpdir(), "common-grants-cli-package-"));
try {
  const packageDir = installPackedCli(dir);
  inspectInstalledPackage(packageDir);
  probeCli(packageDir, dir);
  process.stdout.write("Packaged CLI verified\n");
} finally {
  rmSync(dir, { recursive: true, force: true });
}
