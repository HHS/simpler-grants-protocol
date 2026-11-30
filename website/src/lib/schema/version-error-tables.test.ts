import { describe, it, expect } from "vitest";
import { SchemaLoader } from "./schema-loader";
import { schemaFilePath } from "./schema-files";
import { TableGenerator } from "./table-generator";

/**
 * The version error tables on the versioning page read each error's own
 * `status` and `errors` rows in place of `Error`'s, since the child narrows
 * them. TypeSpec doesn't carry a doc comment onto a narrowed property, so each
 * model has to document them itself or the table shows a blank description.
 */

const VERSION_ERRORS = [
  "VersionMalformedError",
  "VersionConflictError",
  "VersionUnsupportedError",
  "VersionRetiredError",
] as const;

describe("version error schema tables", () => {
  for (const name of VERSION_ERRORS) {
    describe(name, () => {
      const rows = TableGenerator.generatePropertyRows(
        SchemaLoader.loadSchema(schemaFilePath(name)),
      );

      it("lists status, message and errors", () => {
        expect(rows.map((row) => row.property).sort()).toEqual([
          "errors",
          "message",
          "status",
        ]);
      });

      it.each(["status", "message", "errors"])("describes %s", (property) => {
        const row = rows.find((r) => r.property === property);
        expect(row?.description.trim()).not.toBe("");
      });
    });
  }
});
