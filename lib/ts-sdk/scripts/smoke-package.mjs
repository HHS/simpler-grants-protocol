import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve, sep } from "node:path";
import process from "node:process";

const root = resolve(import.meta.dirname, "..");

// The stable public subpaths, plus the experimental versioned client and
// opportunity schema subpaths, which may change in any minor release.
const STABLE_SUBPATHS = [
  "client",
  "schemas",
  "types",
  "constants",
  "extensions",
  "migrations",
  "migrations/v0.3-v0.4",
  "migrations/v0.4-v0.5",
];
const EXPERIMENTAL_SUBPATHS = [
  "experimental/client",
  "experimental/schemas/v0.4",
  "experimental/schemas/v0.5",
  "experimental/schemas/v0.6",
];

// Bound every spawned subprocess so a hung pack, install, or probe fails the
// check instead of stalling CI indefinitely.
const SUBPROCESS_TIMEOUT_MS = 120_000;

// The registry install fetches runtime dependencies over the network, so give
// it a wider ceiling than the local compile/probe steps to avoid flaking on a
// slow registry or a cold CI cache.
const INSTALL_TIMEOUT_MS = 300_000;

/**
 * Run a subprocess, surfacing its captured output when it fails so CI logs
 * show the underlying error rather than an opaque non-zero exit.
 */
function run(command, args, options = {}) {
  try {
    return execFileSync(command, args, {
      stdio: "pipe",
      timeout: SUBPROCESS_TIMEOUT_MS,
      ...options,
    });
  } catch (error) {
    if (error.stdout) process.stderr.write(error.stdout);
    if (error.stderr) process.stderr.write(error.stderr);
    throw error;
  }
}

/**
 * Run a native ESM snippet in a fresh Node process rooted at the consumer
 * directory, with inherited loader flags cleared so tsx/ts-node cannot mask an
 * invalid published import. Node drives loader hooks through NODE_OPTIONS, so
 * clearing it removes the inherited --import/--loader vector.
 */
function runNodeModule(cwd, source) {
  const env = { ...process.env };
  delete env.NODE_OPTIONS;
  return run(process.execPath, ["--input-type=module", "--eval", source], {
    cwd,
    env,
  });
}

/** Resolve the consumer directory shared between the --prepare and --probe phases. */
function consumerDir() {
  return process.env.SDK_CONSUMER_DIR
    ? resolve(process.env.SDK_CONSUMER_DIR)
    : join(tmpdir(), "common-grants-sdk-consumer");
}

/**
 * Pack the SDK with pnpm (resolving catalog: dependencies) and install the
 * tarball into a fresh, workspace-external consumer with lifecycle scripts
 * disabled.
 */
function installPackedSdk(dir) {
  run("pnpm", ["pack", "--pack-destination", dir], { cwd: root });

  const tarball = readdirSync(dir).find(file => file.endsWith(".tgz"));
  assert(tarball, "pnpm pack did not create an SDK tarball");

  writeFileSync(
    join(dir, "package.json"),
    JSON.stringify({ name: "sdk-package-consumer", private: true, type: "module" })
  );
  run("npm", ["install", "--ignore-scripts", "--no-audit", "--no-fund", join(dir, tarball)], {
    cwd: dir,
    timeout: INSTALL_TIMEOUT_MS,
  });
}

/**
 * Inspect the installed manifest and files: preserve the stable subpaths
 * and the experimental subpaths with no root export, confirm every
 * export target exists as ESM, keep the internal experimental helper module
 * unexported, and reject compiled tests, test utilities, and examples.
 */
