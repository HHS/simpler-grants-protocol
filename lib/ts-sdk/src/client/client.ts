/**
 * Main HTTP client for the CommonGrants API.
 */

import { type ClientConfig, type ResolvedConfig, resolveConfig } from "./config.js";
import { Auth, buildAuthHeaders, type AuthMethod } from "./auth.js";
import { Opportunities } from "./resources/opportunities.js";
import { Awards } from "./resources/awards.js";
import { EXTENSIBLE_SCHEMA_MAP } from "../extensions/types.js";
import {
  AwardBaseSchema,
  OkSchema,
  VersionDiscoverySchema,
  VersionErrorResponseSchema,
} from "../schemas/index.js";
import { parseBatch, type OnParseError, type ParseFailure } from "./results.js";
import {
  ApiError,
  parseJson,
  UnconfirmedVersionError,
  VersionMismatchError,
  createVersionError,
  withHttpStatus,
} from "./errors.js";
import {
  isServedVersion,
  logLifecycle,
  readLifecycle,
  reportedBaseUrl,
  warnUnconfirmed,
} from "./lifecycle.js";
import type { Paginated, VersionDiscovery } from "../types.js";
import type { z } from "zod";

const VERSION_HEADER = "CG-Version";
/** @internal */
export const VERSION_SERVED_HEADER = "CG-Version-Served";
const PROTOCOL_PREFIX = "/common-grants/";
const DISCOVERY_PATH = "/common-grants/versions";

function normalizePathname(path: string): string {
  return `/${path.split("?")[0].replace(/^\/+|\/+$/g, "")}`;
}

/** @internal */
export function isVersionedPath(path: string): boolean {
  const pathname = normalizePathname(path);
  return pathname.startsWith(PROTOCOL_PREFIX) && pathname !== DISCOVERY_PATH;
}

const VersionDiscoveryResponseSchema = OkSchema(VersionDiscoverySchema);

/** @internal */
export function majorMinor(version: string): string {
  return version.trim().split(".").slice(0, 2).join(".");
}

/** Whether `version` is earlier than `0.6.0`, the first contract that requires `CG-Version-Served`. */
function predatesServedHeader(version: string): boolean {
  const match = /^\s*(\d+)\.(\d+)/.exec(version);
  // An unparseable version can't be compared; treat it as legacy and warn
  if (!match) return true;
  const [major, minor] = [Number(match[1]), Number(match[2])];
  return major === 0 && minor < 6;
}

/**
 * Cancels a body nobody will read, so it doesn't hold the connection. Not awaited,
 * and failures are ignored: neither may delay or replace the caller's error.
 */
function discardBody(response: Response): void {
  try {
    response.body?.cancel().catch(() => {});
  } catch {
    // Nothing to do: the body is being dropped anyway
  }
}

// =============================================================================
// Options interfaces
// =============================================================================

/** Options for GET requests */
export interface GetOptions {
  /** Query parameters to append to the URL */
  params?: Record<string, string | number | boolean>;
  /** Abort signal for cancellation */
  signal?: AbortSignal;
}

/** Options for POST requests */
export interface PostOptions {
  /** Abort signal for cancellation */
  signal?: AbortSignal;
}

/** Options for the fetchMany auto-pagination method. */
export interface FetchManyOptions<T = unknown> {
  /** Starting page number (default: 1) */
  page?: number;
  /** Items per page (uses client default if not specified) */
  pageSize?: number;
  /** Maximum total items to fetch (uses client default if not specified) */
  maxItems?: number;
  /** Abort signal for cancellation */
  signal?: AbortSignal;
  /** HTTP method (default: "GET") */
  method?: "GET" | "POST";
  /** Request body for POST requests (pagination will be merged in) */
  body?: Record<string, unknown>;
  /** Schema to parse/validate each item (any object with a `.safeParse()` method, e.g. a Zod schema) */
  schema?: { safeParse: (data: unknown) => z.ZodSafeParseResult<T> };
  /** Row-parse failure handling: partition into `errors` (default) or throw on first failure */
  onParseError?: OnParseError;
}

