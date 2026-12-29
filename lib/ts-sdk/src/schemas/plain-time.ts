import { z } from "zod";

/**
 * Backs `sdkgen.tsp`'s `isoTime` override: a clock time without a UTC offset, `HH:MM` or
 * `HH:MM:SS` with optional fractional seconds.
 */
export const PlainTimeSchema = z.iso.time();