function inspectInstalledPackage(dir) {
  const packageDir = join(dir, "node_modules", "@common-grants", "sdk");
  const manifest = JSON.parse(readFileSync(join(packageDir, "package.json"), "utf8"));

  assert.equal(manifest.type, "module");
  assert.equal(manifest.main, undefined, "the package must not declare a root export");
  assert.equal(
    Object.prototype.hasOwnProperty.call(manifest.exports, "."),
    false,
    "the package must not declare a root export"
  );
  assert.deepEqual(
    Object.keys(manifest.exports).sort(),
    [...STABLE_SUBPATHS, ...EXPERIMENTAL_SUBPATHS].map(subpath => `./${subpath}`).sort(),
    "the package must expose exactly the stable and experimental subpaths"
  );
  assert.equal(
    Object.entries(manifest.exports).some(
      ([key, target]) =>
        key.includes("_shared") ||
        target.default.includes("_shared") ||
        target.types.includes("_shared")
    ),
    false,
    "the internal experimental _shared module must not be a public export"
  );

  for (const target of Object.values(manifest.exports)) {
    assert.match(target.default, /\.js$/);
    assert.match(target.types, /\.d\.ts$/);
    readFileSync(join(packageDir, target.default), "utf8");
    readFileSync(join(packageDir, target.types), "utf8");
  }

  // Normalize to posix separators so the forbidden-path regexes below match
  // regardless of the platform readdirSync runs on.
  const shippedPaths = readdirSync(packageDir, { recursive: true }).map(entry =>
    String(entry).split(sep).join("/")
  );
  assert.equal(
    shippedPaths.some(path => /(?:^|\/)__tests__(?:\/|$)/.test(path)),
    false,
    "compiled tests must be absent from the published package"
  );
  assert.equal(
    shippedPaths.some(path => /(?:^|\/)examples(?:\/|$)/.test(path)),
    false,
    "compiled examples must be absent from the published package"
  );
  assert.equal(
    shippedPaths.some(path =>
      /(?:^|\/)(?:helper|ajv-validator|fuzz-test|mock-fetch)\.(?:js|d\.ts)(?:\.map)?$/.test(path)
    ),
    false,
    "test utilities must be absent from the published package"
  );
}

/**
 * Type-check a consumer fixture that imports representative values and types
 * from all stable and experimental subpaths against the installed declarations, under Node16
 * resolution with strict checking and no declaration-error suppression. The
 * compiler is pinned to the repository's installed TypeScript.
 */