// =============================================================================
// Client class
// =============================================================================

/**
 * HTTP client for interacting with the CommonGrants API.
 *
 * @example
 * ```ts
 * import { Client, Auth } from "@common-grants/sdk/client";
 *
 * const client = new Client({
 *   baseUrl: "https://api.example.org",
 *   auth: Auth.bearer("your-token"),
 * });
 *
 * // Get an opportunity
 * const opp = await client.opportunities.get("opp-123");
 * console.log(opp.title);
 *
 * // List opportunities
 * const list = await client.opportunities.list({ page: 1 });
 * ```
 */
export class Client {
  private readonly config: ResolvedConfig;
  private readonly auth: AuthMethod;

  /** Opportunities resource namespace (base schema; plugin-typed via plugin.getClient()) */
  // resource-slot
  public readonly opportunities: Opportunities;

  /** Awards resource namespace (base schema for plain and plugin-built clients). */
  // resource-slot
  public readonly awards: Awards;

  // =============================================================================
  // Client constructor
  // =============================================================================

  constructor(options: ClientConfig & { auth?: AuthMethod }) {
    this.config = resolveConfig(options);
    this.auth = options.auth ?? Auth.none();

    this.opportunities = new Opportunities(this, EXTENSIBLE_SCHEMA_MAP.Opportunity);
    this.awards = new Awards(this, AwardBaseSchema);
  }

  // =============================================================================
  // Client.fetch - raw fetch with auth
  // =============================================================================

  /**
   * Makes an authenticated fetch request to the API.
   * This is the lowest-level method - use `get()` or `post()` for convenience.
   *
   * Sends `CG-Version` on protocol routes when a version is configured. A
   * `CG-Version` in `init.headers` replaces it, in any letter case. Version
   * checks run only when the request carries `CG-Version`, and
   * `CG-Version-Served` is checked only on successful responses. An error
   * response that isn't a version error is returned unchanged. Responses on
   * protocol routes that carry `Deprecation`, `Sunset`, or a lifecycle `Link`
   * relation are passed to `onVersionLifecycle`.
   *
   * @param path - API path (will be appended to baseUrl)
   * @param init - Fetch init options
   * @returns Fetch Response
   *
   * @throws {VersionError} If the API rejects the requested protocol version
   *   (as `VersionMalformedError`, `VersionConflictError`,
   *   `VersionUnsupportedError`, or `VersionRetiredError`)
   * @throws {VersionMismatchError} If a successful response is served at a different major or
   *   minor version than the one sent
   * @throws {UnconfirmedVersionError} If a successful protocol response omits
   *   `CG-Version-Served` and `unconfirmedVersion` resolves to `"error"`
   *
   * @example
   * ```ts
   * const response = await client.fetch("/common-grants/opportunities", {
   *   method: "DELETE",
   * });
   * ```
   */
  async fetch(path: string, init?: RequestInit): Promise<Response> {
    const url = this.url(path);
    const headers = new Headers({
      "Content-Type": "application/json",
      ...buildAuthHeaders(this.auth),
      ...this.versionHeaders(path),
    });
    // Headers keys are case-insensitive, so caller values replace defaults in any letter case
    new Headers(init?.headers).forEach((value, key) => headers.set(key, value));

    const response = await fetch(url, {
      ...init,
      headers,
      signal: init?.signal ?? AbortSignal.timeout(this.config.timeout),
    });

    const sentVersion = headers.get(VERSION_HEADER);
    const versioned = isVersionedPath(path);
    // Only a request that named a version can be rejected for it
    if (sentVersion !== null) {
      await this.throwIfVersionError(response);
      if (response.ok) {
        try {
          this.checkServedVersion(response, sentVersion);
          if (versioned) this.checkConfirmedVersion(response, sentVersion);
        } catch (error) {
          discardBody(response);
          throw error;
        }
      }
    }
    // A response that failed a version check has thrown by now and isn't reported
    if (versioned) this.reportLifecycle(path, response, sentVersion ?? undefined);
    return response;
  }

