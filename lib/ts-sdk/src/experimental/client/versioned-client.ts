/**
 * Experimental client that reads opportunities at one protocol version.
 */

import { Client } from "../../client/client.js";
import type { AuthMethod } from "../../client/auth.js";
import type { ClientConfig } from "../../client/config.js";
import { VersionNegotiationError } from "../../client/errors.js";
import type { VersionDiscovery } from "../../types.js";
import { VersionedOpportunities } from "./opportunities.js";
import {
  LATEST_VERSION,
  SUPPORTED_VERSIONS,
  VERSION_SCHEMAS,
  resolveVersion,
  type SupportedVersion,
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
 * A client pinned to any one supported version, as `negotiate()` returns it.
 * Checking `protocolVersion` narrows it, so the opportunity types follow.
 *
 * @experimental May change in any minor release.
 *
 * @example
 * ```ts
 * const scoped = await client.negotiate();
 * if (scoped.protocolVersion === "0.5.0") {
 *   const opp = await scoped.opportunities.get(id); // typed with the 0.5.0 schema
 * }
 * ```
 */
export type AnyVersionedClient = {
  [K in SupportedVersion]: VersionedClient<K>;
}[SupportedVersion];

/**
 * A client pinned to one protocol version. It sends that version as
 * `CG-Version` and parses opportunities with that version's schemas, so
 * results are typed per version.
 *
 * Version errors from the API surface as `VersionError` and
 * `VersionMismatchError` from `@common-grants/sdk/client`.
 *
 * `negotiate()` reads the API's discovery document and returns a client for
 * the newest version both sides support.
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
  private readonly client: Client;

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
    this.client = client;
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

  /**
   * Fetches the protocol versions the API serves from `GET /common-grants/versions`.
   * No `CG-Version` is sent.
   *
   * @returns The discovery document, or `null` if the API doesn't publish one
   * @throws {ApiError} If the API answers with a status other than 2xx or 404
   * @throws {ZodError} If the response doesn't match the schema
   */
  async getVersions(options?: { signal?: AbortSignal }): Promise<VersionDiscovery | null> {
    return this.client.getVersions(options);
  }

  /**
   * Reads the API's discovery document and returns a client for the newest
   * version that both the SDK supports and the API lists, matched on major and
   * minor. Uses the same config and auth; this client is left unchanged.
   *
   * @throws {VersionNegotiationError} `discovery_not_found` if the API has no
   *   discovery document (404); `no_supported_version` if it lists no version
   *   the SDK supports
   * @throws {ApiError} If the discovery request fails
   */
  async negotiate(options?: { signal?: AbortSignal }): Promise<AnyVersionedClient> {
    const discovery = await this.getVersions(options);
    if (discovery === null) {
      throw new VersionNegotiationError("discovery_not_found", [], SUPPORTED_VERSIONS);
    }
    const served = new Set(discovery.versions.map(majorMinor));
    // SUPPORTED_VERSIONS is oldest first, so the last match is the newest
    const newest = [...SUPPORTED_VERSIONS].reverse().find(v => served.has(majorMinor(v)));
    if (newest === undefined) {
      throw new VersionNegotiationError(
        "no_supported_version",
        discovery.versions,
        SUPPORTED_VERSIONS
      );
    }
    return this.forVersion(newest) as AnyVersionedClient;
  }
}

function majorMinor(version: string): string {
  return version.trim().split(".").slice(0, 2).join(".");
}
