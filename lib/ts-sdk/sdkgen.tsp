// Generates the CommonGrants Zod schemas with typespec-sdkgen-zod. Core's
// `sdkgen` entry point holds the settings both SDKs share; tspconfig.sdkgen.yaml
// picks the versions.
import "@common-grants/core/sdkgen";
import "typespec-sdkgen-zod";

// Core's `isoTime` is a clock time without a UTC offset (ADR 0033). The schema
// generated for `plainTime` also accepts `Z` and `±HH:MM`, so the SDK supplies
// its own. The module path is relative to src/schemas/generated/.
@@SdkGen.Zod.runtimeSchema(CommonGrants.Types.isoTime, "../plain-time.js", "PlainTimeSchema");