  /** `CG-Version` header for protocol routes; the discovery route and custom routes ignore it. */
  protected versionHeaders(path: string): Record<string, string> {
    const { version } = this.config;
    if (!version || !isVersionedPath(path)) return {};
    return { [VERSION_HEADER]: version };
  }

  /** Throws a `VersionError` when a 400 or 406 body is a version error; other bodies are left for the caller. */
  private async throwIfVersionError(response: Response): Promise<void> {
    if (response.status !== 400 && response.status !== 406) return;
    let body: unknown;
    try {
      // Clone so callers can still read the body of a non-version error
      body = await response.clone().json();
    } catch {
      return;
    }
    const parsed = VersionErrorResponseSchema.safeParse(withHttpStatus(body, response.status));
    if (parsed.success) {
      discardBody(response);
      throw createVersionError(
        response.status,
        response.headers,
        parsed.data,
        parsed.data.errors[0]
      );
    }
  }

  /** Throws when `CG-Version-Served` isn't a single `MAJOR.MINOR.PATCH` version or its major/minor differs. */
  private checkServedVersion(response: Response, requested: string): void {
    const served = response.headers.get(VERSION_SERVED_HEADER)?.trim();
    // No (or a blank) header means an unconfirmed response, not a mismatch
    if (!served) return;
    if (!isServedVersion(served) || majorMinor(served) !== majorMinor(requested)) {
      throw new VersionMismatchError(requested, served);
    }
  }

  /** Applies `unconfirmedVersion` to a 2xx response with no `CG-Version-Served`. */
  private checkConfirmedVersion(response: Response, requested: string): void {
    if (response.headers.get(VERSION_SERVED_HEADER)?.trim()) return;
    const policy =
      this.config.unconfirmedVersion ?? (predatesServedHeader(requested) ? "warn" : "error");
    if (policy === "error") throw new UnconfirmedVersionError(requested);
    if (policy === "allow") return;
    warnUnconfirmed(reportedBaseUrl(this.config.baseUrl), requested);
  }

  /** Passes lifecycle headers to `onVersionLifecycle`, or logs them by default. */
  private reportLifecycle(path: string, response: Response, requestedVersion?: string): void {
    const { onVersionLifecycle } = this.config;
    if (onVersionLifecycle === null) return;
    const event = readLifecycle(response.headers, {
      baseUrl: reportedBaseUrl(this.config.baseUrl),
      path: normalizePathname(path),
      status: response.status,
      requestedVersion,
    });
    if (!event) return;
    const report = (error: unknown) =>
      console.warn("[@common-grants/sdk] onVersionLifecycle callback failed:", error);
    try {
      const result: unknown = (onVersionLifecycle ?? logLifecycle)(event);
      // An async callback's rejection must not surface as an unhandled rejection
      if (result && typeof (result as PromiseLike<void>).then === "function") {
        (result as PromiseLike<void>).then(undefined, report);
      }
    } catch (error) {
      report(error);
    }
  }

  // =============================================================================
  // Client.get - GET request helper
  // =============================================================================

  /**
   * Makes an authenticated GET request to the API.
   *
   * @param path - API path (will be appended to baseUrl)
   * @param options - GET request options
   * @returns Fetch Response
   *
   * @example
   * ```ts
   * const response = await client.get("/common-grants/opportunities", {
   *   params: { page: 1, pageSize: 10 }
   * });
   * const data = await response.json();
   * ```
   */
  async get(path: string, options?: GetOptions): Promise<Response> {
    let fullPath = path;

    // Append query params if provided. Parse the path against a placeholder
    // origin: fetch() prepends the baseUrl, so it must not leak into fullPath.
    if (options?.params && Object.keys(options.params).length > 0) {
      const url = new URL(path, "http://placeholder");
      for (const [key, value] of Object.entries(options.params)) {
        url.searchParams.set(key, String(value));
      }
      fullPath = url.pathname + url.search;
    }

    return this.fetch(fullPath, {
      method: "GET",
      signal: options?.signal,
    });
  }

