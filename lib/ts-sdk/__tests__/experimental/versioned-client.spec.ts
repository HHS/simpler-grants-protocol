/**
 * Tests for the experimental `VersionedClient`, which reads opportunities with
 * one protocol version's schemas, or unpinned with the latest.
 */

import { describe, it, expect, expectTypeOf, beforeAll, afterAll, afterEach, vi } from "vitest";
import {
  http,
  HttpResponse,
  setupConfirmingServer,
  createPaginatedHandler,
} from "../utils/mock-fetch.js";
import {
  ApiError,
  Auth,
  Client,
  UnconfirmedVersionError,
  VersionError,
  VersionMismatchError,
  VersionNegotiationError as RootVersionNegotiationError,
  VersionUnsupportedError,
} from "@/client";
import {
  VersionedClient,
  SUPPORTED_VERSIONS,
  LATEST_VERSION,
  VersionNegotiationError,
  type AnyVersionedClient,
  type ProtocolVersionInput,
  type UnpinnedClient,
  type VersionedClientConfig,
} from "@/experimental/client/index";
import type * as V04 from "@/experimental/schemas/v0_4/index";
import type * as V05 from "@/experimental/schemas/v0_5/index";
import type * as V06 from "@/experimental/schemas/v0_6/index";
import { FilterError } from "@/extensions";

// ############################################################################
// Fixtures
// ############################################################################

const BASE_URL = "https://api.example.org";
const OPP_ID = "ac201443-5480-4e36-9799-a39765225153";
const ORG_ID = "bc201443-5480-4e36-9799-a39765225153";
const AWD_ID = "cc201443-5480-4e36-9799-a39765225153";

const baseOpportunity = {
  id: OPP_ID,
  title: "Small business grant program",
  status: { value: "open" },
  description: "Funding for small businesses",
  createdAt: "2025-01-01T17:01:01Z",
  lastModifiedAt: "2025-01-02T12:00:00Z",
  identifiers: { "opp:us:fon": { id: "HHS-2025-001" } },
  funders: { primary: { id: ORG_ID, name: "Example Agency" } },
};

const detailsOpportunity = {
  ...baseOpportunity,
  awards: [{ id: AWD_ID, title: "Example Award" }],
};

const server = setupConfirmingServer();

const getUrl = `/common-grants/opportunities/${OPP_ID}`;
const detailsEnvelope = { status: 200, message: "Success", data: detailsOpportunity };

const versionErrorBody = {
  status: 406,
  message: "Version error",
  errors: [
    {
      field: "CG-Version",
      message: "Version 0.6.0 is not supported",
      code: "version.unsupported",
      requested: "0.6.0",
      scope: "operation",
      supported: ["0.4.0", "0.5.0"],
      defaultVersion: "0.5.0",
      discovery: "https://api.example.org/common-grants/versions",
    },
  ],
};

// ############################################################################
// Tests
// ############################################################################

