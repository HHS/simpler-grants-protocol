/**
 * Base client behind the unpinned view that `VersionedClient.negotiate()` returns.
 */

import type { AuthMethod } from "../../client/auth.js";
import { Client, VERSION_SERVED_HEADER, isVersionedPath, majorMinor } from "../../client/client.js";
import type { ClientConfig } from "../../client/config.js";
import { firstTime } from "../../client/lifecycle.js";
import { ProtocolVersionSchema } from "../../schemas/zod/types.js";
import { LATEST_VERSION } from "./versions.js";

/**
 * A `Client` that never sends `CG-Version` and warns when a response was served
 * at another version than the latest schemas it is read with.
 *
 * @internal
 */
export class UnpinnedTransport extends Client {
  constructor(config: Omit<ClientConfig, "version"> & { auth?: AuthMethod }) {
    // Set only so the config doesn't fall back to CG_API_VERSION; never sent
    super({ ...config, version: LATEST_VERSION });
  }

  protected override versionHeaders(): Record<string, string> {
    return {};
  }

  override async fetch(path: string, init?: RequestInit): Promise<Response> {
    const response = await super.fetch(path, init);
    if (response.ok && isVersionedPath(path)) this.warnIfNotLatest(response);
    return response;
  }

  /** Warns once per base URL and served version; a missing or malformed header names no version. */
  private warnIfNotLatest(response: Response): void {
    const served = response.headers.get(VERSION_SERVED_HEADER)?.trim();
    if (!served || !ProtocolVersionSchema.safeParse(served).success) return;
    if (majorMinor(served) === majorMinor(LATEST_VERSION)) return;
    const { baseUrl } = this.getConfig();
    if (!firstTime(`${baseUrl}\u0000${served}\u0000unpinned`)) return;
    console.warn(
      `[@common-grants/sdk] ${baseUrl} served protocol version ${served} to a client with no ` +
        `pinned version; reading the response with the ${LATEST_VERSION} schemas. ` +
        `Use forVersion() to pin a version.`
    );
  }
}
