/**
 * Errors raised by the CommonGrants client.
 *
 * ```
 * ApiError                         status, headers, parsed error body when present
 * └── VersionError                 supported, defaultVersion, discovery (optional)
 *     ├── VersionMalformedError    400 version.malformed; adds requested
 *     ├── VersionConflictError     400 version.conflict
 *     └── VersionUnsupportedError  406 version.unsupported; adds requested, scope
 *         └── VersionRetiredError  406 version.retired; adds sunset
 * VersionMismatchError             client-side: served major.minor differs on a 2xx
 *                                  response, or the CG-Version-Served value is
 *                                  malformed or folded
 * UnconfirmedVersionError          client-side: no CG-Version-Served on a 2xx response
 * VersionNegotiationError          client-side: negotiate() found no overlapping version
 * ```
 */

import { ErrorSchema } from "../schemas/zod/responses.js";
import type { ErrorResponse, VersionErrorDetail, VersionErrorScope } from "../types.js";

const MAX_MESSAGE_LENGTH = 1000;

function truncate(text: string): string {
  return text.length <= MAX_MESSAGE_LENGTH ? text : `${text.slice(0, MAX_MESSAGE_LENGTH)}...`;
}

/**
 * Sets `status` on a parsed JSON error body to the HTTP status, so a missing or
 * stale body status doesn't fail or mislead schema validation. Anything other
 * than a plain object (strings, `null`, arrays) is returned unchanged.
 *
 * @internal
 */
export function withHttpStatus(body: unknown, status: number): unknown {
  if (typeof body !== "object" || body === null || Array.isArray(body)) return body;
  return { ...body, status };
}

// =============================================================================
// ApiError
// =============================================================================

/**
 * Thrown when the API answers with a non-2xx status, or with a 2xx status and a
 * body that isn't valid JSON.
 *
 * Branch on `status`; read `error` for the parsed `ErrorSchema` body when the
 * response carried one. A body that isn't a JSON error envelope, such as a
 * proxy's HTML page, leaves `error` undefined and puts the raw text (or the
 * status text) in `message`.
 *
 * For a 2xx response whose body isn't valid JSON, `status` is that 2xx status,
 * `error` is undefined, and `message` names the status and `Content-Type` but
 * never quotes the body, which could hold grant or applicant data.
 *
 * @example
 * ```ts
 * try {
 *   await client.opportunities.get(id);
 * } catch (err) {
 *   if (err instanceof ApiError && err.status === 404) return null;
 *   throw err;
 * }
 * ```
 */
export class ApiError extends Error {
  /** HTTP status code of the response */
  public readonly status: number;
  /** Response headers */
  public readonly headers: Headers;
  /** The parsed error body, when the response matched `ErrorSchema` */
  public readonly error?: ErrorResponse;