describe("VersionedClient", () => {
  beforeAll(() => server.listen());
  afterEach(() => server.resetHandlers());
  afterAll(() => server.close());

  describe("version selection", () => {
    it("sends the latest version as CG-Version when pinned to it", async () => {
      let received: string | null = null;
      server.use(
        http.get(getUrl, ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json(detailsEnvelope);
        })
      );

      const client = new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.6.0" });
      await client.opportunities.get(OPP_ID);

      expect(client.protocolVersion).toBe("0.6.0");
      expect(received).toBe("0.6.0");
      expect(LATEST_VERSION).toBe("0.6.0");
      expect(SUPPORTED_VERSIONS).toEqual(["0.4.0", "0.5.0", "0.6.0"]);
    });

    it.each(["0.5", "0.5.0", "0.5.3"] as const)("normalizes %s to 0.5.0", async input => {
      let received: string | null = null;
      server.use(
        http.get(getUrl, ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json(detailsEnvelope);
        })
      );

      const client = new VersionedClient({ baseUrl: BASE_URL, protocolVersion: input });
      await client.opportunities.get(OPP_ID);

      expect(client.protocolVersion).toBe("0.5.0");
      expect(received).toBe("0.5.0");
    });

    it.each(["0.3.0", "1.0", "abc"])("throws listing supported versions for %s", input => {
      const create = () =>
        new VersionedClient({ baseUrl: BASE_URL, protocolVersion: input as never });

      expect(create).toThrow(/0\.4/);
      expect(create).toThrow(/0\.5/);
      expect(create).toThrow(/0\.6/);
    });
  });

  describe("per-version parsing", () => {
    const v04Client = () => new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.4.0" });
    const v06Client = () => new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.6.0" });

    it("get strips v0.5+ fields at v0.4 and keeps them at v0.6", async () => {
      server.use(http.get(getUrl, () => HttpResponse.json(detailsEnvelope)));

      const old = await v04Client().opportunities.get(OPP_ID);
      const latest = await v06Client().opportunities.get(OPP_ID);

      expect("funders" in old).toBe(false);
      expect("identifiers" in old).toBe(false);
      expect("awards" in old).toBe(false);
      expect(latest.funders?.primary?.name).toBe("Example Agency");
      expect(latest.identifiers).toBeDefined();
      expect(latest.awards).toHaveLength(1);
      expect(typeof latest.createdAt).toBe("string");
      expect(typeof old.createdAt).toBe("string");
    });

    it("get throws on a non-OK response", async () => {
      server.use(http.get(getUrl, () => HttpResponse.json({}, { status: 404 })));

      await expect(v06Client().opportunities.get(OPP_ID)).rejects.toThrow();
    });

    it("list strips v0.5+ fields at v0.4 and keeps them at v0.6", async () => {
      server.use(
        http.get(
          "/common-grants/opportunities",
          createPaginatedHandler({ items: [baseOpportunity] })
        )
      );

      const old = await v04Client().opportunities.list();
      const latest = await v06Client().opportunities.list();

      expect(old.items).toHaveLength(1);
      expect("funders" in old.items[0]).toBe(false);
      expect("identifiers" in old.items[0]).toBe(false);
      expect(latest.items[0].funders?.primary?.name).toBe("Example Agency");
      expect(typeof latest.items[0].createdAt).toBe("string");
    });

    it("list collects an invalid row without failing the batch", async () => {
      const invalid = { ...baseOpportunity, title: undefined };
      server.use(
        http.get(
          "/common-grants/opportunities",
          createPaginatedHandler({ items: [baseOpportunity, invalid] })
        )
      );

      const result = await v06Client().opportunities.list();

      expect(result.items).toHaveLength(1);
      expect(result.errors).toHaveLength(1);
    });

    it("search posts query and filters and parses per version", async () => {
      let body: unknown;
      const filters = { status: { operator: "in", value: ["open"] } };
      server.use(
        http.post("/common-grants/opportunities/search", async ({ request }) => {
          body = await request.json();
          return HttpResponse.json({
            status: 200,
            message: "Success",
            items: [baseOpportunity],
            paginationInfo: { page: 1, pageSize: 25, totalItems: 1, totalPages: 1 },
            filterInfo: { filters },
          });
        })
      );

      const old = await v04Client().opportunities.search({ query: "small", filters });
      const latest = await v06Client().opportunities.search({ query: "small", filters });

      expect(body).toMatchObject({ search: "small", filters });
      expect("funders" in old.items[0]).toBe(false);
      expect(latest.items[0].funders?.primary?.name).toBe("Example Agency");
      expect(latest.errors).toEqual([]);
    });

    it("list fetches a single page when page is set", async () => {
      let params: URLSearchParams | undefined;
      server.use(
        http.get("/common-grants/opportunities", ({ url }) => {
          params = new URL(url).searchParams;
          return HttpResponse.json({
            status: 200,
            message: "Success",
            items: [baseOpportunity],
            paginationInfo: { page: 2, pageSize: 10, totalItems: 11, totalPages: 2 },
          });
        })
      );

      const result = await v04Client().opportunities.list({ page: 2, pageSize: 10 });

      expect(params?.get("page")).toBe("2");
      expect(params?.get("pageSize")).toBe("10");
      expect(result.paginationInfo.page).toBe(2);
      expect("funders" in result.items[0]).toBe(false);
    });

    it("search rejects an invalid filter before sending a request", async () => {
      let requests = 0;
      server.use(
        http.post("/common-grants/opportunities/search", () => {
          requests++;
          return HttpResponse.json({});
        })
      );

      const search = v06Client().opportunities.search({
        filters: { status: { operator: "in", value: "open" } },
      });

      await expect(search).rejects.toBeInstanceOf(FilterError);
      expect(requests).toBe(0);
    });

    it("search fetches a single page when page is set", async () => {
      let body: unknown;
      server.use(
        http.post("/common-grants/opportunities/search", async ({ request }) => {
          body = await request.json();
          return HttpResponse.json({
            status: 200,
            message: "Success",
            items: [baseOpportunity],
            paginationInfo: { page: 2, pageSize: 10, totalItems: 11, totalPages: 2 },
            sortInfo: { sortBy: "lastModifiedAt", sortOrder: "desc" },
            filterInfo: { filters: {} },
          });
        })
      );

      const result = await v06Client().opportunities.search({ query: "x", page: 2, pageSize: 10 });

      expect(body).toEqual({ search: "x", pagination: { page: 2, pageSize: 10 } });
      expect(result.paginationInfo.page).toBe(2);
      expect(result.items[0].funders?.primary?.name).toBe("Example Agency");
    });
  });

  describe("forVersion", () => {
    it("reads two versions through one client", async () => {
      const sent: (string | null)[] = [];
      server.use(
        http.get(getUrl, ({ request }) => {
          sent.push(request.headers.get("CG-Version"));
          return HttpResponse.json(detailsEnvelope);
        })
      );

      const client = new VersionedClient({ baseUrl: BASE_URL });
      const latest = await client.opportunities.get(OPP_ID);
      const old = await client.forVersion("0.4").opportunities.get(OPP_ID);

      expect(sent).toEqual([null, "0.4.0"]);
      expect(latest.awards?.[0].title).toBe("Example Award");
      expect("awards" in old).toBe(false);
      expect("funders" in old).toBe(false);
      expect(client.protocolVersion).toBeNull();
    });

    it("keeps the config and auth of the original client", async () => {
      let headers: Headers | undefined;
      server.use(
        http.get(getUrl, ({ request }) => {
          headers = request.headers;
          return HttpResponse.json(detailsEnvelope);
        })
      );

      const client = new VersionedClient({ baseUrl: BASE_URL, auth: Auth.bearer("token-123") });
      await client.forVersion("0.5.0").opportunities.get(OPP_ID);

      expect(headers?.get("Authorization")).toBe("Bearer token-123");
      expect(headers?.get("CG-Version")).toBe("0.5.0");
    });

    it("throws for an unsupported version", () => {
      const client = new VersionedClient({ baseUrl: BASE_URL });

      expect(() => client.forVersion("0.3" as never)).toThrow(/0\.4\.0, 0\.5\.0, 0\.6\.0/);
    });
  });

  describe("types", () => {
    it("infers version-specific result types", () => {
      const v04 = new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.4.0" });
      const latest = new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.6.0" });
      const unpinned = new VersionedClient({ baseUrl: BASE_URL });

      expectTypeOf(v04.opportunities.get).returns.resolves.toEqualTypeOf<V04.OpportunityDetails>();
      expectTypeOf(
        latest.opportunities.get
      ).returns.resolves.toEqualTypeOf<V06.OpportunityDetails>();
      expectTypeOf(v04.opportunities.list)
        .returns.resolves.toHaveProperty("items")
        .items.toEqualTypeOf<V04.OpportunityBase>();

      expectTypeOf(v04.protocolVersion).toEqualTypeOf<"0.4.0">();
      expectTypeOf(latest.protocolVersion).toEqualTypeOf<"0.6.0">();
      expectTypeOf(
        latest.forVersion("0.4").opportunities.get
      ).returns.resolves.toEqualTypeOf<V04.OpportunityDetails>();

      expectTypeOf(unpinned).toEqualTypeOf<UnpinnedClient>();
      expectTypeOf(unpinned).toEqualTypeOf<VersionedClient>();
      expectTypeOf(unpinned.protocolVersion).toEqualTypeOf<null>();
      expectTypeOf(
        unpinned.opportunities.get
      ).returns.resolves.toEqualTypeOf<V06.OpportunityDetails>();
      expectTypeOf(
        unpinned.forVersion("0.4").opportunities.get
      ).returns.resolves.toEqualTypeOf<V04.OpportunityDetails>();

      // @ts-expect-error A pinned version type needs a matching protocolVersion
      void new VersionedClient<"0.4">({ baseUrl: BASE_URL });

      const config: VersionedClientConfig = { baseUrl: BASE_URL };
      expectTypeOf(new VersionedClient(config).protocolVersion).toEqualTypeOf<null>();
      expectTypeOf(
        new VersionedClient({ baseUrl: BASE_URL, protocolVersion: undefined }).protocolVersion
      ).toEqualTypeOf<null>();
      expectTypeOf(
        new VersionedClient({ baseUrl: BASE_URL, protocolVersion: null }).protocolVersion
      ).toEqualTypeOf<null>();
      expectTypeOf(
        new VersionedClient<null>({ baseUrl: BASE_URL })
      ).toEqualTypeOf<UnpinnedClient>();
    });

    it("types a version that may be missing as possibly unpinned", () => {
      const optional = {
        baseUrl: BASE_URL,
      } as { baseUrl: string; protocolVersion?: "0.6.0" };
      const maybe = new VersionedClient(optional);
      expectTypeOf(maybe.protocolVersion).toEqualTypeOf<"0.6.0" | null>();
      expectTypeOf(
        maybe.opportunities.get
      ).returns.resolves.toEqualTypeOf<V06.OpportunityDetails>();
      expect(maybe.protocolVersion).toBeNull();

      const pick = (pinned: boolean) =>
        new VersionedClient({ baseUrl: BASE_URL, protocolVersion: pinned ? "0.5.0" : undefined });
      expectTypeOf(pick).returns.toHaveProperty("protocolVersion").toEqualTypeOf<"0.5.0" | null>();
      expect([pick(true).protocolVersion, pick(false).protocolVersion]).toEqual(["0.5.0", null]);

      const orNull = (pinned: boolean) =>
        new VersionedClient({ baseUrl: BASE_URL, protocolVersion: pinned ? "0.5" : null });
      expectTypeOf(orNull)
        .returns.toHaveProperty("protocolVersion")
        .toEqualTypeOf<"0.5.0" | null>();

      const nullish = { baseUrl: BASE_URL } as { protocolVersion?: "0.5" | null };
      expectTypeOf(new VersionedClient(nullish).protocolVersion).toEqualTypeOf<"0.5.0" | null>();

      type AnyVersion = "0.4.0" | "0.5.0" | "0.6.0" | null;
      const input = undefined as ProtocolVersionInput | undefined;
      const fromInput = new VersionedClient({ baseUrl: BASE_URL, protocolVersion: input });
      expectTypeOf(fromInput.protocolVersion).toEqualTypeOf<AnyVersion>();
      const config = { baseUrl: BASE_URL } as VersionedClientConfig<ProtocolVersionInput>;
      expectTypeOf(new VersionedClient(config).protocolVersion).toEqualTypeOf<AnyVersion>();

      // @ts-expect-error The client may be unpinned
      const pinned: VersionedClient<"0.6.0"> = new VersionedClient(optional);
      // @ts-expect-error A pinned type argument needs a protocolVersion that is always set
      void new VersionedClient<"0.6.0">(optional);
      void pinned;
    });

    it("fits annotations that name the negotiated union", () => {
      const annotated: AnyVersionedClient | UnpinnedClient = new VersionedClient({
        baseUrl: BASE_URL,
      });
      const create = (): AnyVersionedClient | UnpinnedClient =>
        new VersionedClient({ baseUrl: BASE_URL });
      const pinned: AnyVersionedClient | UnpinnedClient = new VersionedClient({
        baseUrl: BASE_URL,
        protocolVersion: "0.5.0",
      });

      expect([annotated, create(), pinned].map(c => c.protocolVersion)).toEqual([
        null,
        null,
        "0.5.0",
      ]);

      // @ts-expect-error An unpinned client is not a pinned one
      const wrong: VersionedClient<"0.6.0"> = new VersionedClient({ baseUrl: BASE_URL });
      // @ts-expect-error An unpinned client is not one of the pinned ones
      const wrongUnion: AnyVersionedClient = new VersionedClient({ baseUrl: BASE_URL });
      void [wrong, wrongUnion];
    });

    it("rejects unknown options and versions", () => {
      // @ts-expect-error Unknown option
      void new VersionedClient({ baseUrl: BASE_URL, protocolVersions: "0.6.0" });
      // @ts-expect-error Unknown option
      void new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.6.0", version: "0.6.0" });
      // @ts-expect-error Unsupported version
      const create = () => new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.3.0" });
      expect(create).toThrow(/Unsupported/);
    });

    it("is a value and a type, including instanceof and subclassing", () => {
      class Unpinned extends VersionedClient {}
      class Pinned extends VersionedClient<"0.5.0"> {
        constructor() {
          super({ baseUrl: BASE_URL, protocolVersion: "0.5.0" });
        }
      }
      class Unsent extends VersionedClient<"0.5.0"> {
        constructor() {
          // @ts-expect-error A pinned base type needs a protocolVersion
          super({ baseUrl: BASE_URL });
        }
      }
      class Generic<V extends ProtocolVersionInput> extends VersionedClient<V> {
        constructor(version: V) {
          super({ baseUrl: BASE_URL, protocolVersion: version });
        }
      }

      expectTypeOf(new Unpinned({ baseUrl: BASE_URL }).protocolVersion).toEqualTypeOf<null>();
      expectTypeOf(new Pinned().protocolVersion).toEqualTypeOf<"0.5.0">();
      expectTypeOf(new Generic("0.4").protocolVersion).toEqualTypeOf<"0.4.0">();
      expect(new Pinned()).toBeInstanceOf(VersionedClient);
      expect(new Unsent().protocolVersion).toBeNull();
      expect(new Generic("0.4").protocolVersion).toBe("0.4.0");

      const value: unknown = new Pinned();
      if (!(value instanceof VersionedClient)) throw new Error("expected a VersionedClient");
      expectTypeOf(value.getVersions).toEqualTypeOf<UnpinnedClient["getVersions"]>();
    });
  });

  describe("base client errors", () => {
    it("rejects with VersionMismatchError when the server serves another minor", async () => {
      server.use(
        http.get(getUrl, () =>
          HttpResponse.json(detailsEnvelope, { headers: { "CG-Version-Served": "0.5.0" } })
        )
      );

      const client = new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.6.0" });

      await expect(client.opportunities.get(OPP_ID)).rejects.toThrow(VersionMismatchError);
    });

    it("rejects with VersionError on a 406 version error body", async () => {
      server.use(http.get(getUrl, () => HttpResponse.json(versionErrorBody, { status: 406 })));

      const client = new VersionedClient({ baseUrl: BASE_URL, protocolVersion: "0.6.0" });

      await expect(client.opportunities.get(OPP_ID)).rejects.toThrow(VersionError);
      await expect(client.opportunities.get(OPP_ID)).rejects.toThrow(VersionUnsupportedError);
    });
  });

  describe("version policy passthrough", () => {
    it("passes unconfirmedVersion to the base client and its views", async () => {
      // Answer without CG-Version-Served, like a server that predates negotiation
      server.use(
        http.get(getUrl, () => {
          const response = HttpResponse.json(detailsEnvelope);
          response.headers.set("CG-Version-Served", "");
          return response;
        })
      );

      const strict = new VersionedClient({ baseUrl: BASE_URL, unconfirmedVersion: "error" });
      const relaxed = new VersionedClient({
        baseUrl: BASE_URL,
        protocolVersion: "0.6.0",
        unconfirmedVersion: "allow",
      });

      await expect(strict.forVersion("0.5").opportunities.get(OPP_ID)).rejects.toThrow(
        UnconfirmedVersionError
      );
      await expect(relaxed.opportunities.get(OPP_ID)).resolves.toMatchObject({ id: OPP_ID });
    });

    it("passes onVersionLifecycle to the base client and its views", async () => {
      server.use(
        http.get(getUrl, () =>
          HttpResponse.json(detailsEnvelope, { headers: { Deprecation: "@1767225600" } })
        )
      );
      const events: string[] = [];
      const client = new VersionedClient({
        baseUrl: BASE_URL,
        protocolVersion: "0.6.0",
        onVersionLifecycle: e => events.push(e.requestedVersion ?? ""),
      });

      await client.opportunities.get(OPP_ID);
      await client.forVersion("0.4").opportunities.get(OPP_ID);

      expect(events).toEqual(["0.6.0", "0.4.0"]);
    });
  });

  describe("discovery and negotiate", () => {
    const discovery = (versions: string[]) =>
      http.get("/common-grants/versions", () =>
        HttpResponse.json({
          status: 200,
          message: "Success",
          data: { versions, defaultVersion: versions[versions.length - 1] },
        })
      );

    it("getVersions forwards to the base client without CG-Version", async () => {
      let received: string | null = "unset";
      server.use(
        http.get("/common-grants/versions", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({
            status: 200,
            message: "Success",
            data: { versions: ["0.5.0"], defaultVersion: "0.5.0" },
          });
        })
      );

      const result = await new VersionedClient({ baseUrl: BASE_URL }).getVersions();

      expect(result?.versions).toEqual(["0.5.0"]);
      expect(received).toBeNull();
    });

    it("getVersions returns null on 404", async () => {
      server.use(http.get("/common-grants/versions", () => HttpResponse.json({}, { status: 404 })));

      await expect(new VersionedClient({ baseUrl: BASE_URL }).getVersions()).resolves.toBeNull();
    });

    it("picks the newest version both sides support", async () => {
      server.use(discovery(["0.3.0", "0.4.0", "0.5.0"]));
      const client = new VersionedClient({ baseUrl: BASE_URL, auth: Auth.bearer("t") });

      const scoped = await client.negotiate();

      expect(scoped.protocolVersion).toBe("0.5.0");
      expect(client.protocolVersion).toBeNull();
    });

    it("checks only the top-level versions, not a route's operations entry", async () => {
      const searchUrl = "/common-grants/opportunities/search";
      const sent: (string | null)[] = [];
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json({
            status: 200,
            message: "Success",
            data: {
              versions: ["0.4.0", "0.6.0"],
              defaultVersion: "0.6.0",
              operations: {
                [`POST ${searchUrl}`]: { versions: ["0.4.0"], defaultVersion: "0.4.0" },
              },
            },
          })
        ),
        http.post(searchUrl, ({ request }) => {
          const version = request.headers.get("CG-Version");
          sent.push(version);
          if (version !== "0.4.0") {
            const detail = {
              ...versionErrorBody.errors[0],
              supported: ["0.4.0"],
              defaultVersion: "0.4.0",
            };
            return HttpResponse.json({ ...versionErrorBody, errors: [detail] }, { status: 406 });
          }
          return HttpResponse.json({
            status: 200,
            message: "Success",
            items: [baseOpportunity],
            paginationInfo: { page: 1, pageSize: 25, totalItems: 1, totalPages: 1 },
            filterInfo: { filters: {} },
          });
        })
      );

      const scoped = await new VersionedClient({ baseUrl: BASE_URL }).negotiate();
      expect(scoped.protocolVersion).toBe("0.6.0");

      const error = await scoped.opportunities.search().catch((e: unknown) => e);
      expect(error).toBeInstanceOf(VersionUnsupportedError);
      expect((error as VersionUnsupportedError).scope).toBe("operation");
      expect((error as VersionUnsupportedError).supported).toEqual(["0.4.0"]);

      const found = await scoped.forVersion("0.4.0").opportunities.search();
      expect(found.items).toHaveLength(1);
      expect(sent).toEqual(["0.6.0", "0.4.0"]);
    });

    it("throws ApiError without the body when discovery answers 200 with HTML", async () => {
      server.use(
        http.get(
          "/common-grants/versions",
          () => new Response("<html>Sign in</html>", { headers: { "Content-Type": "text/html" } })
        )
      );

      const error = await new VersionedClient({ baseUrl: BASE_URL }).negotiate().catch(e => e);

      expect(error).toBeInstanceOf(ApiError);
      expect(error.status).toBe(200);
      expect(error.error).toBeUndefined();
      expect(error.message).toContain("Content-Type: text/html");
      expect(error.message).not.toContain("Sign in");
    });

    it("matches on major and minor only", async () => {
      server.use(discovery(["0.4.2", "0.6.3", "9.0.0"]));

      const scoped = await new VersionedClient({ baseUrl: BASE_URL }).negotiate();

      expect(scoped.protocolVersion).toBe("0.6.0");
    });

    it("returns a client that sends the negotiated version and keeps auth", async () => {
      let headers: Headers | undefined;
      server.use(
        discovery(["0.4.0"]),
        http.get(getUrl, ({ request }) => {
          headers = request.headers;
          return HttpResponse.json(detailsEnvelope);
        })
      );
      const client = new VersionedClient({ baseUrl: BASE_URL, auth: Auth.bearer("token-9") });

      const scoped = await client.negotiate();
      await scoped.opportunities.get(OPP_ID);

      expect(headers?.get("CG-Version")).toBe("0.4.0");
      expect(headers?.get("Authorization")).toBe("Bearer token-9");
    });

    it("throws other discovery failures as ApiError", async () => {
      server.use(http.get("/common-grants/versions", () => HttpResponse.json({}, { status: 500 })));

      const error = await new VersionedClient({ baseUrl: BASE_URL }).negotiate().catch(e => e);

      expect(error).toBeInstanceOf(ApiError);
      expect(error.status).toBe(500);
    });

    it("throws when no version overlaps", async () => {
      server.use(discovery(["0.2.0", "1.0.0"]));

      const error = await new VersionedClient({ baseUrl: BASE_URL }).negotiate().catch(e => e);

      expect(error).toBeInstanceOf(VersionNegotiationError);
      expect(error).toBeInstanceOf(RootVersionNegotiationError);
      expect("reason" in error).toBe(false);
      expect(error.serverVersions).toEqual(["0.2.0", "1.0.0"]);
      expect(error.supportedVersions).toEqual(SUPPORTED_VERSIONS);
      expect(error.message).toContain("the API lists 0.2.0, 1.0.0");
    });

    it("narrows the negotiated client on protocolVersion", async () => {
      server.use(
        discovery(["0.5.0"]),
        http.get(getUrl, () => HttpResponse.json(detailsEnvelope))
      );

      const scoped: AnyVersionedClient | UnpinnedClient = await new VersionedClient({
        baseUrl: BASE_URL,
      }).negotiate();

      if (scoped.protocolVersion === "0.5.0") {
        const opp = await scoped.opportunities.get(OPP_ID);
        expectTypeOf(opp).toEqualTypeOf<V05.OpportunityDetails>();
      } else if (scoped.protocolVersion === null) {
        expectTypeOf(scoped).toEqualTypeOf<UnpinnedClient>();
        throw new Error("expected 0.5.0");
      } else {
        throw new Error("expected 0.5.0");
      }
    });
  });

  // Unpinned from the constructor and from negotiate() alike
  describe("unpinned", () => {
    // A distinct base URL per test keeps the process-wide warning dedupe apart
    let n = 0;
    const freshUrl = () => `https://unpinned-${++n}.example.org`;
    const listUrl = "/common-grants/opportunities";
    const page = (number: number, totalPages: number) => ({
      status: 200,
      message: "Success",
      items: [baseOpportunity],
      paginationInfo: { page: number, pageSize: 1, totalItems: totalPages, totalPages },
      filterInfo: { filters: {} },
    });

    /** Answers discovery with 404 and opportunity routes with `served`; returns the requests. */
    const legacyServer = (served?: string) => {
      const requests: Request[] = [];
      const init = served === undefined ? {} : { headers: { "CG-Version-Served": served } };
      const record =
        (body: (url: URL) => unknown) =>
        ({ request, url }: { request: Request; url: string }) => {
          requests.push(request);
          return HttpResponse.json(body(new URL(url)), init);
        };
      server.use(
        http.get("/common-grants/versions", ({ request }) => {
          requests.push(request);
          return HttpResponse.json({}, { status: 404 });
        }),
        http.get(
          getUrl,
          record(() => detailsEnvelope)
        ),
        http.get(
          listUrl,
          record(url => page(Number(url.searchParams.get("page")), 2))
        ),
        http.post(
          `${listUrl}/search`,
          record(() => page(1, 1))
        )
      );
      return requests;
    };

    const unpinned = async (config: VersionedClientConfig<"0.4.0" | "0.6.0"> = {}) => {
      const parent = new VersionedClient({
        baseUrl: freshUrl(),
        protocolVersion: "0.4.0",
        ...config,
      } as VersionedClientConfig<"0.4.0"> & { protocolVersion: "0.4.0" });
      const view = await parent.negotiate();
      if (view.protocolVersion !== null) throw new Error("expected an unpinned view");
      return { parent, view };
    };

    afterEach(() => {
      vi.restoreAllMocks();
      vi.unstubAllEnvs();
    });

    it.each([undefined, "0.5.0", "not-a-version"])(
      "is the default without protocolVersion when CG_API_VERSION is %s",
      async env => {
        if (env !== undefined) vi.stubEnv("CG_API_VERSION", env);
        const requests = legacyServer();
        const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

        // "error" would throw UnconfirmedVersionError if it applied while unpinned
        const client = new VersionedClient({ baseUrl: freshUrl(), unconfirmedVersion: "error" });
        const opp = await client.opportunities.get(OPP_ID);

        expect(client.protocolVersion).toBeNull();
        expect(opp.awards).toHaveLength(1);
        expect(requests[0].headers.has("CG-Version")).toBe(false);
        expect(warn).not.toHaveBeenCalled();
      }
    );

    it("warns once by default when the served version isn't the latest", async () => {
      legacyServer("0.5.0");
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      const client = new VersionedClient({ baseUrl: freshUrl() });

      await client.opportunities.get(OPP_ID);
      await client.opportunities.get(OPP_ID);

      expect(warn).toHaveBeenCalledTimes(1);
      expect(warn.mock.calls[0][0]).toContain("0.5.0");
    });

    it("forVersion on an unpinned client pins without the unpinned warning", async () => {
      const requests = legacyServer("0.4.0");
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

      const pinned = new VersionedClient({ baseUrl: freshUrl() }).forVersion("0.4");
      await pinned.opportunities.get(OPP_ID);

      expect(requests[0].headers.get("CG-Version")).toBe("0.4.0");
      expect(warn).not.toHaveBeenCalled();
    });

    it.each([undefined, "0.5.0", "not-a-version"])(
      "sends no CG-Version and parses with the latest schemas when CG_API_VERSION is %s",
      async env => {
        if (env !== undefined) vi.stubEnv("CG_API_VERSION", env);
        const requests = legacyServer();

        const { parent, view } = await unpinned();
        const opp = await view.opportunities.get(OPP_ID);
        const list = await view.opportunities.list({ pageSize: 1 });
        const found = await view.opportunities.search({ query: "x" });
        await view.getVersions();

        expect(requests).toHaveLength(6);
        expect(requests.every(request => !request.headers.has("CG-Version"))).toBe(true);
        expect(opp.awards).toHaveLength(1);
        expect(list.items).toHaveLength(2);
        expect(list.items[0].funders?.primary?.name).toBe("Example Agency");
        expect(found.items[0].funders?.primary?.name).toBe("Example Agency");

        // The parent is still pinned
        await parent.opportunities.get(OPP_ID);
        expect(parent.protocolVersion).toBe("0.4.0");
        expect(requests.at(-1)?.headers.get("CG-Version")).toBe("0.4.0");
      }
    );

    it("keeps the config and auth of the original client", async () => {
      const requests = legacyServer();
      const { view } = await unpinned({ auth: Auth.bearer("token-7"), maxItems: 1, pageSize: 1 });

      const list = await view.opportunities.list();

      expect(list.items).toHaveLength(1);
      expect(requests.at(-1)?.headers.get("Authorization")).toBe("Bearer token-7");
      expect(new URL(requests.at(-1)!.url).searchParams.get("pageSize")).toBe("1");
    });

    it("forVersion, getVersions, and negotiate work on the view", async () => {
      const requests = legacyServer("0.5.0");
      const { view } = await unpinned();
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

      expect(await view.getVersions()).toBeNull();
      expect((await view.negotiate()).protocolVersion).toBeNull();

      const pinned = view.forVersion("0.5");
      expect(pinned).toBeInstanceOf(VersionedClient);
      expect(pinned.protocolVersion).toBe("0.5.0");
      await pinned.opportunities.get(OPP_ID);
      expect(requests.at(-1)?.headers.get("CG-Version")).toBe("0.5.0");
      expect(warn).not.toHaveBeenCalled();
      await expect(view.forVersion("0.6").opportunities.get(OPP_ID)).rejects.toThrow(
        VersionMismatchError
      );
    });

    it.each(["error", "warn", "allow", undefined] as const)(
      "reads a response without CG-Version-Served silently when unconfirmedVersion is %s",
      async unconfirmedVersion => {
        legacyServer();
        const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
        const { view } = await unpinned({ unconfirmedVersion });

        await expect(view.opportunities.get(OPP_ID)).resolves.toMatchObject({ id: OPP_ID });

        expect(warn).not.toHaveBeenCalled();
      }
    );

    it("warns once per base URL and served version when it differs from the latest", async () => {
      legacyServer("0.5.0");
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      const { view } = await unpinned();

      const opp = await view.opportunities.get(OPP_ID);
      await view.opportunities.list({ pageSize: 1 });

      expect(opp.id).toBe(OPP_ID);
      expect(warn).toHaveBeenCalledTimes(1);
      expect(warn.mock.calls[0][0]).toContain("0.5.0");
      expect(warn.mock.calls[0][0]).toContain("0.6.0");

      legacyServer("0.4.0");
      await view.opportunities.get(OPP_ID);
      expect(warn).toHaveBeenCalledTimes(2);

      const { view: elsewhere } = await unpinned();
      await elsewhere.opportunities.get(OPP_ID);
      expect(warn).toHaveBeenCalledTimes(3);
    });

    it.each(["0.6.0", "0.6.3", "0.6", "0.6.0, 0.5.0", `0.5.${"1".repeat(29)}`])(
      "does not warn when CG-Version-Served is %s",
      async served => {
        legacyServer(served);
        const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
        const { view } = await unpinned();

        await expect(view.opportunities.get(OPP_ID)).resolves.toMatchObject({ id: OPP_ID });

        expect(warn).not.toHaveBeenCalled();
      }
    );

    it("omits base URL userinfo from the warning and its dedupe key", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      const fetch = vi
        .spyOn(globalThis, "fetch")
        .mockImplementation(async () =>
          HttpResponse.json(detailsEnvelope, { headers: { "CG-Version-Served": "0.5.0" } })
        );
      const host = freshUrl().replace("https://", "");

      for (const user of ["one:secret", "two:secret"]) {
        const baseUrl = `https://${user}@${host}`;
        await new VersionedClient({ baseUrl }).opportunities.get(OPP_ID);
        expect(fetch).toHaveBeenLastCalledWith(`${baseUrl}${getUrl}`, expect.anything());
      }

      expect(warn).toHaveBeenCalledTimes(1);
      expect(warn.mock.calls[0][0]).toContain(` https://${host} served`);
      expect(warn.mock.calls[0][0]).not.toContain("secret");
    });

    it("does not warn on an error response", async () => {
      legacyServer();
      server.use(
        http.get(getUrl, () =>
          HttpResponse.json({}, { status: 404, headers: { "CG-Version-Served": "0.5.0" } })
        )
      );
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      const { view } = await unpinned();

      const error = await view.opportunities.get(OPP_ID).catch(e => e);

      expect(error).toBeInstanceOf(ApiError);
      expect(error.status).toBe(404);
      expect(warn).not.toHaveBeenCalled();
    });

    it("leaves the stable Client without a version silent", async () => {
      legacyServer("0.5.0");
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

      await new Client({ baseUrl: freshUrl() }).opportunities.list({ page: 1 });

      expect(warn).not.toHaveBeenCalled();
    });

    it("narrows on protocolVersion === null to the latest types", async () => {
      legacyServer();
      const scoped = await new VersionedClient({ baseUrl: freshUrl() }).negotiate();

      expectTypeOf(scoped).toEqualTypeOf<AnyVersionedClient | UnpinnedClient>();
      if (scoped.protocolVersion !== null) throw new Error("expected an unpinned view");
      expectTypeOf(scoped).toEqualTypeOf<UnpinnedClient>();
      const opp = await scoped.opportunities.get(OPP_ID);
      expectTypeOf(opp).toEqualTypeOf<V06.OpportunityDetails>();
      expectTypeOf(
        scoped.forVersion("0.4").opportunities.get
      ).returns.resolves.toEqualTypeOf<V04.OpportunityDetails>();
      expect(opp.id).toBe(OPP_ID);
    });
  });
});
