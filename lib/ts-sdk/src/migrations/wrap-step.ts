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
const UNPARSED = new WeakMap<object, MigrationTransform<unknown, unknown>>();

/**
 * Returns the variant of a wrapped step transform that skips the input parse,
 * or `undefined` for a transform not built by `defineMigration()`.
 *
 * @internal
 */
export function getUnparsedTransform(
  transform: object
): MigrationTransform<unknown, unknown> | undefined {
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
  const unparsed = (record: unknown, context?: MigrationContext) =>
    runAndValidate(fn, record, context, outputSchema, []);

  const wrapped = (input: unknown, context?: MigrationContext): TransformResult<unknown> => {
    const parsed = inputSchema.safeParse(input);
    if (parsed.success) return runAndValidate(fn, parsed.data, context, outputSchema, []);
    return runAndValidate(fn, input, context, outputSchema, toTransformErrors(parsed.error));
  };

  UNPARSED.set(wrapped, unparsed);
  return wrapped;
}

function runAndValidate(
  fn: AuthorTransform,
  record: unknown,
  context: MigrationContext | undefined,
  outputSchema: z.ZodType,
  errors: TransformError[]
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

  const reportedPaths = reported.map(e => e.path).filter((p): p is string => p !== undefined);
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