  constructor(status: number, headers: Headers, error?: ErrorResponse, message?: string) {
    super(message ?? error?.message ?? `HTTP ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.headers = headers;
    this.error = error;
  }

  /**
   * Builds an `ApiError` from a non-2xx response, reading its body.
   *
   * @param response - The failed response; its body is consumed
   * @param context - Message prefix, e.g. `"Failed to get opportunity 123"`
   */
  static async fromResponse(response: Response, context?: string): Promise<ApiError> {
    let text = "";
    try {
      text = await response.text();
    } catch {
      // Body already read or unreadable: fall back to the status text
    }
    let error: ErrorResponse | undefined;
    try {
      const parsed = ErrorSchema.safeParse(withHttpStatus(JSON.parse(text), response.status));
      if (parsed.success) error = parsed.data;
    } catch {
      // Not JSON (e.g. a gateway's HTML page)
    }
    const detail = error?.message ?? (truncate(text.trim()) || response.statusText);
    const statusLine = detail ? `${response.status} ${detail}` : `${response.status}`;
    const message = context ? `${context}: ${statusLine}` : statusLine;
    return new ApiError(response.status, response.headers, error, message);
  }
}

/**
 * Parses a 2xx response body as JSON, throwing an `ApiError` when it isn't. The
 * message never includes body text, which could hold grant or applicant data.
 *
 * @param response - The successful response; its body is consumed
 * @param context - Message prefix, e.g. `"Failed to get opportunity 123"`
 *
 * @internal
 */
export async function parseJson(response: Response, context: string): Promise<unknown> {
  // Read outside the try, so a failed read isn't reported as invalid JSON
  const bytes = await response.arrayBuffer();
  try {
    // Strict decoding, so invalid UTF-8 fails instead of parsing with replacement characters
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    const contentType = response.headers.get("content-type")?.trim();
    const received = `HTTP ${response.status}${contentType ? `, Content-Type: ${contentType}` : ""}`;
    const suffix = new TextDecoder().decode(bytes).trim() ? "" : ", got empty body";
    const message = `${context}: expected JSON response (${received})${suffix}`;
    throw new ApiError(response.status, response.headers, undefined, message);
  }
}

// =============================================================================
// Version errors (ADR 0032)
// =============================================================================

/**
 * Thrown when the API rejects the requested protocol version with one of the
 * `version.*` errors. Branch on the subclass or `code`; retry with a version
 * from `supported`.
 *
 * `requested`, `scope`, and `sunset` live only on the subclasses that carry
 * them (`VersionMalformedError`, `VersionUnsupportedError`,
 * `VersionRetiredError`). Narrowing `code` doesn't narrow the class, so to
 * read them branch with `instanceof` on the subclass, or read them from
 * `detail` after checking `detail.code`.
 */
export class VersionError extends ApiError {
  public readonly code: VersionErrorDetail["code"];
  public readonly supported: string[];
  public readonly defaultVersion: string;
  public readonly discovery?: string;
  /** The first entry of the response's `errors`, which describes the rejection */
  public readonly detail: VersionErrorDetail;

  constructor(
    status: number,
    headers: Headers,
    error: ErrorResponse | undefined,
    detail: VersionErrorDetail
  ) {
    super(status, headers, error, detail.message);
    this.name = "VersionError";
    this.detail = detail;
    this.code = detail.code;
    this.supported = detail.supported;
    this.defaultVersion = detail.defaultVersion;
    this.discovery = detail.discovery;
  }
}

type DetailFor<C extends VersionErrorDetail["code"]> = Extract<VersionErrorDetail, { code: C }>;

/** `CG-Version` wasn't a `MAJOR.MINOR.PATCH` version (400 `version.malformed`). */
export class VersionMalformedError extends VersionError {
  declare public readonly code: "version.malformed";
  /** The raw header value the server received */
  public readonly requested: string;

  constructor(
    status: number,
    headers: Headers,
    error: ErrorResponse | undefined,
    detail: DetailFor<"version.malformed">
  ) {
    super(status, headers, error, detail);
    this.name = "VersionMalformedError";
    this.requested = detail.requested;
  }
}

/** The request carried more than one `CG-Version` value (400 `version.conflict`). */
export class VersionConflictError extends VersionError {
  declare public readonly code: "version.conflict";

  constructor(
    status: number,
    headers: Headers,
    error: ErrorResponse | undefined,
    detail: DetailFor<"version.conflict">
  ) {
    super(status, headers, error, detail);
    this.name = "VersionConflictError";
  }
}

/**
 * The requested version isn't served (406 `version.unsupported`). Also the
 * base of `VersionRetiredError`, since ADR 0032 handles both the same way.
 */
export class VersionUnsupportedError extends VersionError {
  declare public readonly code: "version.unsupported" | "version.retired";
  /** The version requested */
  public readonly requested: string;
  /** Whether the whole API or only this route doesn't serve it */
  public readonly scope: VersionErrorScope;

  constructor(
    status: number,
    headers: Headers,
    error: ErrorResponse | undefined,
    detail: DetailFor<"version.unsupported" | "version.retired">
  ) {
    super(status, headers, error, detail);
    this.name = "VersionUnsupportedError";
    this.requested = detail.requested;
    this.scope = detail.scope;
  }
}

/** The requested version has been retired (406 `version.retired`). */
export class VersionRetiredError extends VersionUnsupportedError {
  declare public readonly code: "version.retired";
  /** When the version was retired, as the RFC 3339 string the server sent */
  public readonly sunset: string;

  constructor(
    status: number,
    headers: Headers,
    error: ErrorResponse | undefined,
    detail: DetailFor<"version.retired">
  ) {
    super(status, headers, error, detail);
    this.name = "VersionRetiredError";
    this.sunset = detail.sunset;
  }
}

/**
 * Builds the `VersionError` subclass matching `detail.code`.
 *
 * @internal
 */
export function createVersionError(
  status: number,
  headers: Headers,
  error: ErrorResponse | undefined,
  detail: VersionErrorDetail
): VersionError {
  switch (detail.code) {
    case "version.malformed":
      return new VersionMalformedError(status, headers, error, detail);
    case "version.conflict":
      return new VersionConflictError(status, headers, error, detail);
    case "version.unsupported":
      return new VersionUnsupportedError(status, headers, error, detail);
    case "version.retired":
      return new VersionRetiredError(status, headers, error, detail);
  }
}

// =============================================================================
// Client-side version errors
// =============================================================================

/**
 * Longer `CG-Version-Served` values are malformed.
 *
 * @internal
 */
export const MAX_SERVED_VERSION_LENGTH = 32;

/**
 * Thrown when a successful response was served at a different major or minor
 * protocol version than the client requested. A patch difference is allowed.
 * Also thrown when `CG-Version-Served` is malformed (not `MAJOR.MINOR.PATCH`
 * with no leading zeros, or longer than 32 characters) or folds several values
 * into one header. `served` holds the full value; the message cuts it to 32
 * characters.
 */
export class VersionMismatchError extends Error {
  constructor(
    public readonly requested: string,
    public readonly served: string
  ) {
    const shown =
      served.length > MAX_SERVED_VERSION_LENGTH
        ? `${served.slice(0, MAX_SERVED_VERSION_LENGTH)}...`
        : served;
    super(`Requested protocol version ${requested} but the API served ${shown}`);
    this.name = "VersionMismatchError";
  }
}

/**
 * Thrown when a successful protocol response doesn't confirm the requested
 * version with `CG-Version-Served` and `unconfirmedVersion` resolves to `"error"`.
 */
export class UnconfirmedVersionError extends Error {
  constructor(public readonly requested: string) {
    super(
      `Requested protocol version ${requested} but the response has no CG-Version-Served ` +
        `header, so the version it was served at is unconfirmed. Either the server predates ` +
        `version negotiation, or this is a cross-origin response whose ` +
        `Access-Control-Expose-Headers doesn't include CG-Version-Served. Request an earlier ` +
        `version, or set unconfirmedVersion to "warn" or "allow" to read it anyway.`
    );
    this.name = "UnconfirmedVersionError";
  }
}

/**
 * Thrown by `negotiate()` when the API's discovery document lists no top-level
 * version the SDK supports.
 */
export class VersionNegotiationError extends Error {
  constructor(
    /** The top-level versions the API lists */
    public readonly serverVersions: readonly string[],
    /** The versions the SDK supports */
    public readonly supportedVersions: readonly string[]
  ) {
    super(
      `Cannot negotiate a protocol version: the API lists ${serverVersions.join(", ")} ` +
        `and the SDK supports ${supportedVersions.join(", ")}.`
    );
    this.name = "VersionNegotiationError";
  }
}
