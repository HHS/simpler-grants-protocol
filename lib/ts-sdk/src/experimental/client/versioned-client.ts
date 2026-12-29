/**
 * Experimental client that reads opportunities at one protocol version.
 */

import { Client, majorMinor } from "../../client/client.js";
import type { AuthMethod } from "../../client/auth.js";
import type { ClientConfig } from "../../client/config.js";
import { VersionNegotiationError } from "../../client/errors.js";
import type { VersionDiscovery } from "../../types.js";
import { VersionedOpportunities } from "./opportunities.js";
import { UnpinnedTransport } from "./unpinned-transport.js";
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
 * `unconfirmedVersion` has no effect while the client is unpinned. It applies to
 * pinned clients, including those from `forVersion()` and `negotiate()`.
 *
 * @experimental May change in any minor release.
 */
export interface VersionedClientConfig<V extends ProtocolVersionInput | null = null> extends Omit<
  ClientConfig,
  "version"
> {
  /**
   * Protocol version to request and parse with, as `"0.5"` or `"0.5.0"`.
   * Without one the client is unpinned: it sends no `CG-Version`, its
   * `protocolVersion` is `null`, and it parses responses with the latest
   * supported schemas. `CG_API_VERSION` is not read either way.
   */
  protocolVersion?: V;
  /** Authentication method (default: none) */
  auth?: AuthMethod;
}

/**
 * A client pinned to any one supported version, as `negotiate()` returns it when
 * the API publishes a discovery document. Checking `protocolVersion` narrows it,
 * so the opportunity types follow.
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
 * A client with no pinned version: what `new VersionedClient()` creates without a
 * `protocolVersion`, and what `negotiate()` returns when the API has no discovery
 * document. It sends no `CG-Version` and reads responses with the latest
 * supported version's schemas.
 *
 * A response without `CG-Version-Served` is read silently, whatever
 * `unconfirmedVersion` says. One served at another major or minor version is
 * still read, with one warning per base URL and served version.
 *
 * @experimental May change in any minor release.
 *
 * @example
 * ```ts
 * const scoped = await client.negotiate();
 * if (scoped.protocolVersion === null) {
 *   const opp = await scoped.opportunities.get(id); // latest types, version not confirmed
 * }
 * ```
 */
export type UnpinnedClient = VersionedClient<null>;

/** Implements `VersionedClient`, whose construct signatures a class can't declare. */
class VersionedClientImpl<V extends ProtocolVersionInput | null = null> {
  /** The protocol version sent as `CG-Version`, as `MAJOR.MINOR.0`, or `null` when unpinned. */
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
  constructor(config: VersionedClientConfig<ProtocolVersionInput | null> = {}) {
    const { protocolVersion, ...baseConfig } = config;
    const resolved = protocolVersion == null ? null : resolveVersion(protocolVersion);
    this.protocolVersion = resolved as ResolvedVersion<V>;
    this.baseConfig = baseConfig;
    this.client =
      resolved === null
        ? new UnpinnedTransport(baseConfig)
        : new Client({ ...baseConfig, version: resolved });

    const schemas = VERSION_SCHEMAS[resolved ?? LATEST_VERSION];
    this.opportunities = new VersionedOpportunities(
      this.client,
      schemas.OpportunityBaseSchema,
      schemas.OpportunityDetailsSchema
    ) as VersionedOpportunities<OpportunityBaseFor<V>, OpportunityDetailsFor<V>>;
  }

  /**
   * Returns a client pinned to another protocol version with the same config and
   * auth. This client is left unchanged.
   *
   * @throws {Error} If `version` is not a supported version
   */
  forVersion<W extends ProtocolVersionInput>(version: W): VersionedClient<W> {
    return new VersionedClientImpl<W>({ ...this.baseConfig, protocolVersion: version });
  }

