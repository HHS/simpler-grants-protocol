/**
 * Version lifecycle signals (ADR 0032): `Deprecation`, `Sunset`, and `Link`
 * relations on protocol responses.
 */

import { ProtocolVersionSchema } from "../schemas/zod/types.js";
import { MAX_SERVED_VERSION_LENGTH } from "./errors.js";

/** A kind of lifecycle signal a response can carry. */
export type VersionLifecycleSignal =
  "deprecation" | "sunset" | "successor-version" | "version-history";

/** A lifecycle date header: the raw value and, when it parses, the date. */
export interface VersionLifecycleDate {
  /** The header value as sent */
  raw: string;
  /** The parsed date, or undefined when the value doesn't parse */
  date?: Date;
}

/**
 * The lifecycle headers of one protocol response, passed to `onVersionLifecycle`.
 * Carries routes, versions, and dates only, never response bodies.
 */
export interface VersionLifecycleEvent {
  /** The client's base URL, without userinfo */
  baseUrl: string;
  /** The request path, without the query string */
  path: string;
  /** The HTTP status of the response */
  status: number;
  /** The version sent in `CG-Version`, if any */
  requestedVersion?: string;
  /** The version in `CG-Version-Served`, if any */
  servedVersion?: string;
  /** The signals present, in a fixed order */
  signals: VersionLifecycleSignal[];
  /** `Deprecation`: `@<unix-timestamp>` or an HTTP-date; anything else is kept raw */
  deprecation?: VersionLifecycleDate;
  /** `Sunset`: an HTTP-date */
  sunset?: VersionLifecycleDate;
  /** Targets of the lifecycle `Link` relations, as sent */
  links: Partial<Record<VersionLifecycleSignal, string>>;
}

/**
 * A callback for lifecycle events. It may be async: a function returning a
 * promise fits a `void` return, and the client logs a rejection instead of
 * throwing it. (`void | Promise<void>` would reject sync callbacks that return
 * a value, such as `e => events.push(e)`.)
 */
export type VersionLifecycleHandler = (event: VersionLifecycleEvent) => void;

const LINK_RELATIONS: readonly VersionLifecycleSignal[] = [
  "deprecation",
  "sunset",
  "successor-version",
  "version-history",
];

/** Parses `Deprecation`: `@<seconds>` (RFC 9745), else an HTTP-date, else raw only. */
function parseDeprecation(raw: string): VersionLifecycleDate {
  const value = raw.trim();
  const match = /^@(-?\d+)$/.exec(value);
  if (match) {
    const date = new Date(Number(match[1]) * 1000);
    return Number.isNaN(date.getTime()) ? { raw } : { raw, date };
  }
  return parseHttpDate(raw);
}

const MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split(" ");

// The three RFC 9110 HTTP-date forms; anything else is kept raw, as in the Python SDK
const IMF_OR_RFC850_DATE =
  /^[A-Za-z]{3,9}, (?<day>\d{2})(?<sep>[ -])(?<month>[A-Za-z]{3})\k<sep>(?<year>\d{2,4}) (?<time>\d{2}:\d{2}:\d{2}) GMT$/;
const ASCTIME_DATE =
  /^(?:mon|tue|wed|thu|fri|sat|sun) (?<month>[a-z]{3}) (?<day>[ \d]\d) (?<time>\d{2}:\d{2}:\d{2}) (?<year>\d{4})$/i;

function parseHttpDate(raw: string): VersionLifecycleDate {
  const value = raw.trim();
  const parts = (IMF_OR_RFC850_DATE.exec(value) ?? ASCTIME_DATE.exec(value))?.groups;
  if (!parts) return { raw };
  // Years below 100 follow Python's email.utils: 69-99 are 19xx, 00-68 are 20xx
  let year = Number(parts.year);
  if (year < 100) year += year > 68 ? 1900 : 2000;
  const month = MONTHS.indexOf(parts.month.toLowerCase()) + 1;
  const pad = (part: number | string, width = 2) => String(part).trim().padStart(width, "0");
  const iso = `${pad(year, 4)}-${pad(month)}-${pad(parts.day)}T${parts.time}.000Z`;
  const date = new Date(iso);
  // Date rolls over values such as February 31 or 24:00:00, so check it round-trips
  const valid = !Number.isNaN(date.getTime()) && date.toISOString() === iso;
  return valid ? { raw, date } : { raw };
}

