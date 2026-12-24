import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest";
import { ZodError } from "zod";
import { http, HttpResponse, setupServer } from "../utils/mock-fetch.js";
import {
  ApiError,
  Client,
  UnconfirmedVersionError,
  VersionConflictError,
  VersionError,
  VersionMalformedError,
  VersionMismatchError,
  VersionRetiredError,
  VersionUnsupportedError,
  type VersionLifecycleEvent,
} from "../../src/client/index.js";
import { firstTime } from "../../src/client/lifecycle.js";

// =============================================================================
// Mock server and constants
// =============================================================================

const BASE_URL = "https://api.example.org";
const server = setupServer();
// Confirms whatever version the request carried, like an ADR 0032 server
const confirm = (request: Request) => ({
  headers: { "CG-Version-Served": request.headers.get("CG-Version") ?? "" },
});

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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json({}, confirm(request));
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
          return HttpResponse.json(
            {
              status: 200,
              message: "Success",
              items: [],
              paginationInfo: { page: 1, pageSize: 10, totalItems: 0, totalPages: 0 },
            },
            confirm(request)
          );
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

    it("rejects a served version with a leading zero", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, servedHeaders("0.6.01"))
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const error = await client.get("/common-grants/opportunities").catch(e => e);

      expect(error).toBeInstanceOf(VersionMismatchError);
      expect(error.served).toBe("0.6.01");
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

    it("does not treat a missing CG-Version-Served header as a mismatch", async () => {
      server.use(http.get("/common-grants/opportunities", () => HttpResponse.json({})));

      const client = new Client({
        baseUrl: BASE_URL,
        version: "0.5.0",
        unconfirmedVersion: "allow",
      });
      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
    });

    it.each(["0.6", "0.6.0, 0.5.0"])(
      "rejects malformed or folded CG-Version-Served header %s",
      async served => {
        server.use(
          http.get("/common-grants/opportunities", () =>
            HttpResponse.json({}, servedHeaders(served))
          )
        );

        const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
        const error = await client.get("/common-grants/opportunities").catch(e => e);

        expect(error).toBeInstanceOf(VersionMismatchError);
        expect(error.served).toBe(served);
      }
    );

    it("accepts a served version of 32 characters", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, servedHeaders(`0.6.${"1".repeat(28)}`))
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });

      await expect(client.get("/common-grants/opportunities")).resolves.toBeInstanceOf(Response);
    });

    it.each([33, 5000])("rejects a served version of %s characters", async length => {
      const served = `0.6.${"1".repeat(length - 4)}`;
      server.use(
        http.get("/common-grants/opportunities", () => HttpResponse.json({}, servedHeaders(served)))
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });
      const error = await client.get("/common-grants/opportunities").catch(e => e);

      expect(error).toBeInstanceOf(VersionMismatchError);
      expect(error.served).toBe(served);
      expect(error.message).not.toContain(served);
      expect(error.message.length).toBeLessThan(150);
    });

    describe("unread body of a rejected response", () => {
      const failures = [
        { name: "mismatched", served: "0.5.0", error: VersionMismatchError },
        { name: "unconfirmed", served: "", error: UnconfirmedVersionError },
      ];
      const respond = (served: string, body: ReadableStream | null) =>
        server.use(
          http.get(
            "/common-grants/opportunities",
            () => new Response(body, { headers: { "CG-Version-Served": served } })
          )
        );
      const request = () =>
        new Client({ baseUrl: BASE_URL, version: "0.6.0" }).get("/common-grants/opportunities");

      it.each(failures)("is canceled when $name", async ({ served, error }) => {
        const cancel = vi.fn();
        respond(served, new ReadableStream({ cancel }));

        await expect(request()).rejects.toThrow(error);
        expect(cancel).toHaveBeenCalledTimes(1);
      });

      it.each(failures)("may be missing when $name", async ({ served, error }) => {
        respond(served, null);

        await expect(request()).rejects.toThrow(error);
      });

      it.each(failures)("may fail to cancel when $name", async ({ served, error }) => {
        const unhandled = vi.fn();
        process.on("unhandledRejection", unhandled);
        try {
          const cancel = vi.fn(() => Promise.reject(new Error("cancel failed")));
          respond(served, new ReadableStream({ cancel }));

          await expect(request()).rejects.toThrow(error);
          await new Promise(resolve => setTimeout(resolve, 0));

          expect(cancel).toHaveBeenCalledTimes(1);
          expect(unhandled).not.toHaveBeenCalled();
        } finally {
          process.off("unhandledRejection", unhandled);
        }
      });

      it.each(failures)("may throw from cancel when $name", async ({ served, error }) => {
        const body = new ReadableStream();
        const cancel = vi.spyOn(body, "cancel").mockImplementation(() => {
          throw new Error("cancel threw");
        });
        respond(served, body);

        await expect(request()).rejects.toThrow(error);
        expect(cancel).toHaveBeenCalledTimes(1);
      });

      it.each(failures)("may hang on cancel when $name", async ({ served, error }) => {
        const cancel = vi.fn(() => new Promise<void>(() => {}));
        respond(served, new ReadableStream({ cancel }));

        await expect(request()).rejects.toThrow(error);
        expect(cancel).toHaveBeenCalledTimes(1);
      });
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

    describe.each(["0.5.0", "0.6", "0.6.0, 0.5.0"])("on an error response with %s", served => {
      const failWith = (status: number) => () =>
        HttpResponse.json(
          { status, message: "Nope", errors: [] },
          { status, headers: { "CG-Version-Served": served } }
        );

      it.each([400, 404, 406, 500])("low-level methods return the %s unchanged", async status => {
        server.use(http.all("/common-grants/opportunities", failWith(status)));
        const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });

        for (const response of [
          await client.get("/common-grants/opportunities"),
          await client.post("/common-grants/opportunities", {}),
          await client.fetch("/common-grants/opportunities", { method: "DELETE" }),
        ]) {
          expect(response.status).toBe(status);
          expect(await response.json()).toMatchObject({ message: "Nope" });
        }
      });

      it.each([404, 500])("resource methods throw an ApiError with status %s", async status => {
        server.use(http.all(/^\/common-grants\/opportunities/, failWith(status)));
        const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });

        for (const call of [
          () => client.opportunities.get("00000000-0000-0000-0000-000000000000"),
          () => client.opportunities.list(),
          () => client.opportunities.search({ query: "x" }),
        ]) {
          const error = await call().catch(e => e);
          expect(error).toBeInstanceOf(ApiError);
          expect(error.status).toBe(status);
        }
      });
    });

    it("rejects when a later page is served at another version", async () => {
      server.use(
        http.get("/common-grants/opportunities", ({ url }) => {
          const page = Number(new URL(url).searchParams.get("page"));
          return HttpResponse.json(
            {
              status: 200,
              message: "Success",
              items: [{}],
              paginationInfo: { page, pageSize: 1, totalItems: 2, totalPages: 2 },
            },
            servedHeaders(page === 1 ? "0.6.0" : "0.5.0")
          );
        })
      );
      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0", pageSize: 1 });

      await expect(client.opportunities.list()).rejects.toThrow(VersionMismatchError);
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

    it("discards the unread body", async () => {
      const { code, status, extra } = cases[0];
      const response = HttpResponse.json(envelope(status, { code, ...extra }), { status });
      server.use(http.get("/common-grants/opportunities", () => response));

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(VersionError);
      expect(response.bodyUsed).toBe(true);
    });

    it("wins over a mismatched CG-Version-Served", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(envelope(400, { code: "version.conflict" }), {
            status: 400,
            headers: { "CG-Version-Served": "0.5.0" },
          })
        )
      );
      const client = new Client({ baseUrl: BASE_URL, version: "0.6.0" });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(
        VersionConflictError
      );
    });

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

    it("reads a null discovery as omitted, as the Python models serialize it", async () => {
      const detail = { code: "version.unsupported", requested: "0.4.0", scope: "operation" };
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(envelope(406, { ...detail, discovery: null }), { status: 406 })
        )
      );

      const client = new Client({ baseUrl: BASE_URL, version: "0.4.0" });
      const error = await client.get("/common-grants/opportunities").catch(e => e);

      expect(error).toBeInstanceOf(VersionUnsupportedError);
      expect(error.discovery).toBeUndefined();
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

    it("discards the unread body on 404", async () => {
      const cancel = vi.fn();
      server.use(
        http.get(
          "/common-grants/versions",
          () => new Response(new ReadableStream({ cancel }), { status: 404 })
        )
      );

      await expect(new Client({ baseUrl: BASE_URL }).getVersions()).resolves.toBeNull();
      expect(cancel).toHaveBeenCalledTimes(1);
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
  describe("unconfirmed versions", () => {
    const page = {
      status: 200,
      message: "Success",
      items: [],
      paginationInfo: { page: 1, pageSize: 10, totalItems: 0, totalPages: 0 },
    };
    // A distinct base URL per test keeps the process-wide warning dedupe apart
    let n = 0;
    const freshUrl = () => `https://unconfirmed-${++n}.example.org`;

    const unconfirmed = () =>
      server.use(http.get("/common-grants/opportunities", () => HttpResponse.json(page)));

    afterEach(() => vi.restoreAllMocks());

    it("throws UnconfirmedVersionError by default for 0.6.0", async () => {
      unconfirmed();
      const client = new Client({ baseUrl: freshUrl(), version: "0.6.0" });

      const error = await client.get("/common-grants/opportunities").catch(e => e);

      expect(error).toBeInstanceOf(UnconfirmedVersionError);
      expect(error.requested).toBe("0.6.0");
      expect(error.message).toContain("predates version negotiation");
      expect(error.message).toContain("Access-Control-Expose-Headers");
    });

    it("throws for a blank CG-Version-Served header", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(page, { headers: { "CG-Version-Served": "  " } })
        )
      );
      const client = new Client({ baseUrl: freshUrl(), version: "0.6.0" });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(
        UnconfirmedVersionError
      );
    });

    it("throws for versions after 0.6.0 too", async () => {
      unconfirmed();
      const client = new Client({ baseUrl: freshUrl(), version: "1.0.0" });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(
        UnconfirmedVersionError
      );
    });

    it("throws through a resource call", async () => {
      unconfirmed();
      const client = new Client({ baseUrl: freshUrl(), version: "0.6.0" });

      await expect(client.opportunities.list({ page: 1 })).rejects.toThrow(UnconfirmedVersionError);
    });

    it("warns once per base URL and version by default below 0.6.0", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      unconfirmed();
      const client = new Client({ baseUrl: freshUrl(), version: "0.5.0" });

      const first = await client.get("/common-grants/opportunities");
      await client.get("/common-grants/opportunities");

      expect(first.status).toBe(200);
      expect(warn).toHaveBeenCalledTimes(1);
      expect(warn.mock.calls[0][0]).toContain("0.5.0");
      expect(warn.mock.calls[0][0]).toContain("CG-Version-Served");
    });

    it('"error" throws below 0.6.0', async () => {
      unconfirmed();
      const client = new Client({
        baseUrl: freshUrl(),
        version: "0.5.0",
        unconfirmedVersion: "error",
      });

      await expect(client.get("/common-grants/opportunities")).rejects.toThrow(
        UnconfirmedVersionError
      );
    });

    it('"warn" reads a 0.6.0 response with a warning', async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      unconfirmed();
      const client = new Client({
        baseUrl: freshUrl(),
        version: "0.6.0",
        unconfirmedVersion: "warn",
      });

      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
      expect(warn).toHaveBeenCalledTimes(1);
    });

    it('"allow" reads the response silently', async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      unconfirmed();
      const client = new Client({
        baseUrl: freshUrl(),
        version: "0.6.0",
        unconfirmedVersion: "allow",
      });

      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
      expect(warn).not.toHaveBeenCalled();
    });

    it("skips the check when no version was sent", async () => {
      unconfirmed();
      const client = new Client({ baseUrl: freshUrl() });

      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
    });

    it("skips the check on routes outside /common-grants/", async () => {
      server.use(http.get("/custom/thing", () => HttpResponse.json({})));
      const client = new Client({ baseUrl: freshUrl(), version: "0.6.0" });

      const response = await client.fetch("/custom/thing", { headers: { "CG-Version": "0.6.0" } });

      expect(response.status).toBe(200);
    });

    it("skips the check on error responses", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({ status: 404, message: "Not found", errors: [] }, { status: 404 })
        )
      );
      const client = new Client({ baseUrl: freshUrl(), version: "0.6.0" });

      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(404);
    });

    it("rejects an invalid unconfirmedVersion", () => {
      expect(
        () =>
          new Client({
            baseUrl: BASE_URL,
            unconfirmedVersion: "sometimes" as never,
          })
      ).toThrow(/unconfirmedVersion/);
    });
  });

  describe("version lifecycle", () => {
    const deprecated = {
      Deprecation: "@1767225600",
      Sunset: "Wed, 30 Jun 2027 00:00:00 GMT",
      Link: [
        '<https://api.example.org/docs/deprecation>; rel="deprecation"',
        '<https://api.example.org/docs/sunset>; rel=sunset; type="text/html"',
        '<https://api.example.org/common-grants/versions>; rel="successor-version version-history"',
      ].join(", "),
      "CG-Version-Served": "0.5.0",
    };
    let n = 0;
    const freshUrl = () => `https://lifecycle-${++n}.example.org`;

    afterEach(() => vi.restoreAllMocks());

    it("passes a parsed event to onVersionLifecycle on every response", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: deprecated })
        )
      );
      const events: VersionLifecycleEvent[] = [];
      const baseUrl = freshUrl();
      const client = new Client({
        baseUrl,
        version: "0.5.0",
        onVersionLifecycle: e => events.push(e),
      });

      await client.get("/common-grants/opportunities?page=2");
      await client.get("/common-grants/opportunities");

      expect(events).toHaveLength(2);
      const [event] = events;
      expect(event.baseUrl).toBe(baseUrl);
      expect(event.path).toBe("/common-grants/opportunities");
      expect(event.status).toBe(200);
      expect(event.requestedVersion).toBe("0.5.0");
      expect(event.servedVersion).toBe("0.5.0");
      expect(event.signals).toEqual([
        "deprecation",
        "sunset",
        "successor-version",
        "version-history",
      ]);
      expect(event.deprecation?.raw).toBe("@1767225600");
      expect(event.deprecation?.date?.toISOString()).toBe("2026-01-01T00:00:00.000Z");
      expect(event.sunset?.date?.toISOString()).toBe("2027-06-30T00:00:00.000Z");
      expect(event.links).toEqual({
        deprecation: "https://api.example.org/docs/deprecation",
        sunset: "https://api.example.org/docs/sunset",
        "successor-version": "https://api.example.org/common-grants/versions",
        "version-history": "https://api.example.org/common-grants/versions",
      });
    });

    it("keeps an unparseable Deprecation value as raw", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { Deprecation: "true" } })
        )
      );
      const events: VersionLifecycleEvent[] = [];
      const client = new Client({ baseUrl: freshUrl(), onVersionLifecycle: e => events.push(e) });

      await client.get("/common-grants/opportunities");

      expect(events[0].signals).toEqual(["deprecation"]);
      expect(events[0].deprecation).toEqual({ raw: "true" });
      expect(events[0].requestedVersion).toBeUndefined();
    });

    it("keeps an out-of-range Deprecation timestamp as raw without throwing under default logging", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { Deprecation: "@99999999999999" } })
        )
      );
      const events: VersionLifecycleEvent[] = [];
      const defaultClient = new Client({ baseUrl: freshUrl() });
      const callbackClient = new Client({
        baseUrl: freshUrl(),
        onVersionLifecycle: e => events.push(e),
      });

      await expect(defaultClient.get("/common-grants/opportunities")).resolves.toBeDefined();
      await callbackClient.get("/common-grants/opportunities");

      expect(warn).toHaveBeenCalledTimes(1);
      expect(warn.mock.calls[0][0]).toContain("(@99999999999999)");
      expect(events[0].deprecation).toEqual({ raw: "@99999999999999" });
    });

    it.each([
      ["1", undefined],
      ["2027", undefined],
      ["Tue, 01 Jan 2030 00:00:00 +0500", undefined],
      ["01 Jan 2030 00:00:00 GMT", undefined],
      ["Sun, 06 Nov 1994 08:49:37 GMT", "1994-11-06T08:49:37.000Z"],
      ["Sunday, 06-Nov-94 08:49:37 GMT", "1994-11-06T08:49:37.000Z"],
      ["Sun Nov  6 08:49:37 1994", "1994-11-06T08:49:37.000Z"],
      ["Sun Nov 13 08:49:37 1994", "1994-11-13T08:49:37.000Z"],
      ["Tue, 29 Feb 2028 00:00:00 GMT", "2028-02-29T00:00:00.000Z"],
      ["Mon, 29 Feb 2027 00:00:00 GMT", undefined],
      ["Wed, 31 Feb 2027 00:00:00 GMT", undefined],
      ["Wed Feb 31 00:00:00 2027", undefined],
      ["Sun, 00 Nov 2027 00:00:00 GMT", undefined],
      ["Sun, 06 Nov 2027 24:00:00 GMT", undefined],
      ["Sun, 06 Nov 2027 23:60:00 GMT", undefined],
      ["Sun, 06 Nov 2027 23:59:60 GMT", undefined],
      ["Sunday, 06-Nov-55 08:49:37 GMT", "2055-11-06T08:49:37.000Z"],
      ["Sunday, 06-Nov-00 08:49:37 GMT", "2000-11-06T08:49:37.000Z"],
      ["Sunday, 06-Nov-68 08:49:37 GMT", "2068-11-06T08:49:37.000Z"],
      ["Sunday, 06-Nov-69 08:49:37 GMT", "1969-11-06T08:49:37.000Z"],
      ["Sun, 06 Nov 055 08:49:37 GMT", "2055-11-06T08:49:37.000Z"],
      ["Sun, 06 Nov 155 08:49:37 GMT", "0155-11-06T08:49:37.000Z"],
      ["Sun Nov  6 08:49:37 0055", "2055-11-06T08:49:37.000Z"],
      ["Sun, 06 Xyz 2027 08:49:37 GMT", undefined],
      ["Sun, 06 nov 2027 08:49:37 GMT", "2027-11-06T08:49:37.000Z"],
      ["Sun, 06-Nov 2027 08:49:37 GMT", undefined],
      ["Xyz, 06 Nov 2027 08:49:37 GMT", "2027-11-06T08:49:37.000Z"],
      ["Xyz Nov  6 08:49:37 1994", undefined],
      // Keep this table the same as test_sunset_parses_only_http_dates in the Python SDK
    ])("parses Sunset %j only as an RFC 9110 HTTP-date", async (raw, expected) => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { Sunset: raw } })
        )
      );
      const events: VersionLifecycleEvent[] = [];
      const client = new Client({ baseUrl: freshUrl(), onVersionLifecycle: e => events.push(e) });

      await client.get("/common-grants/opportunities");

      expect(events[0].sunset?.raw).toBe(raw);
      expect(events[0].sunset?.date?.toISOString()).toBe(expected);
    });

    it("ignores unrelated Link relations", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { Link: '<https://x.example/next>; rel="next"' } })
        )
      );
      const callback = vi.fn();
      const client = new Client({ baseUrl: freshUrl(), onVersionLifecycle: callback });

      await client.get("/common-grants/opportunities");

      expect(callback).not.toHaveBeenCalled();
    });

    /** The event links the client reads from one `Link` header, or undefined with no event. */
    const linksFrom = async (link: string) => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { Link: link } })
        )
      );
      const events: VersionLifecycleEvent[] = [];
      const client = new Client({ baseUrl: freshUrl(), onVersionLifecycle: e => events.push(e) });
      await client.get("/common-grants/opportunities");
      return events[0]?.links;
    };

    it.each([
      [
        '<https://docs.example/guide>; title="Migration guide, <v0.5> to <v0.6>"; rel="deprecation"',
        { deprecation: "https://docs.example/guide" },
      ],
      ['<https://a.example>; title="see; rel=deprecation "; rel="next"', undefined],
      [
        '<https://a.example>; title="a \\" , <https://b.example>; rel=sunset"; rel=deprecation',
        { deprecation: "https://a.example" },
      ],
      ['<https://a.example>; rel="next"; rel="deprecation"', undefined],
      [
        '<https://a.example>; title=a,b; rel=sunset, <https://b.example>; rel="deprecation"',
        { sunset: "https://a.example", deprecation: "https://b.example" },
      ],
      ['<https://a.example>; title="unclosed; rel=deprecation', undefined],
      ['<https://a.example>; rel="deprecation', undefined],
      ["<https://a.example>; title=x, <https://b.example; rel=deprecation", undefined],
      [
        "<https://a.example, <https://b.example>; rel=deprecation",
        { deprecation: "https://b.example" },
      ],
    ])("reads the Link header %s", async (link, expected) => {
      expect(await linksFrom(link)).toEqual(expected);
    });

    it.each([",<", '"\\', '\\"', ';rel="', ";rel=", '<a>;title="', ", ", "; ", ",<a>;rel=x "])(
      "reads a long Link header repeating %j in linear time",
      async part => {
        const start = performance.now();
        await linksFrom("<https://a.example>" + part.repeat(100_000));
        await linksFrom('<https://a.example>; title="' + part.repeat(100_000));
        expect(performance.now() - start).toBeLessThan(2000);
      }
    );

    it("does not report lifecycle headers on routes outside /common-grants/", async () => {
      server.use(http.get("/custom/thing", () => HttpResponse.json({}, { headers: deprecated })));
      const callback = vi.fn();
      const client = new Client({ baseUrl: freshUrl(), onVersionLifecycle: callback });

      await client.get("/custom/thing");

      expect(callback).not.toHaveBeenCalled();
    });

    it("logs once per base URL, served version, and signal by default", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: deprecated })
        )
      );
      const baseUrl = freshUrl();
      const client = new Client({ baseUrl, version: "0.5.0" });

      await client.get("/common-grants/opportunities");
      await client.get("/common-grants/opportunities");
      await new Client({ baseUrl, version: "0.5.0" }).get("/common-grants/opportunities");

      // One warning each for deprecation, sunset, and successor-version;
      // version-history alone doesn't warn
      expect(warn).toHaveBeenCalledTimes(3);
      expect(warn.mock.calls[0][0]).toContain("is deprecated");
      expect(warn.mock.calls[0][0]).toContain(baseUrl);
      expect(warn.mock.calls[1][0]).toContain("sunset");
      expect(warn.mock.calls[2][0]).toContain("has a successor version");
      // The successor URL appears only in its own warning
      expect(warn.mock.calls[0][0]).not.toContain("common-grants/versions");
      expect(warn.mock.calls[1][0]).not.toContain("common-grants/versions");
    });

    it("warns once on an ADR 0032 default-change notice", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            {},
            {
              headers: {
                "CG-Version-Served": "0.4.0",
                Link: [
                  '<https://api.example.org/common-grants/versions/0.5.0>; rel="successor-version"',
                  '<https://api.example.org/common-grants/versions>; rel="version-history"',
                ].join(", "),
              },
            }
          )
        )
      );
      const baseUrl = freshUrl();
      const client = new Client({ baseUrl });

      await client.get("/common-grants/opportunities");
      await client.get("/common-grants/opportunities");

      expect(warn).toHaveBeenCalledTimes(1);
      expect(warn.mock.calls[0][0]).toBe(
        `[@common-grants/sdk] Protocol version 0.4.0 at ${baseUrl}/common-grants/opportunities has a successor version ` +
          "(https://api.example.org/common-grants/versions/0.5.0); " +
          "see https://api.example.org/common-grants/versions. " +
          "Pass onVersionLifecycle to handle this, or null to silence it."
      );
    });

    it("passes a version-history-only link to the callback without default warnings", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            {},
            {
              headers: {
                Link: '<https://api.example.org/common-grants/versions>; rel="version-history"',
              },
            }
          )
        )
      );
      const events: VersionLifecycleEvent[] = [];

      await new Client({ baseUrl: freshUrl(), onVersionLifecycle: e => events.push(e) }).get(
        "/common-grants/opportunities"
      );
      await new Client({ baseUrl: freshUrl() }).get("/common-grants/opportunities");

      expect(events).toHaveLength(1);
      expect(events[0].signals).toEqual(["version-history"]);
      expect(warn).not.toHaveBeenCalled();
    });

    it("drops a malformed CG-Version-Served in default-version mode", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      let i = 0;
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            {},
            { headers: { Deprecation: "@1767225600", "CG-Version-Served": `evil-${++i}` } }
          )
        )
      );
      const events: VersionLifecycleEvent[] = [];
      const baseUrl = freshUrl();

      const callbackClient = new Client({ baseUrl, onVersionLifecycle: e => events.push(e) });
      await callbackClient.get("/common-grants/opportunities");
      await callbackClient.get("/common-grants/opportunities");
      const defaultClient = new Client({ baseUrl });
      await defaultClient.get("/common-grants/opportunities");
      await defaultClient.get("/common-grants/opportunities");

      expect(events.map(e => e.servedVersion)).toEqual([undefined, undefined]);
      expect(warn).toHaveBeenCalledTimes(1);
      expect(warn.mock.calls[0][0]).toContain("Protocol version default");
    });

    it.each([
      { version: undefined, status: 200 },
      { version: "0.5.0", status: 404 },
    ])(
      "drops an oversized CG-Version-Served when version is $version",
      async ({ version, status }) => {
        const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
        const oversized = () => `0.5.${"1".repeat(29)}${++n}`;
        server.use(
          http.get("/common-grants/opportunities", () =>
            HttpResponse.json(
              {},
              {
                status,
                headers: { Deprecation: "@1767225600", "CG-Version-Served": oversized() },
              }
            )
          )
        );
        const events: VersionLifecycleEvent[] = [];
        const baseUrl = freshUrl();

        await new Client({ baseUrl, version, onVersionLifecycle: e => events.push(e) }).get(
          "/common-grants/opportunities"
        );
        const client = new Client({ baseUrl, version });
        await client.get("/common-grants/opportunities");
        await client.get("/common-grants/opportunities");

        expect(events.map(e => e.servedVersion)).toEqual([undefined]);
        // One warning for two distinct values: neither became part of the dedupe key
        expect(warn).toHaveBeenCalledTimes(1);
        expect(warn.mock.calls[0][0]).toContain(`Protocol version ${version ?? "default"} at`);
      }
    );

    it("bounds the dedupe cache, evicting the oldest key first", () => {
      expect(firstTime("bounded")).toBe(true);
      for (let i = 0; i < 1023; i++) firstTime(`bounded-${i}`);
      expect(firstTime("bounded")).toBe(false);

      firstTime("bounded-1023");

      expect(firstTime("bounded")).toBe(true);
    });

    it.each([
      { name: "200 characters", raw: "x".repeat(200), shown: "x".repeat(200) },
      { name: "201 characters", raw: "x".repeat(201), shown: `${"x".repeat(200)}...` },
      {
        name: "ASCII controls",
        raw: "a\x1b[31mb\tc\x7f",
        shown: String.raw`a\x1b[31mb\x09c\x7f`,
      },
      { name: "C1 and Latin-1", raw: "a\x85b\x9bc\xe9", shown: String.raw`a\x85b\x9bc\xe9` },
    ])("limits and escapes server values in the default warning: $name", async ({ raw, shown }) => {
      const relations = ["deprecation", "sunset", "successor-version", "version-history"];
      const headers = {
        Deprecation: raw,
        Sunset: raw,
        Link: relations.map(relation => `<${raw}>; rel="${relation}"`).join(", "),
      };
      server.use(
        http.get("/common-grants/opportunities", () => HttpResponse.json({}, { headers }))
      );
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      const events: VersionLifecycleEvent[] = [];
      const baseUrl = freshUrl();

      await new Client({ baseUrl }).get("/common-grants/opportunities");
      await new Client({ baseUrl, onVersionLifecycle: e => events.push(e) }).get(
        "/common-grants/opportunities"
      );

      const start = `[@common-grants/sdk] Protocol version default at ${baseUrl}/common-grants/opportunities `;
      const end = ". Pass onVersionLifecycle to handle this, or null to silence it.";
      expect(warn.mock.calls.map(([message]) => message)).toEqual([
        `${start}is deprecated (${shown}); see ${shown}${end}`,
        `${start}has a sunset date (${shown}); see ${shown}${end}`,
        `${start}has a successor version (${shown}); see ${shown}${end}`,
      ]);
      // The event keeps the values as sent
      expect(events).toHaveLength(1);
      expect(events[0].deprecation?.raw).toBe(raw);
      expect(events[0].sunset?.raw).toBe(raw);
      expect(events[0].links).toEqual(Object.fromEntries(relations.map(r => [r, raw])));
    });

    it.each([
      ["https://user:secret@userinfo-1.example.org/v1/", "https://userinfo-1.example.org/v1"],
      ["https://secret@userinfo-2.example.org", "https://userinfo-2.example.org"],
      ["https://:secret@userinfo-3.example.org", "https://userinfo-3.example.org"],
      // Without userinfo, reported as configured, minus trailing slashes
      ["https://USERINFO-4.example.org:443/v1//", "https://USERINFO-4.example.org:443/v1"],
    ])("reports %s without userinfo", async (baseUrl, reported) => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      // Native fetch rejects URLs with credentials; a replacement may accept them
      const fetch = vi
        .spyOn(globalThis, "fetch")
        .mockImplementation(async () =>
          HttpResponse.json({}, { headers: { Deprecation: "@1767225600" } })
        );
      const events: VersionLifecycleEvent[] = [];

      for (const onVersionLifecycle of [
        undefined,
        (e: VersionLifecycleEvent) => void events.push(e),
      ]) {
        const client = new Client({ baseUrl, version: "0.5.0", onVersionLifecycle });
        await client.get("/common-grants/opportunities");
      }

      expect(events.map(e => e.baseUrl)).toEqual([reported]);
      // One unconfirmed-version warning and one lifecycle warning
      expect(warn).toHaveBeenCalledTimes(2);
      const [unconfirmed, lifecycle] = warn.mock.calls.map(([message]) => String(message));
      expect(unconfirmed).toContain(`${reported} `);
      expect(lifecycle).toContain(`${reported}/common-grants/opportunities `);
      expect(unconfirmed + lifecycle).not.toContain("secret");
      const url = `${baseUrl.replace(/\/+$/, "")}/common-grants/opportunities`;
      expect(fetch.mock.calls.map(([input]) => input)).toEqual([url, url]);
    });

    it("omits empty link targets from the default warning", async () => {
      const Link = ["deprecation", "successor-version", "version-history"]
        .map(relation => `<>; rel="${relation}"`)
        .join(", ");
      server.use(
        http.get("/common-grants/opportunities", () => HttpResponse.json({}, { headers: { Link } }))
      );
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      const baseUrl = freshUrl();

      await new Client({ baseUrl }).get("/common-grants/opportunities");

      expect(warn.mock.calls.map(([message]) => message.split(". Pass")[0])).toEqual([
        `[@common-grants/sdk] Protocol version default at ${baseUrl}/common-grants/opportunities is deprecated`,
        `[@common-grants/sdk] Protocol version default at ${baseUrl}/common-grants/opportunities has a successor version ()`,
      ]);
    });

    it("logs again for another base URL", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { Deprecation: "@1767225600" } })
        )
      );

      await new Client({ baseUrl: freshUrl() }).get("/common-grants/opportunities");
      await new Client({ baseUrl: freshUrl() }).get("/common-grants/opportunities");

      expect(warn).toHaveBeenCalledTimes(2);
    });

    it("null turns the default logging off", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: deprecated })
        )
      );
      const client = new Client({
        baseUrl: freshUrl(),
        version: "0.5.0",
        onVersionLifecycle: null,
      });

      await client.get("/common-grants/opportunities");

      expect(warn).not.toHaveBeenCalled();
    });

    it.each(["version.unsupported", "version.retired"])(
      "does not report lifecycle headers on a %s rejection",
      async code => {
        const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
        server.use(
          http.get("/common-grants/opportunities", () =>
            HttpResponse.json(
              {
                status: 406,
                message: "Version error",
                errors: [
                  {
                    code,
                    field: "CG-Version",
                    message: "Version 0.4.0 is not supported",
                    requested: "0.4.0",
                    scope: "deployment",
                    sunset: "2026-06-30T00:00:00Z",
                    supported: ["0.6.0"],
                    defaultVersion: "0.6.0",
                  },
                ],
              },
              { status: 406, headers: { ...deprecated, "CG-Version-Served": "0.6.0" } }
            )
          )
        );
        const callback = vi.fn();

        await expect(
          new Client({
            baseUrl: freshUrl(),
            version: "0.4.0",
            onVersionLifecycle: callback,
          }).get("/common-grants/opportunities")
        ).rejects.toThrow(VersionUnsupportedError);
        await expect(
          new Client({ baseUrl: freshUrl(), version: "0.4.0" }).get("/common-grants/opportunities")
        ).rejects.toThrow(VersionUnsupportedError);

        expect(callback).not.toHaveBeenCalled();
        expect(warn).not.toHaveBeenCalled();
      }
    );

    it.each(["0.6.0", "0.5.01", "0.5.0, 0.5.1"])(
      "does not report lifecycle headers when CG-Version-Served is %s for 0.5.0",
      async served => {
        const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
        server.use(
          http.get("/common-grants/opportunities", () =>
            HttpResponse.json({}, { headers: { ...deprecated, "CG-Version-Served": served } })
          )
        );
        const callback = vi.fn();

        await expect(
          new Client({
            baseUrl: freshUrl(),
            version: "0.5.0",
            onVersionLifecycle: callback,
          }).get("/common-grants/opportunities")
        ).rejects.toThrow(VersionMismatchError);
        await expect(
          new Client({ baseUrl: freshUrl(), version: "0.5.0" }).get("/common-grants/opportunities")
        ).rejects.toThrow(VersionMismatchError);

        expect(callback).not.toHaveBeenCalled();
        expect(warn).not.toHaveBeenCalled();
      }
    );

    it("does not report lifecycle headers on an unconfirmed response that throws", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: { Deprecation: "@1767225600" } })
        )
      );
      const callback = vi.fn();

      await expect(
        new Client({
          baseUrl: freshUrl(),
          version: "0.6.0",
          unconfirmedVersion: "error",
          onVersionLifecycle: callback,
        }).get("/common-grants/opportunities")
      ).rejects.toThrow(UnconfirmedVersionError);
      await expect(
        new Client({ baseUrl: freshUrl(), version: "0.6.0", unconfirmedVersion: "error" }).get(
          "/common-grants/opportunities"
        )
      ).rejects.toThrow(UnconfirmedVersionError);

      expect(callback).not.toHaveBeenCalled();
      expect(warn).not.toHaveBeenCalled();
    });

    it("reports lifecycle headers on error responses", async () => {
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json(
            { status: 404, message: "Not found", errors: [] },
            { status: 404, headers: { Sunset: "Wed, 30 Jun 2027 00:00:00 GMT" } }
          )
        )
      );
      const events: VersionLifecycleEvent[] = [];
      const client = new Client({ baseUrl: freshUrl(), onVersionLifecycle: e => events.push(e) });

      await client.get("/common-grants/opportunities");

      expect(events[0].status).toBe(404);
      expect(events[0].signals).toEqual(["sunset"]);
    });

    it.each(["0.5.0", "0.6.01", "0.6.0, 0.5.0"])(
      "reports lifecycle headers on an error response served as %s for 0.6.0",
      async served => {
        server.use(
          http.get("/common-grants/opportunities", () =>
            HttpResponse.json(
              { status: 500, message: "Boom", errors: [] },
              { status: 500, headers: { ...deprecated, "CG-Version-Served": served } }
            )
          )
        );
        const events: VersionLifecycleEvent[] = [];
        const client = new Client({
          baseUrl: freshUrl(),
          version: "0.6.0",
          onVersionLifecycle: e => events.push(e),
        });

        await client.get("/common-grants/opportunities");

        expect(events).toHaveLength(1);
        expect(events[0]).toMatchObject({
          status: 500,
          requestedVersion: "0.6.0",
          servedVersion: served === "0.5.0" ? "0.5.0" : undefined,
        });
      }
    );

    it("logs callback exceptions without failing a successful response", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: deprecated })
        )
      );
      const client = new Client({
        baseUrl: freshUrl(),
        version: "0.5.0",
        onVersionLifecycle: () => {
          throw new Error("cb boom");
        },
      });

      const response = await client.get("/common-grants/opportunities");

      expect(response.status).toBe(200);
      expect(warn).toHaveBeenCalledWith(
        "[@common-grants/sdk] onVersionLifecycle callback failed:",
        expect.any(Error)
      );
    });

    it("logs a rejected async callback without an unhandled rejection", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      const unhandled = vi.fn();
      process.on("unhandledRejection", unhandled);
      server.use(
        http.get("/common-grants/opportunities", () =>
          HttpResponse.json({}, { headers: deprecated })
        )
      );
      const failure = new Error("async boom");
      const client = new Client({
        baseUrl: freshUrl(),
        version: "0.5.0",
        onVersionLifecycle: async () => {
          throw failure;
        },
      });

      try {
        const response = await client.get("/common-grants/opportunities");
        // Let the rejection settle and any unhandled-rejection event fire
        await new Promise(resolve => setTimeout(resolve, 0));

        expect(response.status).toBe(200);
        expect(warn).toHaveBeenCalledWith(
          "[@common-grants/sdk] onVersionLifecycle callback failed:",
          failure
        );
        expect(unhandled).not.toHaveBeenCalled();
      } finally {
        process.off("unhandledRejection", unhandled);
      }
    });
  });
});