  /**
   * Fetches the protocol versions the API serves from `GET /common-grants/versions`.
   * No `CG-Version` is sent.
   *
   * @returns The discovery document, or `null` if the API doesn't publish one
   * @throws {ApiError} If the API answers with a status other than 2xx or 404, or
   *   with a 2xx body that isn't JSON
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
   * Only the top-level `versions` list is checked. A route with its own entry
   * under `operations` may not serve the negotiated version, in which case
   * calling it throws `VersionUnsupportedError` with the versions that route
   * supports. For a client targeting that route, pin a literal version with
   * `forVersion("0.4.0")`.
   *
   * If the API has no discovery document (404), returns an `UnpinnedClient`,
   * whose `protocolVersion` is `null`, even when this client is pinned.
   *
   * @throws {VersionNegotiationError} If the API lists no top-level version the SDK supports
   * @throws {ApiError} If the discovery request fails with a status other than 404,
   *   or answers with a 2xx body that isn't JSON
   * @throws {ZodError} If the response doesn't match the schema
   */
  async negotiate(options?: {
    signal?: AbortSignal;
  }): Promise<AnyVersionedClient | UnpinnedClient> {
    const discovery = await this.getVersions(options);
    if (discovery === null) return new VersionedClientImpl(this.baseConfig);
    const served = new Set(discovery.versions.map(majorMinor));
    // SUPPORTED_VERSIONS is oldest first, so the last match is the newest
    const newest = [...SUPPORTED_VERSIONS].reverse().find(v => served.has(majorMinor(v)));
    if (newest === undefined) {
      throw new VersionNegotiationError(discovery.versions, SUPPORTED_VERSIONS);
    }
    return this.forVersion(newest) as AnyVersionedClient;
  }
}

/**
 * A client that reads opportunities at one protocol version. Pinned with
 * `protocolVersion`, it sends that version as `CG-Version` and parses
 * opportunities with that version's schemas, so results are typed per version.
 * Without `protocolVersion` it is unpinned (see `UnpinnedClient`), which is also
 * what the bare type `VersionedClient` means.
 *
 * On a pinned client, version errors from the API surface as `VersionError` and
 * `VersionMismatchError` from `@common-grants/sdk/client`. A response that
 * doesn't confirm its version follows `unconfirmedVersion`, which by default
 * throws `UnconfirmedVersionError` from 0.6.0.
 *
 * `negotiate()` reads the API's discovery document and returns a client for
 * the newest top-level version both sides support, or an `UnpinnedClient` when
 * the API has no discovery document.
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
// eslint-disable-next-line @typescript-eslint/no-empty-object-type -- names the instance type
export interface VersionedClient<
  V extends ProtocolVersionInput | null = null,
> extends VersionedClientImpl<V> {}

/**
 * The construct signatures of `VersionedClient`. `V` includes `null` whenever
 * `protocolVersion` may be missing, so an unpinned client is never typed as pinned.
 */
interface VersionedClientConstructor {
  /** Unpinned: no `protocolVersion`, or `null` or `undefined`. */
  new (config?: VersionedClientConfig): VersionedClient;
  /** Pinned to `protocolVersion`. */
  new <V extends ProtocolVersionInput | null>(
    config: VersionedClientConfig<V> & { protocolVersion: V }
  ): VersionedClient<V>;
  /** An explicit type argument, or a base class: `protocolVersion` is optional only if `V` allows `null`. */
  new <V extends ProtocolVersionInput | null = null>(
    ...args: null extends V ? [config?: VersionedClientConfig<V>] : [config: never]
  ): VersionedClient<V>;
  /**
   * Possibly unpinned: a `protocolVersion` that may be missing. `Unpinned` is always
   * inferred; needing two type arguments keeps `new VersionedClient<"0.6.0">(config)`
   * from matching here.
   */
  new <V extends ProtocolVersionInput, Unpinned extends null>(
    config: VersionedClientConfig<V | Unpinned>
  ): VersionedClient<V | null>;
  // `any` so that `instanceof` narrows to a client of any version, as for a generic class
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  readonly prototype: VersionedClient<any>;
}

export const VersionedClient = VersionedClientImpl as VersionedClientConstructor;
