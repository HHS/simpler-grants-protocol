/**
 * Core's `isoTime` is offset-free (`HH:MM[:SS[.fff]]`, ADR 0033); the emitter's
 * `plainTime` allows an offset, so `sdkgen.tsp` points here instead.
 *
 * @packageDocumentation
 */

import { z } from "zod";

/** A clock time without a UTC offset: `HH:MM`, `HH:MM:SS` or `HH:MM:SS.fff`. */
export const PlainTimeSchema = z.iso.time();