function typeCheckConsumer(dir) {
  writeFileSync(
    join(dir, "tsconfig.json"),
    JSON.stringify({
      compilerOptions: {
        target: "ES2022",
        module: "Node16",
        moduleResolution: "Node16",
        strict: true,
        noEmit: true,
        // Reports inferred types that a consumer's own declarations can't name
        declaration: true,
        skipLibCheck: false,
      },
      include: ["consumer.ts"],
    })
  );
  writeFileSync(
    join(dir, "consumer.ts"),
    `import { Client, type ClientConfig } from "@common-grants/sdk/client";
import { MoneySchema } from "@common-grants/sdk/schemas";
import type { Money, OppStatusOptions } from "@common-grants/sdk/types";
import { OppStatusOptions as OppStatusValues } from "@common-grants/sdk/constants";
import { definePlugin, type DefinePluginOptions } from "@common-grants/sdk/extensions";
import { chainMigrations } from "@common-grants/sdk/migrations";
import { v0_3ToV0_4 } from "@common-grants/sdk/migrations/v0.3-v0.4";
import { v0_4ToV0_5 } from "@common-grants/sdk/migrations/v0.4-v0.5";
import * as V04 from "@common-grants/sdk/experimental/schemas/v0.4";
import * as V05 from "@common-grants/sdk/experimental/schemas/v0.5";
import * as V06 from "@common-grants/sdk/experimental/schemas/v0.6";
import {
  VersionedClient,
  type AnyVersionedClient,
  type ProtocolVersionInput,
  type UnpinnedClient,
  type VersionedClientConfig,
} from "@common-grants/sdk/experimental/client";

const config: ClientConfig = { baseUrl: "https://api.example.org" };
const client = new Client(config);
const pluginOptions: DefinePluginOptions = {};
const pluginClient = definePlugin(pluginOptions).getClient(config);
const parsed = MoneySchema.safeParse({ amount: "100.00", currency: "USD" });
const money: Money | undefined = parsed.success ? parsed.data : undefined;
const status: OppStatusOptions = OppStatusValues.open;
const upgraded = chainMigrations(v0_3ToV0_4, v0_4ToV0_5).schemas.Organization.toCommon({
  id: "ac201443-5480-4e36-9799-a39765225153",
  name: "Test Organization",
  ein: "12-3456789",
});

void [client, pluginClient, money, status, upgraded];

const oppData = {
  id: "ac201443-5480-4e36-9799-a39765225153",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: "open" },
  keyDates: { postDate: { name: "Posted", eventType: "singleDate", date: "2025-01-15" } },
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
};
const refData = { id: "ac201443-5480-4e36-9799-a39765225153", title: "Test Opportunity" };

const v04: V04.OpportunityBase = V04.OpportunityBaseSchema.parse(oppData);
const v04Details: V04.OpportunityDetails = V04.OpportunityDetailsSchema.parse(oppData);
const v04Ref: V04.OppRef = V04.OppRefSchema.parse(refData);
const v05: V05.OpportunityBase = V05.OpportunityBaseSchema.parse(oppData);
const v05Details: V05.OpportunityDetails = V05.OpportunityDetailsSchema.parse(oppData);
const v05Ref: V05.OppRef = V05.OppRefSchema.parse(refData);
const v06: V06.OpportunityBase = V06.OpportunityBaseSchema.parse(oppData);
const v06Details: V06.OpportunityDetails = V06.OpportunityDetailsSchema.parse(oppData);
const v06Ref: V06.OppRef = V06.OppRefSchema.parse(refData);

// Experimental schemas output ISO strings, not Date objects.
const createdAt: string = v04.createdAt;
const v05CreatedAt: string = v05.createdAt;
const v06CreatedAt: string = v06Details.lastModifiedAt;
const funders: V05.OrgRefCollection | undefined = v05.funders;
const awards: V06.AwdRef[] | undefined = v06Details.awards;

void [v04Details, v04Ref, v05Details, v05Ref, v06Ref, createdAt, v05CreatedAt, v06CreatedAt];
void [funders, awards];

const v04Client = new VersionedClient({ baseUrl: "https://api.example.org", protocolVersion: "0.4.0" });
const latestClient = new VersionedClient({ baseUrl: "https://api.example.org", protocolVersion: "0.6.0" });
const unpinnedClient = new VersionedClient({ baseUrl: "https://api.example.org" });
const v04Get: Promise<V04.OpportunityDetails> = v04Client.opportunities.get(oppData.id);
const latestGet: Promise<V06.OpportunityDetails> = latestClient.opportunities.get(oppData.id);
const latestVersion: "0.6.0" = latestClient.protocolVersion;
const unpinnedGet: Promise<V06.OpportunityDetails> = unpinnedClient.opportunities.get(oppData.id);
const unpinnedVersion: null = unpinnedClient.protocolVersion;
const viaView: Promise<V04.OpportunityDetails> = unpinnedClient
  .forVersion("0.4")
  .opportunities.get(oppData.id);

void [v04Get, latestGet, latestVersion, unpinnedGet, unpinnedVersion, viaView];

declare const optionalConfig: { baseUrl: string; protocolVersion?: "0.6.0" };
declare const anyConfig: VersionedClientConfig<ProtocolVersionInput>;
export const maybePinned = new VersionedClient(optionalConfig);
export const anyVersion = new VersionedClient(anyConfig);
const maybeVersion: "0.6.0" | null = maybePinned.protocolVersion;
// @ts-expect-error protocolVersion may be null
const neverNull: "0.6.0" = maybePinned.protocolVersion;
// @ts-expect-error A pinned type argument needs a protocolVersion
void new VersionedClient<"0.6.0">({ baseUrl: "https://api.example.org" });
export const create = (): AnyVersionedClient | UnpinnedClient =>
  new VersionedClient({ baseUrl: "https://api.example.org" });
export class PinnedClient extends VersionedClient<"0.5.0"> {
  constructor() {
    super({ baseUrl: "https://api.example.org", protocolVersion: "0.5.0" });
  }
}
const isClient: boolean = maybePinned instanceof VersionedClient;

void [maybeVersion, neverNull, isClient];
`
  );

  run(resolve(root, "node_modules", ".bin", "tsc"), ["--project", "tsconfig.json"], {
    cwd: dir,
  });
}

/**
 * Exercise the installed artifact with native Node, no loaders. Each subpath is
 * imported in its own process to expose entry-order initialization errors, then
 * a functional probe parses a valid schema value and constructs clients without
 * contacting any network service.
 */
