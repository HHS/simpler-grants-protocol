import { describe, it, expect } from "vitest";
import { formatPath } from "@/migrations/paths";

describe("formatPath", () => {
  it.each<[string, readonly PropertyKey[], string | undefined]>([
    [
      "bracket-quotes a key with colons",
      ["identifiers", "org:us:ein", "id"],
      'identifiers["org:us:ein"].id',
    ],
    ["joins plain keys with dots", ["a", "b", "c"], "a.b.c"],
    ["formats numeric indexes as [n]", ["items", 0, "name"], "items[0].name"],
    ["brackets a leading non-identifier key", ["org:us:ein"], '["org:us:ein"]'],
    ["brackets a key containing a dot", ["a", "x.y"], 'a["x.y"]'],
    ["JSON-escapes double quotes in keys", ["a", 'say "hi"'], 'a["say \\"hi\\""]'],
    ["keeps $ and _ identifiers dotted", ["$ref", "_id", "a$b_c"], "$ref._id.a$b_c"],
    ["returns undefined for an empty path", [], undefined],
  ])("%s", (_name, segments, expected) => {
    expect(formatPath(segments)).toBe(expected);
  });
});
