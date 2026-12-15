/**
 * Version lifecycle signals (ADR 0032): `Deprecation`, `Sunset`, and `Link`
 * relations on protocol responses.
 */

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
  /** The client's base URL */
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
  /** `Deprecation`: `@<unix-timestamp>`, or another form kept as raw */
  deprecation?: VersionLifecycleDate;
  /** `Sunset`: an HTTP-date */
  sunset?: VersionLifecycleDate;
  /** Targets of the lifecycle `Link` relations, as sent */
  links: Partial<Record<VersionLifecycleSignal, string>>;
}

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

function parseHttpDate(raw: string): VersionLifecycleDate {
  const time = Date.parse(raw.trim());
  return Number.isNaN(time) ? { raw } : { raw, date: new Date(time) };
}

/** Reads the lifecycle relations from a `Link` header (RFC 8288). */
function parseLinks(header: string): Partial<Record<VersionLifecycleSignal, string>> {
  const links: Partial<Record<VersionLifecycleSignal, string>> = {};
  // Split on commas that start a new link-value; a comma inside a parameter stays
  for (const part of header.split(/,(?=\s*<)/)) {
    const match = /^\s*<([^>]*)>(.*)$/s.exec(part);
    if (!match) continue;
    const rel = /;\s*rel\s*=\s*(?:"([^"]*)"|([^\s;,]+))/i.exec(match[2]);
    const relations = (rel?.[1] ?? rel?.[2] ?? "").toLowerCase().split(/\s+/);
    for (const relation of relations) {
      const signal = LINK_RELATIONS.find(r => r === relation);
      if (signal && links[signal] === undefined) links[signal] = match[1];
    }
  }
  return links;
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

  const servedVersion = headers.get("CG-Version-Served")?.trim() || undefined;
  return { ...context, servedVersion, signals, deprecation, sunset, links };
}

// Default logging is deduplicated across every client in the process, so
// pagination and `forVersion()` views don't repeat a warning.
const loggedLifecycle = new Set<string>();

/**
 * The default lifecycle handler: one `console.warn` per base URL, served
 * version, and signal. Only `deprecation` and `sunset` warn; the other `Link`
 * relations are informational and reach only a configured callback.
 *
 * @internal
 */
export function logLifecycle(event: VersionLifecycleEvent): void {
  const version = event.servedVersion ?? event.requestedVersion ?? "default";
  for (const signal of event.signals) {
    if (signal !== "deprecation" && signal !== "sunset") continue;
    const key = `${event.baseUrl}\u0000${version}\u0000${signal}`;
    if (loggedLifecycle.has(key)) continue;
    loggedLifecycle.add(key);
    const when = signal === "deprecation" ? event.deprecation : event.sunset;
    const date = when?.date?.toISOString() ?? when?.raw;
    const successor = event.links["successor-version"];
    console.warn(
      `[@common-grants/sdk] Protocol version ${version} at ${event.baseUrl} ` +
        (signal === "deprecation" ? "is deprecated" : "has a sunset date") +
        (date ? ` (${date})` : "") +
        (event.links[signal] ? `; see ${event.links[signal]}` : "") +
        (successor ? `; successor: ${successor}` : "") +
        ". Pass onVersionLifecycle to handle this, or null to silence it."
    );
  }
}
