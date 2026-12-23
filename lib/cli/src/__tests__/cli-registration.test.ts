import { spawnSync } from "child_process";
import * as path from "path";
import { describe, it, expect } from "vitest";

// Runs the built CLI; `pretest` builds `dist/` before `pnpm run test` (CI builds before `test:coverage`).
const CLI = path.resolve(__dirname, "../../dist/index.js");

function runCli(...args: string[]) {
  return spawnSync(process.execPath, [CLI, ...args], { encoding: "utf8" });
}

describe("CLI command registration", () => {
  it("lists check, compile, and preview but not init in --help", () => {
    const { status, stdout } = runCli("--help");
    expect(status).toBe(0);
    expect(stdout).toMatch(/^\s*preview\b/m);
    expect(stdout).toMatch(/^\s*check\b/m);
    expect(stdout).toMatch(/^\s*compile\b/m);
    expect(stdout).not.toMatch(/^\s*init\b/m);
  });

  it.each([[["init"]], [["init", "--list"]]])("rejects %j as an unknown command", args => {
    const { status, stderr } = runCli(...args);
    expect(status).not.toBe(0);
    expect(stderr).toContain("unknown command 'init'");
  });
});