  // =============================================================================
  // Client.post - POST request helper
  // =============================================================================

  /**
   * Makes an authenticated POST request to the API.
   *
   * @param path - API path (will be appended to baseUrl)
   * @param body - Request body (will be JSON stringified)
   * @param options - POST request options
   * @returns Fetch Response
   *
   * @example
   * ```ts
   * const response = await client.post("/common-grants/opportunities/search", {
   *   filters: { status: "open" },
   *   pagination: { page: 1, pageSize: 10 }
   * });
   * const data = await response.json();
   * ```
   */
  async post(path: string, body: unknown, options?: PostOptions): Promise<Response> {
    return this.fetch(path, {
      method: "POST",
      body: JSON.stringify(body),
      signal: options?.signal,
    });
  }

  // =============================================================================
  // Client.put / Client.patch - write request helpers
  // =============================================================================

  /**
   * Makes an authenticated PUT request to the API.
   *
   * @param path - API path (will be appended to baseUrl)
   * @param body - Request body (will be JSON stringified)
   * @param options - Request options
   * @returns Fetch Response
   */
  async put(path: string, body: unknown, options?: PostOptions): Promise<Response> {
    return this.fetch(path, {
      method: "PUT",
      body: JSON.stringify(body),
      signal: options?.signal,
    });
  }

  /**
   * Makes an authenticated PATCH request to the API.
   *
   * @param path - API path (will be appended to baseUrl)
   * @param body - Request body (will be JSON stringified)
   * @param options - Request options
   * @returns Fetch Response
   */
  async patch(path: string, body: unknown, options?: PostOptions): Promise<Response> {
    return this.fetch(path, {
      method: "PATCH",
      body: JSON.stringify(body),
      signal: options?.signal,
    });
  }

  // =============================================================================
  // Client.getVersions - version discovery
  // =============================================================================

  /**
   * Fetches the protocol versions the API serves from `GET /common-grants/versions`.
   * The discovery route ignores `CG-Version`, so none is sent.
   *
   * @param options - Request options
   * @returns The parsed discovery document, or `null` if the API doesn't publish
   *   one (a 404 means it serves a single version it doesn't advertise)
   * @throws {ApiError} If the API answers with a status other than 2xx or 404, or
   *   with a 2xx body that isn't JSON
   * @throws {ZodError} If the response doesn't match the schema
   *
   * @example
   * ```ts
   * const discovery = await client.getVersions();
   * console.log(discovery?.versions, discovery?.defaultVersion);
   * ```
   */
  async getVersions(options?: { signal?: AbortSignal }): Promise<VersionDiscovery | null> {
    const response = await this.get(DISCOVERY_PATH, options);
    if (response.status === 404) {
      discardBody(response);
      return null;
    }
    if (!response.ok) {
      throw await ApiError.fromResponse(response, "Failed to get versions");
    }
    const json = await parseJson(response, "Failed to get versions");
    return VersionDiscoveryResponseSchema.parse(json).data;
  }

  // =============================================================================
  // Client.fetchMany - auto-pagination
  // =============================================================================

