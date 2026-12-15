/**
 * The Zod schema for Core's `isoTime` scalar, used by every generated protocol
 * version through `@@SdkGen.Zod.runtimeSchema` in `sdkgen.tsp`.
 *
 * Core declares `isoTime` as a `plainTime`: a clock time without a UTC offset
 * (`HH:MM[:SS[.fff]]`), and ADR 0033 has both SDKs treat it that way. The
 * schema the generator would emit for `plainTime` also accepts a trailing `Z`
 * or `±HH:MM`, so this one rejects any offset instead, matching the Python
 * SDK's `ISOTime`. Accepted strings are returned verbatim.
 *
 * This module imports only `zod`, so the generated modules can import it
 * without a cycle.
 *
 * @packageDocumentation
 */

import { z } from "zod";

/** A clock time without a UTC offset: `HH:MM`, `HH:MM:SS` or `HH:MM:SS.fff`. */
export const PlainTimeSchema = z.stringFormat(
  "time",
  /^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d+)?)?$/
);
