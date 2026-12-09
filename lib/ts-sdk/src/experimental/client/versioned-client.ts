/**
 * Experimental client that reads opportunities at one protocol version.
 */

import { Client } from "../../client/client.js";
import type { AuthMethod } from "../../client/auth.js";
import type { ClientConfig } from "../../client/config.js";
import { VersionedOpportunities } from "./opportunities.js";
import {
  LATEST_VERSION,
  VERSION_SCHEMAS,
  resolveVersion,
  type OpportunityBaseFor,
  type OpportunityDetailsFor,
  type ProtocolVersionInput,
  type ResolvedVersion,
} from "./versions.js";

/**
 * Options for `VersionedClient`: the base client config, with `protocolVersion`
 * in place of `version`.
 *
 * @experimental May change in any minor release.
 */
export interface VersionedClientConfig<
  V extends ProtocolVersionInput = typeof LATEST_VERSION,
> extends Omit<ClientConfig, "version"> {
  /**
   * Protocol version to request and parse with, as `"0.5"` or `"0.5.0"`.
   * Defaults to the latest supported version. `CG_API_VERSION` is not read.
   */
  protocolVersion?: V;
  /** Authentication method (default: none) */
  auth?: AuthMethod;
}

/**
 * A client pinned to one protocol version. It sends that version as
 * `CG-Version` and parses opportunities with that version's schemas, so
 * results are typed per version.
 *
 * Version errors from the API surface as `VersionError` and
 * `VersionMismatchError` from `@common-grants/sdk/client`.
 *
 * @experimental May change in any minor release.
 *
 * @example
 * ```ts
 * import { VersionedClient } from "@common-grants/sdk/experimental/client";
 *
 * const client = new VersionedClient({
 *   baseUrl: "https://api.example.org",
 *   protocolVersion: "0.4.0",
 * });
 * const opp = await client.opportunities.get("ac201443-5480-4e36-9799-a39765225153");
 *
 * // Read another version through the same client
 * const latest = await client.forVersion("0.6.0").opportunities.list();
 * ```
 */
export class VersionedClient<V extends ProtocolVersionInput = typeof LATEST_VERSION> {
  /** The protocol version sent as `CG-Version`, as `MAJOR.MINOR.0`. */
  public readonly protocolVersion: ResolvedVersion<V>;

  private readonly baseConfig: Omit<VersionedClientConfig, "protocolVersion">;

  /** Opportunities parsed with the version's schemas. */
  public readonly opportunities: VersionedOpportunities<
    OpportunityBaseFor<V>,
    OpportunityDetailsFor<V>
  >;

  /**
   * @throws {Error} If `protocolVersion` is not a supported version
   * @throws {Error} If the base client config is invalid
   */
  constructor(
    ...args: [V] extends [typeof LATEST_VERSION]
      ? [config?: VersionedClientConfig<typeof LATEST_VERSION>]
      : [config: never]
  );
  constructor(config: VersionedClientConfig<V> & { protocolVersion: V });
  constructor(config: VersionedClientConfig<ProtocolVersionInput> = {}) {
    const { protocolVersion, ...baseConfig } = config;
    const resolved = resolveVersion(protocolVersion ?? LATEST_VERSION);
    this.protocolVersion = resolved as ResolvedVersion<V>;
    this.baseConfig = baseConfig;

    const client = new Client({ ...baseConfig, version: resolved });
    const schemas = VERSION_SCHEMAS[resolved];
    this.opportunities = new VersionedOpportunities(
      client,
      schemas.OpportunityBaseSchema,
      schemas.OpportunityDetailsSchema
    ) as VersionedOpportunities<OpportunityBaseFor<V>, OpportunityDetailsFor<V>>;
  }

  /**
   * Returns a client for another protocol version with the same config and
   * auth. This client is left unchanged.
   *
   * @throws {Error} If `version` is not a supported version
   */
  forVersion<W extends ProtocolVersionInput>(version: W): VersionedClient<W> {
    const Pinned = VersionedClient as new (config: VersionedClientConfig<W>) => VersionedClient<W>;
    return new Pinned({ ...this.baseConfig, protocolVersion: version });
  }
}
