/**
 * Errors raised by protocol version negotiation (ADR 0032).
 */

import type { VersionErrorDetail, VersionErrorScope } from "../types.js";

/**
 * Thrown when the API rejects the requested protocol version with one of the
 * `version.*` errors. Branch on `code`; retry with a version from `supported`.
 */
export class VersionError extends Error {
  public readonly code: VersionErrorDetail["code"];
  public readonly supported: string[];
  public readonly defaultVersion: string;
  public readonly requested?: string;
  public readonly scope?: VersionErrorScope;
  public readonly sunset?: string;
  public readonly discovery?: string;

  constructor(
    public readonly status: number,
    public readonly detail: VersionErrorDetail
  ) {
    super(detail.message);
    this.name = "VersionError";
    this.code = detail.code;
    this.supported = detail.supported;
    this.defaultVersion = detail.defaultVersion;
    this.discovery = detail.discovery;
    switch (detail.code) {
      case "version.retired":
        this.sunset = detail.sunset;
      // falls through
      case "version.unsupported":
        this.scope = detail.scope;
      // falls through
      case "version.malformed":
        this.requested = detail.requested;
    }
  }
}

/**
 * Thrown when the API reports serving a different major or minor protocol version
 * than the client requested. A patch difference is allowed.
 */
export class VersionMismatchError extends Error {
  constructor(
    public readonly requested: string,
    public readonly served: string
  ) {
    super(`Requested protocol version ${requested} but the API served ${served}`);
    this.name = "VersionMismatchError";
  }
}
