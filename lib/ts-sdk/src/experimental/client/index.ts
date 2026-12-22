/**
 * Experimental client that reads opportunities at a chosen protocol version.
 *
 * Import from `@common-grants/sdk/experimental/client`.
 *
 * @experimental Anything under `@common-grants/sdk/experimental/*` may change in
 * any minor release.
 * @packageDocumentation
 */

export {
  VersionedClient,
  type AnyVersionedClient,
  type UnpinnedClient,
  type VersionedClientConfig,
} from "./versioned-client.js";
export { VersionNegotiationError } from "../../client/errors.js";
export type {
  VersionedOpportunities,
  VersionedListOptions,
  VersionedSearchOptions,
} from "./opportunities.js";
export {
  LATEST_VERSION,
  SUPPORTED_VERSIONS,
  type OpportunityBaseFor,
  type OpportunityDetailsFor,
  type ProtocolVersionInput,
  type ResolvedVersion,
  type SupportedVersion,
} from "./versions.js";