function probeRuntime(dir) {
  for (const subpath of [...STABLE_SUBPATHS, ...EXPERIMENTAL_SUBPATHS]) {
    runNodeModule(dir, `await import("@common-grants/sdk/${subpath}");`);
  }

  runNodeModule(
    dir,
    `import assert from "node:assert/strict";

const { Client } = await import("@common-grants/sdk/client");
const schemas = await import("@common-grants/sdk/schemas");
const constants = await import("@common-grants/sdk/constants");
const { definePlugin } = await import("@common-grants/sdk/extensions");
const { VersionedClient } = await import("@common-grants/sdk/experimental/client");

const config = { baseUrl: "https://api.example.org" };
assert.ok(new Client(config), "expected a direct client instance");
assert.ok(definePlugin({}).getClient(config), "expected a plugin-bound client instance");
assert.equal(constants.OppStatusOptions.open, "open");
assert.equal(new VersionedClient(config).protocolVersion, null);
assert.equal(new VersionedClient({ ...config, protocolVersion: "0.6.0" }).protocolVersion, "0.6.0");
assert.equal(new VersionedClient({ ...config, protocolVersion: "0.4" }).protocolVersion, "0.4.0");
assert.equal(new VersionedClient(config).forVersion("0.5").protocolVersion, "0.5.0");

const parsed = schemas.MoneySchema.safeParse({ amount: "100.00", currency: "USD" });
assert.ok(parsed.success, "expected a valid Money value to parse");

const oppData = {
  id: "ac201443-5480-4e36-9799-a39765225153",
  title: "Test Opportunity",
  description: "This is a test opportunity",
  status: { value: "open" },
  keyDates: { postDate: { name: "Posted", eventType: "singleDate", date: "2025-01-15" } },
  createdAt: "2025-01-01T00:00:00Z",
  lastModifiedAt: "2025-01-01T00:00:00Z",
  identifiers: { "opp:us:fon": { id: "HHS-2025-001" } },
  funders: {
    primary: { id: "bc201443-5480-4e36-9799-a39765225153", name: "Example Agency" },
  },
  awards: [{ id: "cc201443-5480-4e36-9799-a39765225153", title: "Example Award" }],
};
const refData = { id: "ac201443-5480-4e36-9799-a39765225153", title: "Test Opportunity" };

for (const version of ["v0.4", "v0.5", "v0.6"]) {
  const v = await import(\`@common-grants/sdk/experimental/schemas/\${version}\`);
  const base = v.OpportunityBaseSchema.parse(oppData);
  const details = v.OpportunityDetailsSchema.parse(oppData);
  const ref = v.OppRefSchema.parse(refData);
  for (const opp of [base, details]) {
    assert.equal(typeof opp.createdAt, "string", \`\${version}: createdAt must be a string\`);
    assert.equal(typeof opp.lastModifiedAt, "string", \`\${version}: lastModifiedAt must be a string\`);
    assert.equal(opp.keyDates.postDate.date, "2025-01-15", \`\${version}: dates must stay strings\`);
  }
  assert.equal(ref.title, "Test Opportunity");
  const hasV05Fields = version !== "v0.4";
  assert.equal("funders" in base, hasV05Fields, \`\${version}: funders presence\`);
  assert.equal("identifiers" in base, hasV05Fields, \`\${version}: identifiers presence\`);
  assert.equal("awards" in details, hasV05Fields, \`\${version}: awards presence\`);
  assert.equal(
    v.OppRefSchema.safeParse({ ...refData, identifiers: {} }).success,
    hasV05Fields,
    \`\${version}: OppRef identifiers acceptance\`
  );
}`
  );
}

/** Pack, install, and perform every toolchain-dependent check in one directory. */
function prepare(dir) {
  installPackedSdk(dir);
  inspectInstalledPackage(dir);
  typeCheckConsumer(dir);
}

const mode = process.argv[2];

if (mode === undefined) {
  const dir = mkdtempSync(join(tmpdir(), "common-grants-sdk-package-"));
  try {
    prepare(dir);
    probeRuntime(dir);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
} else if (mode === "--prepare") {
  const dir = consumerDir();
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(dir, { recursive: true });
  prepare(dir);
} else if (mode === "--probe") {
  probeRuntime(consumerDir());
} else {
  throw new Error(`Unknown mode "${mode}". Use --prepare, --probe, or no argument.`);
}