// The start of a link-value (its target is unset when unclosed), a rel parameter, or
// any other quoted string. Quoted strings are consumed whole, so their content is
// never read as a link or a parameter; an unclosed one runs to the end.
const LINK_TOKEN =
  /,\s*<(?:([^<>]*)>)?|;\s*rel\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^\s;,"]+))|"(?:[^"\\]|\\.)*"?/gis;

/** Reads the lifecycle relations from a `Link` header (RFC 8288). */
function parseLinks(header: string): Partial<Record<VersionLifecycleSignal, string>> {
  const links: Partial<Record<VersionLifecycleSignal, string>> = {};
  let target: string | undefined;
  // The leading comma makes the first link-value start like the others
  for (const [token, uri, quotedRel, bareRel] of `,${header}`.matchAll(LINK_TOKEN)) {
    if (token.startsWith(",")) target = uri;
    const rel = quotedRel ?? bareRel;
    if (rel === undefined || target === undefined) continue;
    for (const relation of rel.toLowerCase().split(/\s+/)) {
      const signal = LINK_RELATIONS.find(r => r === relation);
      if (signal && links[signal] === undefined) links[signal] = target;
    }
    // Only a link's first rel parameter counts
    target = undefined;
  }
  return links;
}

/**
 * Whether a `CG-Version-Served` value is a protocol version of bounded length.
 *
 * @internal
 */
export function isServedVersion(value: string): boolean {
  return (
    value.length <= MAX_SERVED_VERSION_LENGTH && ProtocolVersionSchema.safeParse(value).success
  );
}

/**
 * A resolved `baseUrl` for logs and events: without userinfo, else unchanged.
 *
 * @internal
 */
export function reportedBaseUrl(baseUrl: string): string {
  const url = new URL(baseUrl);
  if (!url.username && !url.password) return baseUrl;
  url.username = "";
  url.password = "";
  return url.href.replace(/\/+$/, "");
}

/**
 * Builds a lifecycle event from a response's headers, or returns null when it
 * carries no lifecycle signal.
 *
 * @internal
 */
export function readLifecycle(
  headers: Headers,
  context: Pick<VersionLifecycleEvent, "baseUrl" | "path" | "status" | "requestedVersion">
): VersionLifecycleEvent | null {
  const deprecationHeader = headers.get("Deprecation");
  const sunsetHeader = headers.get("Sunset");
  const linkHeader = headers.get("Link");
  const links = linkHeader ? parseLinks(linkHeader) : {};
  const deprecation = deprecationHeader ? parseDeprecation(deprecationHeader) : undefined;
  const sunset = sunsetHeader ? parseHttpDate(sunsetHeader) : undefined;

  const signals = LINK_RELATIONS.filter(
    signal =>
      links[signal] !== undefined ||
      (signal === "deprecation" && deprecation) ||
      (signal === "sunset" && sunset)
  );
  if (signals.length === 0) return null;

  // Keep only a well-formed version: an unchecked header must not reach events or log keys
  const rawServed = headers.get("CG-Version-Served")?.trim();
  const servedVersion = rawServed && isServedVersion(rawServed) ? rawServed : undefined;
  return { ...context, servedVersion, signals, deprecation, sunset, links };
}

// Default logging is deduplicated across every client in the process, so
// pagination and `forVersion()` views don't repeat a warning. The cache is
// bounded: past MAX_LOGGED keys, the oldest is evicted first.
const MAX_LOGGED = 1024;
const loggedLifecycle = new Set<string>();

/**
 * Whether a warning key is new to the process-wide cache.
 *
 * @internal
 */
export function firstTime(key: string): boolean {
  if (loggedLifecycle.has(key)) return false;
  if (loggedLifecycle.size >= MAX_LOGGED) {
    loggedLifecycle.delete(loggedLifecycle.values().next().value!);
  }
  loggedLifecycle.add(key);
  return true;
}

/** Signals the default handler warns about; `version-history` alone is informational. */
const WARNED_SIGNALS: readonly VersionLifecycleSignal[] = [
  "deprecation",
  "sunset",
  "successor-version",
];

/**
 * The default lifecycle handler: one `console.warn` per base URL, served
 * version, and actionable signal (`deprecation`, `sunset`, or
 * `successor-version`). A `version-history` link alone is informational and
 * reaches only a configured callback.
 *
 * @internal
 */
export function logLifecycle(event: VersionLifecycleEvent): void {
  const version = event.servedVersion ?? event.requestedVersion ?? "default";
  for (const signal of event.signals) {
    if (!WARNED_SIGNALS.includes(signal)) continue;
    if (!firstTime(`${event.baseUrl}\u0000${version}\u0000${signal}`)) continue;
    // The signal may apply to this route only, so name it
    console.warn(
      `[@common-grants/sdk] Protocol version ${version} at ${event.baseUrl}${loggable(event.path)} ` +
        describeSignal(event, signal) +
        ". Pass onVersionLifecycle to handle this, or null to silence it."
    );
  }
}

const MAX_LOGGED_VALUE_LENGTH = 200;

/**
 * A server-supplied value cut to 200 characters, with everything but printable
 * ASCII escaped as in the Python SDK, such as `\x1b`.
 */
function loggable(value: string): string {
  const shown =
    value.length > MAX_LOGGED_VALUE_LENGTH
      ? `${value.slice(0, MAX_LOGGED_VALUE_LENGTH)}...`
      : value;
  return shown.replace(/[^\x20-\x7e]/g, char => {
    const hex = char.charCodeAt(0).toString(16);
    return hex.length > 2 ? `\\u${hex.padStart(4, "0")}` : `\\x${hex.padStart(2, "0")}`;
  });
}

function describeSignal(event: VersionLifecycleEvent, signal: VersionLifecycleSignal): string {
  const target = event.links[signal];
  const see = (link?: string) => (link ? `; see ${loggable(link)}` : "");
  if (signal === "successor-version") {
    return `has a successor version (${loggable(target ?? "")})${see(event.links["version-history"])}`;
  }
  const when = signal === "deprecation" ? event.deprecation : event.sunset;
  const date = when?.date?.toISOString() ?? (when && loggable(when.raw));
  return (
    (signal === "deprecation" ? "is deprecated" : "has a sunset date") +
    (date ? ` (${date})` : "") +
    see(target)
  );
}

/**
 * Logs one warning per base URL and version for an unconfirmed response.
 *
 * @internal
 */
export function warnUnconfirmed(baseUrl: string, requested: string): void {
  if (!firstTime(`${baseUrl}\u0000${requested}\u0000unconfirmed`)) return;
  console.warn(
    `[@common-grants/sdk] ${baseUrl} didn't confirm protocol version ` +
      `${requested} with CG-Version-Served; reading the response as ${requested}. ` +
      `The server may predate version negotiation, or a cross-origin response's ` +
      `Access-Control-Expose-Headers may hide CG-Version-Served. ` +
      `Set unconfirmedVersion to "allow" to silence this or "error" to reject it.`
  );
}
