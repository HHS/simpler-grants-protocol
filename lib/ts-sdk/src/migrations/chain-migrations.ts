/**
 * Provides the `chainMigrations()` utility function (ADR 0034).
 *
 * @module @common-grants/sdk/migrations
 */

import { createMigration, defaultMigrationName } from "./define-migration.js";
import { declaredNames, getDeclaredEntry } from "./declared.js";
import { MigrationChainError } from "./errors.js";
import { composeSteps } from "./wrap-step.js";
import type { AnyMigration, ChainedMigration, MigrationMeta, ProtocolVersion } from "./types.js";

/**
 * Composes adjacent migration steps into one migration from the first step's
 * `from` to the last step's `to`. A chain is itself a migration, so chains can
 * be chained.
 *
 * Per object, `toCommon` runs the steps that declare it in order and
 * `fromCommon` runs them in reverse, with the same context. Each step passes
 * its result on even after a failed validation, only the first declaring step
 * parses the input, and errors are concatenated in the order the steps ran. A
 * later step's validation failure at or below a path an earlier step reported
 * (other than `migration.narrowed`) is left out, so one loss yields one error.
 *
 * @throws {MigrationChainError} `empty` with no steps, or `not-adjacent` when a
 * step's `to` isn't the next step's `from`
 *
 * @example
 * ```typescript
 * const toV0_5 = chainMigrations(v0_3ToV0_4, v0_4ToV0_5);
 * const { result, errors } = toV0_5.schemas.Organization.toCommon(orgV0_3);
 * ```
 */
export function chainMigrations<const Steps extends readonly AnyMigration[]>(
  ...steps: Steps
): ChainedMigration<Steps> {
  const first = steps[0];
  const last = steps[steps.length - 1];
  if (first === undefined || last === undefined) {
    throw new MigrationChainError("empty", "chainMigrations: no steps to chain.");
  }
  for (let i = 1; i < steps.length; i++) {
    const prev = steps[i - 1]!;
    const next = steps[i]!;
    if (prev.to !== next.from) {
      throw new MigrationChainError(
        "not-adjacent",
        `chainMigrations: step ${i - 1} ends at "${prev.to}" but step ${i} starts at "${next.from}".`
      );
    }
  }

  const names = [...new Set(steps.flatMap(step => declaredNames(step.schemas)))];
  const compiled: Record<string, object> = {};
  for (const name of names) {
    const entries = steps
      .map(step => getDeclaredEntry(step.schemas, name))
      .filter(entry => entry !== undefined);
    compiled[name] = {
      sourceSchema: entries[0]!.sourceSchema,
      commonSchema: entries[entries.length - 1]!.commonSchema,
      toCommon: composeSteps(entries.map(entry => entry.toCommon)),
      fromCommon: composeSteps(entries.map(entry => entry.fromCommon).reverse()),
    };
  }

  const meta: MigrationMeta<ProtocolVersion, ProtocolVersion> = {
    name: defaultMigrationName(first.from, last.to),
    sourceSystem: "commongrants",
    capabilities: ["transforms"],
    migratesFrom: first.from,
    protocolVersion: last.to,
  };

  return createMigration(first.from, last.to, meta, compiled) as ChainedMigration<Steps>;
}