  /**
   * Fetches all items from a paginated endpoint with auto-pagination.
   *
   * @param path - API path (will be appended to baseUrl)
   * @param options - Pagination options
   * @returns All items aggregated from paginated responses
   *
   * @example
   * ```ts
   * // GET with auto-pagination
   * const result = await client.fetchMany<Opportunity>("/common-grants/opportunities");
   *
   * // POST with auto-pagination (for search endpoints)
   * const searched = await client.fetchMany<Opportunity>("/common-grants/opportunities/search", {
   *   method: "POST",
   *   body: { filters: { status: "open" } }
   * });
   * ```
   */
  async fetchMany<T>(
    path: string,
    options?: FetchManyOptions<T>
  ): Promise<Paginated<T> & { errors: ParseFailure[] }> {
    // Set defaults.
    const pageSize = options?.pageSize ?? this.config.pageSize;
    const maxItems = options?.maxItems ?? this.config.maxItems;
    const method = options?.method ?? "GET";
    const startPage = options?.page ?? 1;

    // Fetch first page so we always have firstPageJson.
    const firstResult = await this.fetchOnePage<T>(path, method, startPage, pageSize, options);
    const firstPageJson = firstResult.json;
    const allItems: T[] = [...firstResult.items.slice(0, maxItems)];
    // Per-row parse failures aggregate across pages; each failure's `index` is
    // relative to its own page's rows. Failures are reported for every fetched
    // row — including rows past the maxItems cap, which truncates items only.
    const allErrors: ParseFailure[] = [...firstResult.errors];

    // Fetch remaining pages, up to maxItems.
    let currentPage = startPage + 1;
    while (allItems.length < maxItems && !firstResult.isLastPage) {
      const result = await this.fetchOnePage<T>(path, method, currentPage, pageSize, options);

      // Add items up to maxItems limit.
      const remainingCapacity = maxItems - allItems.length;
      allItems.push(...result.items.slice(0, remainingCapacity));
      allErrors.push(...result.errors);

      // Stop if we've fetched all available items.
      if (result.isLastPage || allItems.length >= maxItems) break;
      currentPage++;
    }

    // Return the results.
    return {
      ...firstPageJson,
      items: allItems,
      errors: allErrors,
      paginationInfo: {
        ...firstPageJson.paginationInfo,
        page: 1,
        pageSize: allItems.length,
      },
    } as Paginated<T> & { errors: ParseFailure[] };
  }

  // =============================================================================
  // Private helper functions
  // =============================================================================

  /**
   * Fetches a single page from a paginated endpoint and returns the parsed
   * items plus metadata needed to drive fetchMany's aggregation loop.
   */
  private async fetchOnePage<T>(
    path: string,
    method: "GET" | "POST",
    currentPage: number,
    pageSize: number,
    options?: FetchManyOptions<T>
  ): Promise<{
    json: Paginated<unknown>;
    items: T[];
    errors: ParseFailure[];
    isLastPage: boolean;
    totalPages: number | undefined;
  }> {
    let response: Response;

    // Fetch the page.
    if (method === "POST") {
      // Add pagination to the request body if it's a POST request.
      const requestBody = {
        ...options?.body,
        pagination: { page: currentPage, pageSize },
      };
      response = await this.post(path, requestBody, { signal: options?.signal });
    } else {
      // Add pagination to the request params if it's a GET request.
      response = await this.get(path, {
        params: { page: currentPage, pageSize },
        signal: options?.signal,
      });
    }

    // Throw an error if the response is not OK.
    if (!response.ok) {
      throw await ApiError.fromResponse(response, `Failed to fetch ${path}`);
    }

    // Parse/validate items if schema is provided; valid rows partition into
    // `items`, per-row failures into `errors` (or throw under "throw").
    const json = (await parseJson(response, `Failed to fetch ${path}`)) as Paginated<unknown>;
    const { items: rawItems, paginationInfo } = json;
    const { items, errors } = options?.schema
      ? parseBatch(options.schema, rawItems, options?.onParseError ?? "collect")
      : { items: rawItems as T[], errors: [] as ParseFailure[] };

    // Determine if this is the last page from the RAW row count — a
    // parse-shrunk page must not read as the last page.
    const totalPages = paginationInfo.totalPages ?? undefined;
    const isLastPage =
      rawItems.length < pageSize ||
      (totalPages !== undefined && currentPage >= totalPages) ||
      rawItems.length === 0;

    // Return the results.
    return { json, items, errors, isLastPage, totalPages };
  }

  /** Constructs the full URL for an API path. */
  private url(path: string): string {
    // Ensure path starts with /
    const normalizedPath = path.startsWith("/") ? path : `/${path}`;
    return `${this.config.baseUrl}${normalizedPath}`;
  }

  /** Gets the resolved client configuration. */
  getConfig(): ResolvedConfig {
    return { ...this.config };
  }
}
