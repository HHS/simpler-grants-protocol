import { spawnSync } from "child_process";
import { mkdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "fs";
import yaml from "js-yaml";
import { createRequire } from "module";
import path from "path";
import { Paths } from "../lib/schema/paths";
import {
  extractGettingStartedProjects,
  extractReadmeProject,
  type QuickstartFiles,
} from "../lib/quickstart/extract";

/**
 * Compiles the quickstart projects shown in the Getting Started guide and the core
 * README against the in-repo `@common-grants/core`, so a core change that breaks
 * either quickstart fails CI.
 *
 * It also compiles small adopter projects pinned to older and current protocol
 * versions, and checks that the search routes only emit fields from the pinned
 * version and pass `cg check spec` for it (see `VERSION_PIN_CASES`).
 *
 * Each project is written under `website/.quickstart-check/` so that
 * `@common-grants/core` resolves to the website's workspace link to `lib/core`.
 * The directory is removed when the check finishes.
 */

const OUTPUT_DIR = path.join(Paths.WEBSITE_ROOT, ".quickstart-check");
const GETTING_STARTED = path.join(
  Paths.WEBSITE_ROOT,
  "src/content/docs/getting-started.mdx",
);
const CORE_README = path.join(Paths.REPO_ROOT, "lib/core/README.md");
// Built by the CLI's `prepare` script on `pnpm install`. After local edits to
// `lib/cli/src`, run `pnpm --filter @common-grants/cli run prepare` first so
// this check does not run against a stale `dist` build.
const CLI_ENTRY = path.join(Paths.REPO_ROOT, "lib/cli/dist/index.js");
const COMPILE_TIMEOUT_MS = 5 * 60 * 1000;

interface Quickstart {
  name: string;
  source: string;
  files: QuickstartFiles;
}

/**
 * An adopter that pins a protocol version and reuses the core search routes,
 * either with the default model or a custom one.
 *
 * `searchInfo` was added to the search responses in v0.6.0. An adopter pinned to
 * an earlier version must not emit it, or `cg check spec` rejects it as an extra
 * field.
 */
interface VersionPinCase {
  /** Member of the `CommonGrants.Versions` enum */
  version: string;
  /** The matching `cg check spec --protocol-version` value */
  protocolVersion: string;
  /** Whether the routes pass a custom model to the router template */
  customModels: boolean;
  /** Whether the search responses should include `searchInfo` */
  expectSearchInfo: boolean;
}

const VERSION_PIN_CASES: VersionPinCase[] = [
  {
    version: "v0_5",
    protocolVersion: "0.5.0",
    customModels: false,
    expectSearchInfo: false,
  },
  {
    version: "v0_5",
    protocolVersion: "0.5.0",
    customModels: true,
    expectSearchInfo: false,
  },
  {
    version: "v0_6",
    protocolVersion: "0.6.0",
    customModels: false,
    expectSearchInfo: true,
  },
  {
    version: "v0_6",
    protocolVersion: "0.6.0",
    customModels: true,
    expectSearchInfo: true,
  },
];

const SEARCH_PATHS = [
  "/common-grants/opportunities/search",
  "/common-grants/awards/search",
];
const SEARCH_INFO_SCHEMA = "CommonGrants.Responses.SearchResultsInfo";

function versionPinName(pin: VersionPinCase): string {
  return `version-pin-${pin.version}-${pin.customModels ? "custom" : "default"}-models`;
}

/** Builds the adopter project for one version pin case. */
function versionPinProject(pin: VersionPinCase): QuickstartFiles {
  const oppModel = pin.customModels ? "<CustomOpportunity>" : "";
  const awdModel = pin.customModels ? "<CustomAward>" : "";
  const main = `import "@typespec/http";
import "@typespec/versioning";
import "@common-grants/core";

using TypeSpec.Http;
using CommonGrants.Models;
using CommonGrants.Fields;

@service(#{ title: "Version pin check" })
@Versioning.useDependency(CommonGrants.Versions.${pin.version})
namespace VersionPinCheck;

model ProgramArea extends CustomField {
  name: "programArea";
  fieldType: CustomFieldType.string;
  value: string;
}

model CustomOpportunity extends OpportunityBase {
  customFields: {
    programArea: ProgramArea;
  };
}

model CustomAward extends AwardBase {
  @example("Supports a community health center")
  description: string;
}

@tag("Opportunities")
@route("/common-grants/opportunities")
namespace Opportunities {
  alias Router = CommonGrants.Routes.Opportunities;

  op list is Router.list;
  op read is Router.read;
  op search is Router.search${oppModel};
}

@tag("Awards")
@route("/common-grants/awards")
namespace Awards {
  alias Router = CommonGrants.Routes.Awards;

  op list is Router.list;
  op read is Router.read;
  op search is Router.search${awdModel};
}
`;
  return { "main.tsp": main };
}

interface OpenApiSchema {
  properties?: Record<string, { $ref?: string; allOf?: { $ref?: string }[] }>;
}

interface OpenApiDoc {
  paths: Record<
    string,
    {
      post?: {
        responses: Record<
          string,
          { content?: Record<string, { schema?: OpenApiSchema }> }
        >;
      };
    }
  >;
  components?: { schemas?: Record<string, unknown> };
}

/**
 * Checks a compiled version pin project's search responses and runs
 * `cg check spec` on it. Returns the problems found.
 */
function checkVersionPin(pin: VersionPinCase, dir: string): string[] {
  const specPath = path.join(
    dir,
    "tsp-output/@typespec/openapi3/openapi.VersionPinCheck.yaml",
  );
  const doc = yaml.load(readFileSync(specPath, "utf-8")) as OpenApiDoc;
  const problems: string[] = [];

  for (const route of SEARCH_PATHS) {
    const schema =
      doc.paths[route]?.post?.responses["200"]?.content?.["application/json"]
        ?.schema;
    if (!schema?.properties) {
      problems.push(`POST ${route}: no 200 response schema properties`);
      continue;
    }
    const searchInfo = schema.properties.searchInfo;
    if (pin.expectSearchInfo) {
      const expectedRef = `#/components/schemas/${SEARCH_INFO_SCHEMA}`;
      // A described `$ref` property is emitted wrapped in `allOf`
      const refs = [
        searchInfo?.$ref,
        ...(searchInfo?.allOf ?? []).map((s) => s.$ref),
      ];
      if (!refs.includes(expectedRef)) {
        problems.push(
          `POST ${route}: expected searchInfo to reference ${SEARCH_INFO_SCHEMA}`,
        );
      }
    } else if (searchInfo) {
      problems.push(`POST ${route}: emits searchInfo`);
    }
  }

  const hasInfoSchema = Boolean(doc.components?.schemas?.[SEARCH_INFO_SCHEMA]);
  if (hasInfoSchema !== pin.expectSearchInfo) {
    problems.push(
      `${SEARCH_INFO_SCHEMA} schema is ${hasInfoSchema ? "emitted" : "missing"}`,
    );
  }

  const check = spawnSync(
    process.execPath,
    [
      CLI_ENTRY,
      "check",
      "spec",
      specPath,
      "--protocol-version",
      pin.protocolVersion,
    ],
    { encoding: "utf-8", timeout: COMPILE_TIMEOUT_MS },
  );
  if (check.status !== 0) {
    problems.push(
      `cg check spec --protocol-version ${pin.protocolVersion} failed:\n${[
        check.stdout,
        check.stderr,
        check.error?.message,
      ]
        .filter(Boolean)
        .join("\n")
        .trim()}`,
    );
  }
  return problems;
}

/** Absolute path to the TypeSpec compiler's `tsp` JS entry (not the `.bin` shim). */
function tspEntryPath(): string {
  const require = createRequire(import.meta.url);
  const pkgJsonPath = require.resolve("@typespec/compiler/package.json");
  const { bin } = JSON.parse(readFileSync(pkgJsonPath, "utf-8")) as {
    bin: Record<string, string>;
  };
  return path.resolve(path.dirname(pkgJsonPath), bin.tsp);
}

/** Compiles one quickstart and returns an error message, or null on success. */
function compileQuickstart(
  quickstart: Quickstart,
  tspEntry: string,
): string | null {
  const dir = path.join(OUTPUT_DIR, quickstart.name);
  mkdirSync(dir, { recursive: true });
  for (const [file, contents] of Object.entries(quickstart.files)) {
    writeFileSync(path.join(dir, file), contents);
  }

  const result = spawnSync(
    process.execPath,
    [tspEntry, "compile", "main.tsp"],
    {
      cwd: dir,
      encoding: "utf-8",
      timeout: COMPILE_TIMEOUT_MS,
    },
  );
  if (result.status !== 0) {
    const reason =
      result.error?.message ??
      (result.signal ? `tsp compile was killed (${result.signal})` : "");
    return [result.stdout, result.stderr, reason]
      .filter(Boolean)
      .join("\n")
      .trim();
  }

  const service = /^namespace\s+([\w.]+)\s*;/m.exec(
    quickstart.files["main.tsp"],
  )?.[1];
  if (!service) {
    return "Could not find a `namespace <Service>;` declaration in main.tsp";
  }
  const openapi = `tsp-output/@typespec/openapi3/openapi.${service}.yaml`;
  if (!existsSync(path.join(dir, openapi))) {
    return `Compiled, but did not emit ${openapi}`;
  }
  return null;
}

function main(): void {
  const gettingStarted = extractGettingStartedProjects(
    readFileSync(GETTING_STARTED, "utf-8"),
  );
  const quickstarts: Quickstart[] = [
    {
      name: "getting-started-initial",
      source: "Getting Started (First steps)",
      files: gettingStarted.initial,
    },
    {
      name: "getting-started-customized",
      source: "Getting Started (after Customization)",
      files: gettingStarted.customized,
    },
    {
      name: "core-readme",
      source: "lib/core/README.md",
      files: extractReadmeProject(readFileSync(CORE_README, "utf-8")),
    },
  ];

  const tspEntry = tspEntryPath();
  rmSync(OUTPUT_DIR, { recursive: true, force: true });
  let failed = 0;
  try {
    for (const quickstart of quickstarts) {
      const error = compileQuickstart(quickstart, tspEntry);
      if (error) {
        failed++;
        console.error(
          `✗ ${quickstart.source} quickstart failed to compile:\n${error}\n`,
        );
      } else {
        console.log(`✓ ${quickstart.source} quickstart compiles`);
      }
    }

    for (const pin of VERSION_PIN_CASES) {
      const name = versionPinName(pin);
      const label = `Adopter pinned to ${pin.version} (${
        pin.customModels ? "custom" : "default"
      } models)`;
      const error = compileQuickstart(
        { name, source: label, files: versionPinProject(pin) },
        tspEntry,
      );
      const problems = error
        ? [`failed to compile:\n${error}`]
        : checkVersionPin(pin, path.join(OUTPUT_DIR, name));
      if (problems.length > 0) {
        failed++;
        console.error(`✗ ${label}:\n${problems.join("\n")}\n`);
      } else {
        console.log(
          `✓ ${label} ${
            pin.expectSearchInfo ? "emits" : "omits"
          } searchInfo and passes cg check spec --protocol-version ${
            pin.protocolVersion
          }`,
        );
      }
    }
  } finally {
    rmSync(OUTPUT_DIR, { recursive: true, force: true });
  }

  const total = quickstarts.length + VERSION_PIN_CASES.length;
  if (failed > 0) {
    console.error(`${failed} of ${total} quickstart checks failed.`);
    process.exit(1);
  }
}

main();
