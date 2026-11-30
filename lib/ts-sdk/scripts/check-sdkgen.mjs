/**
 * Fails when the committed src/schemas/generated/ differs from a fresh `pnpm run
 * sdkgen`, including new or deleted files. Run by `pnpm run check:sdkgen`, which
 * regenerates first.
 */
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import process from "node:process";

const root = resolve(import.meta.dirname, "..");
const dir = "src/schemas/generated";
const changes = execFileSync("git", ["status", "--porcelain", "--", dir], {
  cwd: root,
  encoding: "utf8",
});

if (changes) {
  process.stderr.write(`${dir} is out of date with Core or the emitter:\n${changes}`);
  process.stderr.write("Run `pnpm run sdkgen` in lib/ts-sdk and commit the result.\n");
  process.exit(1);
}
process.stdout.write(`${dir} is up to date.\n`);
