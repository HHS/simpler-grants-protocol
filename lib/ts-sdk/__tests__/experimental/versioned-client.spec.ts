/**
 * Tests for the experimental `VersionedClient`, which pins a protocol version
 * and parses opportunity responses with that version's schemas.
 */

import { describe, it, expect, expectTypeOf, beforeAll, afterAll, afterEach } from "vitest";
import {
  http,
  HttpResponse,
  setupConfirmingServer,
  createPaginatedHandler,
} from "../utils/mock-fetch.js";
import {
  Auth,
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
    it("defaults to the latest version and sends it as CG-Version", async () => {
      let received: string | null = null;
      server.use(
        http.get(getUrl, ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json(detailsEnvelope);
        })
      );

      const client = new VersionedClient({ baseUrl: BASE_URL });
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

      expect(sent).toEqual(["0.6.0", "0.4.0"]);
      expect(latest.awards?.[0].title).toBe("Example Award");
      expect("awards" in old).toBe(false);
      expect("funders" in old).toBe(false);
      expect(client.protocolVersion).toBe("0.6.0");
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
      const latest = new VersionedClient({ baseUrl: BASE_URL });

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

      // @ts-expect-error A non-default version type needs a matching protocolVersion
      void new VersionedClient<"0.4">({ baseUrl: BASE_URL });

      const config: VersionedClientConfig = { baseUrl: BASE_URL };
      expectTypeOf(new VersionedClient(config).protocolVersion).toEqualTypeOf<"0.6.0">();
      expectTypeOf(
        new VersionedClient({ baseUrl: BASE_URL, protocolVersion: undefined }).protocolVersion
      ).toEqualTypeOf<"0.6.0">();
    });
  });

  describe("base client errors", () => {
    it("rejects with VersionMismatchError when the server serves another minor", async () => {
      server.use(
        http.get(getUrl, () =>
          HttpResponse.json(detailsEnvelope, { headers: { "CG-Version-Served": "0.5.0" } })
        )
      );

      const client = new VersionedClient({ baseUrl: BASE_URL });

      await expect(client.opportunities.get(OPP_ID)).rejects.toThrow(VersionMismatchError);
    });

    it("rejects with VersionError on a 406 version error body", async () => {
      server.use(http.get(getUrl, () => HttpResponse.json(versionErrorBody, { status: 406 })));

      const client = new VersionedClient({ baseUrl: BASE_URL });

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
      const relaxed = new VersionedClient({ baseUrl: BASE_URL, unconfirmedVersion: "allow" });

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
      expect(client.protocolVersion).toBe("0.6.0");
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

    it("throws discovery_not_found on 404", async () => {
      server.use(http.get("/common-grants/versions", () => HttpResponse.json({}, { status: 404 })));

      const error = await new VersionedClient({ baseUrl: BASE_URL }).negotiate().catch(e => e);

      expect(error).toBeInstanceOf(VersionNegotiationError);
      expect(error).toBeInstanceOf(RootVersionNegotiationError);
      expect(error.reason).toBe("discovery_not_found");
      expect(error.serverVersions).toEqual([]);
      expect(error.supportedVersions).toEqual(SUPPORTED_VERSIONS);
      expect(error.message).toContain("forVersion");
    });

    it("throws no_supported_version when nothing overlaps", async () => {
      server.use(discovery(["0.2.0", "1.0.0"]));

      const error = await new VersionedClient({ baseUrl: BASE_URL }).negotiate().catch(e => e);

      expect(error).toBeInstanceOf(VersionNegotiationError);
      expect(error.reason).toBe("no_supported_version");
      expect(error.serverVersions).toEqual(["0.2.0", "1.0.0"]);
      expect(error.supportedVersions).toEqual(SUPPORTED_VERSIONS);
      expect(error.message).toContain("0.2.0, 1.0.0");
    });

    it("narrows the negotiated client on protocolVersion", async () => {
      server.use(
        discovery(["0.5.0"]),
        http.get(getUrl, () => HttpResponse.json(detailsEnvelope))
      );

      const scoped: AnyVersionedClient = await new VersionedClient({
        baseUrl: BASE_URL,
      }).negotiate();

      if (scoped.protocolVersion === "0.5.0") {
        const opp = await scoped.opportunities.get(OPP_ID);
        expectTypeOf(opp).toEqualTypeOf<V05.OpportunityDetails>();
      } else {
        throw new Error("expected 0.5.0");
      }
    });
  });
});
