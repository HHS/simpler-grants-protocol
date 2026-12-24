/**
 * Tests for `ApiError`: every non-2xx response from the client surfaces as a
 * typed error carrying the status, headers, and parsed `ErrorSchema` body, and
 * so does a 2xx response whose body isn't JSON.
 */

import { describe, it, expect, beforeAll, afterAll, afterEach } from "vitest";
import { http, HttpResponse, setupServer } from "../utils/mock-fetch.js";
import { ApiError, Client, VersionError } from "../../src/client/index.js";
import { VersionedClient } from "../../src/experimental/client/index.js";

const BASE_URL = "https://api.example.org";
const OPP_ID = "ac201443-5480-4e36-9799-a39765225153";
const server = setupServer();

const notFound = { status: 404, message: "Opportunity not found", errors: [] };
const serverError = { status: 500, message: "Internal error", errors: [{ trace: "abc" }] };
const proxyPage = "<html><body><h1>502 Bad Gateway</h1></body></html>";

async function rejection(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => {
      throw new Error("expected a rejection");
    },
    (e: unknown) => e
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
}

describe("ApiError", () => {
  beforeAll(() => server.listen());
  afterEach(() => server.resetHandlers());
  afterAll(() => server.close());

  const client = () => new Client({ baseUrl: BASE_URL });

  it("carries status, headers, and the parsed body on a 404", async () => {
    server.use(
      http.get(`/common-grants/opportunities/${OPP_ID}`, () =>
        HttpResponse.json(notFound, { status: 404, headers: { "X-Request-Id": "req-1" } })
      )
    );

    const error = await rejection(client().opportunities.get(OPP_ID));

    expect(error).toBeInstanceOf(Error);
    expect(error).not.toBeInstanceOf(VersionError);
    expect(error.name).toBe("ApiError");
    expect(error.status).toBe(404);
    expect(error.headers.get("X-Request-Id")).toBe("req-1");
    expect(error.error).toEqual(notFound);
    expect(error.message).toBe(`Failed to get opportunity ${OPP_ID}: 404 Opportunity not found`);
  });

  it("carries the parsed body on a 500", async () => {
    server.use(
      http.get("/common-grants/opportunities", () =>
        HttpResponse.json(serverError, { status: 500 })
      )
    );

    const error = await rejection(client().opportunities.list({ page: 1 }));

    expect(error.status).toBe(500);
    expect(error.error?.message).toBe("Internal error");
    expect(error.error?.errors).toEqual([{ trace: "abc" }]);
  });

  it("uses the HTTP status over a stale status in the body", async () => {
    server.use(
      http.get(`/common-grants/opportunities/${OPP_ID}`, () =>
        HttpResponse.json({ status: 200, message: "boom", errors: [] }, { status: 500 })
      )
    );

    const error = await rejection(client().opportunities.get(OPP_ID));

    expect(error.status).toBe(500);
    expect(error.error?.status).toBe(500);
  });

  it("parses a body with no status, using the HTTP status", async () => {
    server.use(
      http.get(`/common-grants/opportunities/${OPP_ID}`, () =>
        HttpResponse.json({ message: "boom", errors: [] }, { status: 500 })
      )
    );

    const error = await rejection(client().opportunities.get(OPP_ID));

    expect(error.error).toEqual({ status: 500, message: "boom", errors: [] });
    expect(error.message).toBe(`Failed to get opportunity ${OPP_ID}: 500 boom`);
  });

  it("falls back to the raw text on a non-JSON body", async () => {
    server.use(
      http.post("/common-grants/opportunities/search", () =>
        HttpResponse.text(proxyPage, { status: 502 })
      )
    );

    const error = await rejection(client().opportunities.search({ page: 1 }));

    expect(error.status).toBe(502);
    expect(error.error).toBeUndefined();
    expect(error.message).toContain("Failed to search opportunities: 502");
    expect(error.message).toContain("502 Bad Gateway");
  });

  it("falls back to the status text on an empty body", async () => {
    server.use(
      http.get(
        `/common-grants/opportunities/${OPP_ID}`,
        () => new Response(null, { status: 503, statusText: "Service Unavailable" })
      )
    );

    const error = await rejection(client().opportunities.get(OPP_ID));

    expect(error.error).toBeUndefined();
    expect(error.message).toBe(`Failed to get opportunity ${OPP_ID}: 503 Service Unavailable`);
  });

  it("leaves error undefined when JSON doesn't match ErrorSchema", async () => {
    server.use(
      http.get(`/common-grants/opportunities/${OPP_ID}`, () =>
        HttpResponse.json({ detail: "nope" }, { status: 400 })
      )
    );

    const error = await rejection(client().opportunities.get(OPP_ID));

    expect(error.status).toBe(400);
    expect(error.error).toBeUndefined();
    expect(error.message).toContain('{"detail":"nope"}');
  });

  it("truncates a long non-JSON body in the message", async () => {
    server.use(
      http.get(`/common-grants/opportunities/${OPP_ID}`, () =>
        HttpResponse.text("x".repeat(5000), { status: 500 })
      )
    );

    const error = await rejection(client().opportunities.get(OPP_ID));

    expect(error.message.length).toBeLessThan(1100);
    expect(error.message.endsWith("...")).toBe(true);
  });

  it("is thrown by fetchMany on a failed page", async () => {
    server.use(
      http.get("/common-grants/opportunities", () => HttpResponse.json(notFound, { status: 404 }))
    );

    const error = await rejection(client().opportunities.list());

    expect(error.status).toBe(404);
    expect(error.message).toContain("Failed to fetch /common-grants/opportunities: 404");
  });

  it("is thrown by getVersions on a non-404 failure", async () => {
    server.use(
      http.get("/common-grants/versions", () => HttpResponse.json(serverError, { status: 500 }))
    );

    const error = await rejection(client().getVersions());

    expect(error.status).toBe(500);
    expect(error.error?.message).toBe("Internal error");
  });

  it("is thrown by awards get, list, and search", async () => {
    server.use(
      http.get(`/common-grants/awards/${OPP_ID}`, () =>
        HttpResponse.json(notFound, { status: 404 })
      ),
      http.get("/common-grants/awards", () => HttpResponse.json(serverError, { status: 500 })),
      http.post("/common-grants/awards/search", () => HttpResponse.text(proxyPage, { status: 502 }))
    );

    expect((await rejection(client().awards.get(OPP_ID))).status).toBe(404);
    expect((await rejection(client().awards.list({ page: 1 }))).status).toBe(500);
    expect((await rejection(client().awards.search({ page: 1 }))).status).toBe(502);
  });

  describe("on a 2xx response that isn't JSON", () => {
    const signInPage = "<html><body>Sign in as applicant@example.org</body></html>";
    const html = () =>
      new Response(signInPage, {
        headers: { "Content-Type": "text/html", "X-Request-Id": "req-2" },
      });

    const expectNotJson = (error: ApiError) => {
      expect(error.status).toBe(200);
      expect(error.error).toBeUndefined();
      expect(error.headers.get("X-Request-Id")).toBe("req-2");
      expect(error.message).toContain("HTTP 200, Content-Type: text/html");
      expect(error.message).not.toContain("Sign in");
      expect(error.message).not.toContain("<html>");
    };

    it("is thrown by getVersions", async () => {
      server.use(http.get("/common-grants/versions", html));

      expectNotJson(await rejection(client().getVersions()));
    });

    it("is thrown by every opportunity and award read", async () => {
      server.use(
        http.get(`/common-grants/opportunities/${OPP_ID}`, html),
        http.get("/common-grants/opportunities", html),
        http.post("/common-grants/opportunities/search", html),
        http.get(`/common-grants/awards/${OPP_ID}`, html),
        http.get("/common-grants/awards", html),
        http.post("/common-grants/awards/search", html)
      );
      const versioned = new VersionedClient({ baseUrl: BASE_URL });

      for (const { opportunities } of [client(), versioned]) {
        expectNotJson(await rejection(opportunities.get(OPP_ID)));
        expectNotJson(await rejection(opportunities.list()));
        expectNotJson(await rejection(opportunities.list({ page: 1 })));
        expectNotJson(await rejection(opportunities.search({ page: 1 })));
      }
      const { awards } = client();
      expectNotJson(await rejection(awards.get(OPP_ID)));
      expectNotJson(await rejection(awards.list({ page: 1 })));
      expectNotJson(await rejection(awards.search({ page: 1 })));
    });

    it.each(["", " \n "])("says the body is empty for %j", async body => {
      server.use(http.get("/common-grants/versions", () => new Response(body, { status: 200 })));

      const error = await rejection(client().getVersions());

      expect(error.status).toBe(200);
      expect(error.error).toBeUndefined();
      expect(error.message).toMatch(/^Failed to get versions: expected JSON response \(HTTP 200/);
      expect(error.message).toMatch(/\), got empty body$/);
    });

    it("is thrown for JSON with invalid UTF-8", async () => {
      // {"n":"x\xff"}
      const body = new Uint8Array([0x7b, 0x22, 0x6e, 0x22, 0x3a, 0x22, 0x78, 0xff, 0x22, 0x7d]);
      const headers = { "Content-Type": "application/json" };
      server.use(http.get("/common-grants/versions", () => new Response(body, { headers })));

      const error = await rejection(client().getVersions());

      expect(error.status).toBe(200);
      expect(error.error).toBeUndefined();
      // The exact message, so no body text and no "got empty body"
      expect(error.message).toBe(
        "Failed to get versions: expected JSON response (HTTP 200, Content-Type: application/json)"
      );
    });

    it("leaves a failed body read as is", async () => {
      const body = new ReadableStream({
        start: controller => controller.error(new Error("connection reset")),
      });
      server.use(http.get("/common-grants/versions", () => new Response(body)));

      await expect(client().getVersions()).rejects.toThrow("connection reset");
    });
  });

  it("is thrown by the experimental VersionedClient", async () => {
    server.use(
      http.get(`/common-grants/opportunities/${OPP_ID}`, () =>
        HttpResponse.json(notFound, { status: 404 })
      ),
      http.get("/common-grants/opportunities", () =>
        HttpResponse.json(serverError, { status: 500 })
      ),
      http.post("/common-grants/opportunities/search", () =>
        HttpResponse.text(proxyPage, { status: 502 })
      )
    );
    const versioned = new VersionedClient({ baseUrl: BASE_URL });

    expect((await rejection(versioned.opportunities.get(OPP_ID))).status).toBe(404);
    expect((await rejection(versioned.opportunities.list({ page: 1 }))).status).toBe(500);
    expect((await rejection(versioned.opportunities.search({ page: 1 }))).status).toBe(502);
  });
});
