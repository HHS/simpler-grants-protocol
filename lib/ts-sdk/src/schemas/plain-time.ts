/** Backs `sdkgen.tsp`'s `isoTime` override. @packageDocumentation */

import { z } from "zod";

/** A clock time without a UTC offset: `HH:MM` or `HH:MM:SS` with optional fractional seconds. */
export const PlainTimeSchema = z.iso.time();
