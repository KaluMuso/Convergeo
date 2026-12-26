import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

/**
 * `JSON.parse` keeps only the last of two same-named keys in one object, so a
 * repeated key silently drops text. The files are read as text to catch that.
 */
const MESSAGES = join(__dirname, "../messages");

/** Dotted paths of keys that appear more than once in their object. */
function duplicateKeys(json: string): string[] {
  const duplicates: string[] = [];
  const open: { keys: Set<string>; path: string }[] = [];
  let lastKey = "";
  // Strings (with a following colon when they are keys) and object/array bounds.
  for (const [token, text, colon] of json.matchAll(/("(?:[^"\\]|\\.)*")(\s*:)?|[{}[\]]/g)) {
    if (token === "{" || token === "[") {
      const parent = open.at(-1)?.path ?? "";
      open.push({ keys: new Set(), path: parent ? `${parent}.${lastKey}` : lastKey });
      lastKey = "";
    } else if (token === "}" || token === "]") {
      open.pop();
    } else if (colon && text) {
      const key = JSON.parse(text) as string;
      const current = open.at(-1)!;
      if (current.keys.has(key)) duplicates.push(current.path ? `${current.path}.${key}` : key);
      current.keys.add(key);
      lastKey = key;
    }
  }
  return duplicates;
}

describe("message files", () => {
  it("finds a repeated key", () => {
    expect(duplicateKeys('{"a": {"b": "x: {y}", "c": [{"b": 1}], "b": 2}, "d": 3}')).toEqual([
      "a.b",
    ]);
  });

  it("never repeat a key in one object", () => {
    const files = readdirSync(MESSAGES, { recursive: true, encoding: "utf8" }).filter((file) =>
      file.endsWith(".json"),
    );
    expect(files.length).toBeGreaterThan(50);
    const found = files.flatMap((file) =>
      duplicateKeys(readFileSync(join(MESSAGES, file), "utf8")).map((key) => `${file}: ${key}`),
    );
    expect(found).toEqual([]);
  });
});
