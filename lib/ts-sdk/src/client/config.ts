/**
 * Client configuration types and helpers.
 */

import { ProtocolVersionSchema } from "../schemas/zod/types.js";
import type { VersionLifecycleHandler } from "./lifecycle.js";

// =============================================================================
// Constants
// =============================================================================

const DEFAULT_PAGE_SIZE = 100;
const DEFAULT_TIMEOUT = 30000; // 30 seconds
const DEFAULT_MAX_ITEMS = 1000;

// Environment variable names (matching Python SDK)
const ENV_BASE_URL = "CG_API_BASE_URL";
const ENV_TIMEOUT = "CG_API_TIMEOUT";
const ENV_PAGE_SIZE = "CG_API_PAGE_SIZE";
const ENV_MAX_ITEMS = "CG_API_LIST_ITEMS_LIMIT";
const ENV_VERSION = "CG_API_VERSION";

const UNCONFIRMED_POLICIES = ["error", "warn", "allow"] as const;

// =============================================================================
// Types
// =============================================================================

/**
 * Configuration options for the CommonGrants client.
 *
 * Values can be provided directly or via environment variables:
 * - `CG_API_BASE_URL` - Base URL of the API
 * - `CG_API_TIMEOUT` - Request timeout in milliseconds
 * - `CG_API_PAGE_SIZE` - Default page size for list operations
 * - `CG_API_LIST_ITEMS_LIMIT` - Maximum items to fetch when auto-paginating
 * - `CG_API_VERSION` - Protocol version to request
 */
export interface ClientConfig {
  /** Base URL of the API (e.g., "https://api.example.org"). Falls back to CG_API_BASE_URL env var. */
  baseUrl?: string;
  /** Request timeout in milliseconds (default: 30000). Falls back to CG_API_TIMEOUT env var. */
  timeout?: number;
  /** Default page size for list operations (default: 100). Falls back to CG_API_PAGE_SIZE env var. */
  pageSize?: number;
  /** Maximum items to fetch when auto-paginating (default: 1000). Falls back to CG_API_LIST_ITEMS_LIMIT env var. */
  maxItems?: number;
  /**
   * Protocol version to request (e.g., "0.6.0"), sent as the `CG-Version` header on protocol routes.
   * When unset, no header is sent and the API serves its default version. Falls back to CG_API_VERSION env var.
   */
  version?: string;
  /**
   * What to do when a successful protocol response doesn't confirm the requested
   * version with `CG-Version-Served`:
   * - `"error"` throws `UnconfirmedVersionError`
   * - `"warn"` logs one warning per base URL and version, then reads the response
   * - `"allow"` reads the response silently
   *
   * Default: `"warn"` when the requested version is earlier than `0.6.0` (servers
   * for those versions predate the header), `"error"` from `0.6.0`.
   */
  unconfirmedVersion?: UnconfirmedVersionPolicy;
  /**
   * Called with every protocol response that carries `Deprecation`, `Sunset`, or a
   * lifecycle `Link` relation. May return a promise; a rejection is logged, not
   * thrown. When omitted, the client logs one warning per base URL, served
   * version, and actionable signal (`deprecation`, `sunset`, or
   * `successor-version`); a `version-history` link alone reaches only a
   * configured callback. Pass `null` to turn the default logging off.
   */
  onVersionLifecycle?: VersionLifecycleHandler | null;
}

/** How the client treats a successful response with no `CG-Version-Served`. */
export type UnconfirmedVersionPolicy = (typeof UNCONFIRMED_POLICIES)[number];

/**
 * Resolved configuration with all defaults applied.
 */
export interface ResolvedConfig {
  baseUrl: string;
  timeout: number;
  pageSize: number;
  maxItems: number;
  version?: string;
  unconfirmedVersion?: UnconfirmedVersionPolicy;
  onVersionLifecycle?: VersionLifecycleHandler | null;
}

// =============================================================================
// Helper functions
// =============================================================================

/** Safely get an environment variable (works in Node.js, returns undefined in browser) */
function getEnv(name: string): string | undefined {
  if (typeof process !== "undefined" && process.env) {
    return process.env[name];
  }
  return undefined;
}

/** Parse an integer from an environment variable */
function getEnvInt(name: string): number | undefined {
  const value = getEnv(name);
  if (value === undefined) return undefined;
  const parsed = parseInt(value, 10);
  return isNaN(parsed) ? undefined : parsed;
}

// =============================================================================
// Config resolver
// =============================================================================

/**
 * Resolves client config with defaults and environment variable fallbacks.
 *
 * @throws {Error} If baseUrl is not provided and CG_API_BASE_URL is not set
 * @throws {Error} If baseUrl is not a valid URL using http:// or https://
 * @throws {Error} If version is not a MAJOR.MINOR.PATCH protocol version
 * @throws {Error} If unconfirmedVersion is not "error", "warn", or "allow"
 * @throws {Error} If onVersionLifecycle is not a function, null, or undefined
 */
export function resolveConfig(config: ClientConfig): ResolvedConfig {
  // Resolve baseUrl from config or env var
  const baseUrl = config.baseUrl ?? getEnv(ENV_BASE_URL);
  if (!baseUrl) {
    throw new Error(
      "baseUrl is required. Set it in config or via CG_API_BASE_URL environment variable."
    );
  }
  // Validate URL format and protocol
  let parsed: URL;
  try {
    parsed = new URL(baseUrl);
  } catch {
    throw new Error(`Invalid baseUrl: "${baseUrl}". Must be a valid URL.`);
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("baseUrl must use http:// or https://");
  }

  const version = config.version ?? getEnv(ENV_VERSION);
  if (version !== undefined && !ProtocolVersionSchema.safeParse(version).success) {
    throw new Error(`Invalid version: "${version}". Must be a protocol version such as "0.6.0".`);
  }

  const { unconfirmedVersion } = config;
  if (unconfirmedVersion !== undefined && !UNCONFIRMED_POLICIES.includes(unconfirmedVersion)) {
    throw new Error(
      `Invalid unconfirmedVersion: "${String(unconfirmedVersion)}". Must be "error", "warn", or "allow".`
    );
  }

  const { onVersionLifecycle } = config;
  if (
    onVersionLifecycle !== undefined &&
    onVersionLifecycle !== null &&
    typeof onVersionLifecycle !== "function"
  ) {
    throw new Error(
      `Invalid onVersionLifecycle: ${String(onVersionLifecycle)}. Must be a function, null, or undefined.`
    );
  }

  return {
    baseUrl: baseUrl.replace(/\/+$/, ""), // Strip trailing slashes
    timeout: config.timeout ?? getEnvInt(ENV_TIMEOUT) ?? DEFAULT_TIMEOUT,
    pageSize: config.pageSize ?? getEnvInt(ENV_PAGE_SIZE) ?? DEFAULT_PAGE_SIZE,
    maxItems: config.maxItems ?? getEnvInt(ENV_MAX_ITEMS) ?? DEFAULT_MAX_ITEMS,
    version,
    unconfirmedVersion: config.unconfirmedVersion,
    onVersionLifecycle: config.onVersionLifecycle,
  };
}
