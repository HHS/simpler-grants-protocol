/**
 * The ADR 0034 transform wrapper for migration steps.
 *
 * Unlike the ADR 0022 wrapper in `definePlugin()`, a step validates its output
 * even after it has reported losses, and a failed validation keeps the step's
 * output instead of replacing it.
 *
 * @module @common-grants/sdk/migrations
 */

import type { z } from "zod";
import { TransformError, type TransformResult } from "../extensions/types.js";
import { formatPath } from "./paths.js";
import type { MigrationContext, MigrationTransform } from "./types.js";

/** Untyped author transform, as stored on `MigrationObjectInput`. */
type AuthorTransform = (record: unknown, context?: MigrationContext) => TransformResult<unknown>;

/**
 * The same transform without the input parse, keyed by the wrapped transform.
 * Chains use it for every step after the first that declares an object, since
 * the previous step already validated or reported its output.
 */
const UNPARSED = new WeakMap<object, UnparsedTransform>();

/**
 * A step transform without the input parse. `reported` holds the errors
 * earlier steps in the chain already returned: validation failures at or below
 * the path of a `migration.unresolved` or code-less one are left out, so one
 * missing value yields one error across the chain.
 */
type UnparsedTransform = (
  record: unknown,
  context?: MigrationContext,
  reported?: readonly TransformError[]
) => TransformResult<unknown>;

/**
 * Returns the variant of a wrapped step transform that skips the input parse,
 * or `undefined` for a transform not built by `defineMigration()`.
 *
 * @internal
 */
export function getUnparsedTransform(transform: object): UnparsedTransform | undefined {
  return UNPARSED.get(transform);
}

/**
 * Wraps an author transform: parse the input with `inputSchema`, run the
 * transform, then validate its output against `outputSchema`. If the author
 * transform throws, `result` is the parsed input (the raw input if parsing
 * failed) and validation is skipped.
 *
 * @internal
 */
export function wrapStep(
  fn: AuthorTransform,
  inputSchema: z.ZodType,
  outputSchema: z.ZodType
): MigrationTransform<unknown, unknown> {
  const unparsed: UnparsedTransform = (record, context, reported = []) =>
    runAndValidate(fn, record, context, outputSchema, [], reported);

  const wrapped = (input: unknown, context?: MigrationContext): TransformResult<unknown> => {
    const parsed = inputSchema.safeParse(input);
    if (parsed.success) return runAndValidate(fn, parsed.data, context, outputSchema, []);
    return runAndValidate(fn, input, context, outputSchema, toTransformErrors(parsed.error));
  };

  UNPARSED.set(wrapped, unparsed);
  return wrapped;
}

/**
 * Runs step transforms in order with the same context, passing each result on
 * (even after a failed validation) and concatenating errors. Only the first
 * transform parses its input; later ones use their unparsed variant when one
 * exists. The composed transform registers its own unparsed variant, so a chain
 * nested in another chain skips the parse too.
 *
 * @internal
 */
export function composeSteps(
  transforms: readonly MigrationTransform<unknown, unknown>[]
): MigrationTransform<unknown, unknown> {
  const run =
    (parseFirst: boolean): UnparsedTransform =>
    (record, context, reported = []) => {
      let result = record;
      const errors: TransformError[] = [];
      transforms.forEach((transform, i) => {
        const unparsed = i === 0 && parseFirst ? undefined : UNPARSED.get(transform);
        const output = unparsed
          ? unparsed(result, context, [...reported, ...errors])
          : transform(result, context);
        result = output.result;
        errors.push(...output.errors);
      });
      return { result, errors };
    };

  const composed = run(true);
  UNPARSED.set(composed, run(false));
  return composed as MigrationTransform<unknown, unknown>;
}

function runAndValidate(
  fn: AuthorTransform,
  record: unknown,
  context: MigrationContext | undefined,
  outputSchema: z.ZodType,
  errors: TransformError[],
  earlier: readonly TransformError[] = []
): TransformResult<unknown> {
  let output: TransformResult<unknown>;
  try {
    output = fn(record, context);
  } catch (cause) {
    // Generic message: the thrown error may embed source data, so it stays on `cause`.
    return {
      result: record,
      errors: [...errors, new TransformError("Migration step threw", { cause })],
    };
  }

  const reported = [...errors, ...output.errors];
  const validated = outputSchema.safeParse(output.result);
  if (validated.success) return { result: validated.data, errors: reported };

  // `dropped` and `narrowed` name source-version paths, so they can't cover a target failure.
  const reportedPaths = [...earlier, ...reported]
    .filter(e => e.code === undefined || e.code === "migration.unresolved")
    .map(e => e.path)
    .filter((p): p is string => p !== undefined);
  const failures = toTransformErrors(validated.error).filter(
    e => e.path === undefined || !reportedPaths.some(p => isAtOrBelow(e.path!, p))
  );
  return { result: output.result, errors: [...reported, ...failures] };
}

function toTransformErrors(error: z.ZodError): TransformError[] {
  return error.issues.map(
    issue => new TransformError(issue.message, { path: formatPath(issue.path) })
  );
}

/** `a.b` covers `a.b`, `a.b.c`, `a.b[0]`, and `a.b["k"]`, but not `a.bc`. */
function isAtOrBelow(path: string, reported: string): boolean {
  return path === reported || path.startsWith(`${reported}.`) || path.startsWith(`${reported}[`);
}
