import { describe, it, expect, beforeAll, afterAll, afterEach } from "vitest";
import { ZodError } from "zod";
import { http, HttpResponse, setupServer } from "../utils/mock-fetch.js";
import {
  ApiError,
  Client,
  VersionConflictError,
  VersionError,
  VersionMalformedError,
  VersionMismatchError,
  VersionRetiredError,
  VersionUnsupportedError,
} from "../../src/client/index.js";

// =============================================================================
// Mock server and constants
// =============================================================================

const BASE_URL = "https://api.example.org";
const server = setupServer();

describe("Client version negotiation", () => {
  beforeAll(() => server.listen());
  afterEach(() => server.resetHandlers());
  afterAll(() => server.close());

  describe("CG-Version request header", () => {
    it("sends CG-Version on protocol routes when version is set", async () => {
      let received: string | null = null;
      server.use(
        http.get("/common-grants/opportunities", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.get("/common-grants/opportunities");

      expect(received).toBe("0.6.0");
    });

    it("sends CG-Version on POST protocol routes when version is set", async () => {
      let received: string | null = null;
      server.use(
        http.post("/common-grants/opportunities/search", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.post("/common-grants/opportunities/search", {});

      expect(received).toBe("0.6.0");
    });

    it("omits CG-Version when version is unset", async () => {
      let received: string | null = "unset";
      server.use(
        http.get("/common-grants/opportunities", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL });
      await client.get("/common-grants/opportunities");

      expect(received).toBeNull();
    });

    it("omits CG-Version on the discovery route", async () => {
      let received: string | null = "unset";
      server.use(
        http.get("/common-grants/versions", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.get("/common-grants/versions");

      expect(received).toBeNull();
    });

    it("omits CG-Version on routes outside /common-grants/", async () => {
      let received: string | null = "unset";
      server.use(
        http.get("/custom/thing", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.get("/custom/thing");

      expect(received).toBeNull();
    });

    it("lets a caller-supplied CG-Version win", async () => {
      let received: string | null = null;
      server.use(
        http.get("/common-grants/opportunities", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.fetch("/common-grants/opportunities", {
        headers: { "CG-Version": "0.5.0" },
      });

      expect(received).toBe("0.5.0");
    });

    it("lets a caller-supplied CG-Version win regardless of header case", async () => {
      let received: string | null = null;
      server.use(
        http.get("/common-grants/opportunities", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.fetch("/common-grants/opportunities", {
        headers: new Headers({ "cg-version": "0.5.0" }),
      });

      expect(received).toBe("0.5.0");
    });

    it("sends CG-Version when the path has no leading slash", async () => {
      let received: string | null = null;
      server.use(
        http.get("/common-grants/opportunities", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({});
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.get("common-grants/opportunities");

      expect(received).toBe("0.6.0");
    });

    it("sends CG-Version on calls made through a resource", async () => {
      let received: string | null = null;
      server.use(
        http.get("/common-grants/opportunities", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json({
            status: 200,
            message: "Success",
            items: [],
            paginationInfo: { page: 1, pageSize: 10, totalItems: 0, totalPages: 0 },
          });
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.opportunities.list({ page: 1 });

      expect(received).toBe("0.6.0");
    });
  });

  describe("CG-Version-Served check", () => {
    const servedHeaders = (served: string) => ({ headers: { "CG-Version-Served": served } });

    it("rejects with VersionMismatchError naming both versions on a minor mismatch", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, servedHeaders("0.5.0"))
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const error = await client.get("/common-grants/opportunities").catch(e => e);

      expect(error).toBeInstanceOf(VersionMismatchError);
      expect(error.requested).toBe("0.6.0");
      expect(error.served).toBe("0.5.0");
      expect(error.message).toContain("0.6.0");
      expect(error.message).toContain("0.5.0");
    });

    it("rejects when the major version differs", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, servedHeaders("1.6.0"))
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(
        VersionMismatchError
      );
    });

    it("resolves when only the patch version differs", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, servedHeaders("0.6.3"))
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
    });

    it("resolves when the response has no CG-Version-Served header", async () => {
      server.use(http.get("/common-grants/opportunities", () => HttpResponse.json({})));

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
    });

    it("resolves when no version is configured", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, servedHeaders("0.5.0"))
        )
      );

      const client = new Client({ baseUrl: BASE_URL });
      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
    });

    it("checks against a caller-supplied CG-Version, not the configured one", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, servedHeaders("0.5.0"))
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const response = await client.fetch("/common-grants/opportunities", {
        headers: { "CG-Version": "0.5.0" },
      });

      expect(response.status).toBe(200);
    });

    it("skips the check on routes where no CG-Version was sent", async () => {
      server.use(http.get("/custom/thing", () => HttpResponse.json({}, servedHeaders("0.5.0"))));

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const response = await client.get("/custom/thing");

      expect(response.status).toBe(200);
    });

    it("rejects on a non-2xx response that carries the header", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { status: 404, headers: { "CG-Version-Served": "0.5.0" } })
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(
        VersionMismatchError
      );
    });

    it("rejects through a resource call", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            {
              status: 200,
              message: "Success",
              items: [],
              paginationInfo: { page: 1, pageSize: 10, totalItems: 0, totalPages: 0 },
            },
            servedHeaders("0.5.0")
          )
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const error = await client.opportunities.list({ page: 1 }).catch(e => e);

      expect(error).toBeInstanceOf(VersionMismatchError);
    });

    it("reads the header case-insensitively", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { "cg-version-served": "0.5.0" } })
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(
        VersionMismatchError
      );
    });
  });

  describe("version errors", () => {
    const envelope = (status: number, error: Record<string, unknown>) => ({
      status,
      message: "Version error",
      errors: [
        {
          field: "CG-Version",
          message: "Version 0.4.0 is not supported",
          supported: ["0.5.0", "0.6.0"],
          defaultVersion: "0.6.0",
          discovery: "https://api.example.org/common-grants/versions",
          ...error,
        },
      ],
    });

    const cases = [
      {
        code: "version.malformed",
        status: 400,
        extra: { requested: "0.4.0" },
        type: VersionMalformedError,
        name: "VersionMalformedError",
      },
      {
        code: "version.conflict",
        status: 400,
        extra: {} as Record<string, string>,
        type: VersionConflictError,
        name: "VersionConflictError",
      },
      {
        code: "version.unsupported",
        status: 406,
        extra: { requested: "0.4.0", scope: "operation" },
        type: VersionUnsupportedError,
        name: "VersionUnsupportedError",
      },
      {
        code: "version.retired",
        status: 406,
        extra: { requested: "0.4.0", scope: "operation", sunset: "2026-06-30T00:00:00Z" },
        type: VersionRetiredError,
        name: "VersionRetiredError",
      },
    ];

    it.each(cases)(
      "rejects with $name for $code, carrying status, headers, and body",
      async ({ code, status, extra, type, name }) => {
        const body = envelope(status, { code, ...extra });
        server.use(
          http.get("/common-grants/opportunities", () =>
            HttpResponse.json(body, { status, headers: { "X-Request-Id": "req-9" } })
          )
        );

        const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
        const error = await client.get("/common-grants/opportunities").catch(e => e);

        expect(error).toBeInstanceOf(type);
        expect(error).toBeInstanceOf(VersionError);
        expect(error).toBeInstanceOf(ApiError);
        expect(error).toBeInstanceOf(Error);
        expect(error.name).toBe(name);
        expect(error.code).toBe(code);
        expect(error.status).toBe(status);
        expect(error.headers.get("X-Request-Id")).toBe("req-9");
        expect(error.error).toEqual(body);
        expect(error.detail).toEqual(body.errors[0]);
        expect(error.supported).toEqual(["0.5.0", "0.6.0"]);
        expect(error.defaultVersion).toBe("0.6.0");
        expect(error.discovery).toBe("https://api.example.org/common-grants/versions");
        expect(error.message).toContain("Version 0.4.0 is not supported");
        expect(error.requested).toBe(extra.requested);
        expect(error.scope).toBe(extra.scope);
        expect(error.sunset).toBe(extra.sunset);
      }
    );

    it("makes VersionRetiredError a VersionUnsupportedError", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            envelope(406, {
              code: "version.retired",
              requested: "0.4.0",
              scope: "deployment",
              sunset: "2026-06-30T00:00:00Z",
            }),
            { status: 406 }
          )
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
      const error = await client.get("/common-grants/opportunities").catch(e => e);

      expect(error).toBeInstanceOf(VersionUnsupportedError);
      expect(error.scope).toBe("deployment");
      expect(error.sunset).toBe("2026-06-30T00:00:00Z");
    });

    it("leaves conflict errors without requested", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(envelope(400, { code: "version.conflict" }), { status: 400 })
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
      const error = await client.get("/common-grants/opportunities").catch(e => e);

      expect(error).toBeInstanceOf(VersionConflictError);
      expect("requested" in error).toBe(false);
    });

    it("does not throw on an unrecognized 400 body", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            { status: 400, message: "Bad", errors: [{ field: "title" }] },
            { status: 400 }
          )
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(400);
    });

    it("preserves the error body on a non-version 400 through a resource call", async () => {
      const oppId = "ac201443-5480-4e36-9799-a39765225153";
      const body = { status: 400, message: "Bad request", errors: [{ field: "id" }] };
      server.use(
        http.get(`/common-grants/opportunities/${oppId}`, () =>
          HttpResponse.json(body, { status: 400 })
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
      const error = await client.opportunities.get(oppId).catch(e => e);

      expect(error).toBeInstanceOf(ApiError);
      expect(error).not.toBeInstanceOf(VersionError);
      expect(error.status).toBe(400);
      expect(error.error).toEqual(body);
      expect(error.message).toBe(`Failed to get opportunity ${oppId}: 400 Bad request`);
    });

    it("does not throw a VersionError on a non-JSON 406 body", async () => {
      server.use(
        http.get("/common-grants/opportunities", () => HttpResponse.text("nope", { status: 406 }))
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(406);
    });

    it("rejects through a resource call", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            envelope(406, { code: "version.unsupported", requested: "0.4.0", scope: "operation" }),
            { status: 406 }
          )
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
      const error = await client.opportunities.list({ page: 1 }).catch(e => e);

      expect(error).toBeInstanceOf(VersionError);
      expect(error.code).toBe("version.unsupported");
    });

    it("rejects when only a caller-supplied CG-Version was sent", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(envelope(400, { code: "version.malformed", requested: "v1" }), {
            status: 400,
          })
        )
      );

      const client = new Client({ baseUrl: BASE_URL });

      await expect(
        client.fetch("/common-grants/opportunities", { headers: { "CG-Version": "v1" } })
      ).rejects.toThrow(VersionError);
    });

    it("rejects when a caller sends an empty CG-Version", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(envelope(400, { code: "version.malformed", requested: "" }), {
            status: 400,
          })
        )
      );

      const client = new Client({ baseUrl: BASE_URL });

      await expect(
        client.fetch("/common-grants/opportunities", { headers: { "CG-Version": "" } })
      ).rejects.toThrow(VersionError);
    });

    it("returns a version-error body unchanged when no CG-Version was sent", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(envelope(400, { code: "version.conflict" }), { status: 400 })
        )
      );

      const client = new Client({ baseUrl: BASE_URL });
      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(400);
    });
  });

  describe("getVersions", () => {
    const success = (data: unknown) => ({ status: 200, message: "Success", data });

    it("parses a full discovery payload and keeps unknown fields", async () => {
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json(
            success({
              versions: ["0.5.0", "0.6.0"],
              defaultVersion: "0.6.0",
              upcomingDefault: { version: "0.6.0", date: "2027-03-01T00:00:00Z" },
              deprecated: { "0.5.0": { deprecation: "2026-01-01T00:00:00Z" } },
              operations: {
                "GET /common-grants/forms/{formId}": {
                  versions: ["0.6.0"],
                  defaultVersion: "0.6.0",
                },
              },
              extraField: "kept",
            })
          )
        )
      );

      const client = new Client({ baseUrl: BASE_URL });
      const result = await client.getVersions();

      expect(result?.versions).toEqual(["0.5.0", "0.6.0"]);
      expect(result?.defaultVersion).toBe("0.6.0");
      expect(result?.upcomingDefault?.version).toBe("0.6.0");
      expect(result?.upcomingDefault?.date).toBeInstanceOf(Date);
      expect(result?.upcomingDefault?.date.toISOString()).toBe("2027-03-01T00:00:00.000Z");
      expect(result?.deprecated?.["0.5.0"].deprecation).toBeInstanceOf(Date);
      expect(result?.deprecated?.["0.5.0"].sunset).toBeUndefined();
      expect(result?.operations?.["GET /common-grants/forms/{formId}"]).toEqual({
        versions: ["0.6.0"],
        defaultVersion: "0.6.0",
      });
      expect((result as Record<string, unknown>).extraField).toBe("kept");
    });

    it("parses a minimal discovery payload", async () => {
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json(success({ versions: ["0.6.0"], defaultVersion: "0.6.0" }))
        )
      );

      const client = new Client({ baseUrl: BASE_URL });
      const result = await client.getVersions();

      expect(result?.versions).toEqual(["0.6.0"]);
      expect(result?.defaultVersion).toBe("0.6.0");
    });

    it("accepts a version newer than the SDK knows", async () => {
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json(success({ versions: ["0.6.0", "9.1.0"], defaultVersion: "9.1.0" }))
        )
      );

      const client = new Client({ baseUrl: BASE_URL });
      const result = await client.getVersions();

      expect(result?.versions).toContain("9.1.0");
      expect(result?.defaultVersion).toBe("9.1.0");
    });

    it("does not send CG-Version even when the client has a version", async () => {
      let received: string | null = "unset";
      server.use(
        http.get("/common-grants/versions", ({ request }) => {
          received = request.headers.get("CG-Version");
          return HttpResponse.json(success({ versions: ["0.6.0"], defaultVersion: "0.6.0" }));
        })
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      await client.getVersions();

      expect(received).toBeNull();
    });

    it("resolves to null on 404", async () => {
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json({ status: 404, message: "Not found" }, { status: 404 })
        )
      );

      const client = new Client({ baseUrl: BASE_URL });

      await expect(client.getVersions()).resolves.toBeNull();
    });

    it("rejects on a 500 response", async () => {
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json({ status: 500, message: "Boom" }, { status: 500 })
        )
      );

      const client = new Client({ baseUrl: BASE_URL });

      await expect(client.getVersions()).rejects.toThrow("Failed to get versions: 500");
    });

    it("rejects with an ApiError, not a VersionError, on a version-error body", async () => {
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json(
            {
              status: 400,
              message: "Version error",
              errors: [
                {
                  field: "CG-Version",
                  code: "version.conflict",
                  message: "Conflicting versions",
                  supported: ["0.6.0"],
                  defaultVersion: "0.6.0",
                },
              ],
            },
            { status: 400 }
          )
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const error = await client.getVersions().catch(e => e);

      expect(error).not.toBeInstanceOf(VersionError);
      expect(error).toBeInstanceOf(ApiError);
      expect(error.status).toBe(400);
      expect(error.message).toContain("Failed to get versions: 400");
    });

    it("rejects when the payload fails validation", async () => {
      server.use(
        http.get("/common-grants/versions", () =>
          HttpResponse.json(success({ versions: [], defaultVersion: "0.6.0" }))
        )
      );

      const client = new Client({ baseUrl: BASE_URL });

      await expect(client.getVersions()).rejects.toThrow(ZodError);
    });
  });
});
