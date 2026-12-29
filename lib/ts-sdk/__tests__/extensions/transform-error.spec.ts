import { describe, expect, it } from "vitest";
import { TransformError } from "@/extensions";

describe("TransformError", () => {
  describe("code", () => {
    it("sets code from options", () => {
      const err = new TransformError("dropped", { code: "migration.dropped" });

      expect(err.code).toBe("migration.dropped");
    });

    it("leaves code undefined when options are omitted", () => {
      const err = new TransformError("m");

      expect(err.code).toBeUndefined();
    });

    it("leaves code undefined when options omit code", () => {
      const err = new TransformError("m", { path: "a" });

      expect(err.code).toBeUndefined();
      expect(err.path).toBe("a");
    });

    it("sets other fields alongside code", () => {
      const cause = new Error("boom");
      const err = new TransformError("m", {
        path: "a.b",
        handler: "h",
        sourceValue: { x: 1 },
        cause,
        code: "migration.dropped",
      });

      expect(err.code).toBe("migration.dropped");
      expect(err.message).toBe("m");
      expect(err.path).toBe("a.b");
      expect(err.handler).toBe("h");
      expect(err.sourceValue).toEqual({ x: 1 });
      expect(err.cause).toBe(cause);
    });
  });
});
