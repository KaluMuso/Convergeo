import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

/**
 * A message with a `{placeholder}` read with `t("key")` and no values does not
 * format: the development build prints the message's id, and the production
 * build only happens to hand the template back. Labels that are filled in later
 * must be read with `t.raw("key")`.
 */
const REPO = join(__dirname, "../../..");
const MESSAGES = join(REPO, "packages/i18n/messages/en");

function templatedKeys(): Map<string, boolean> {
  const keys = new Map<string, boolean>();
  const walk = (value: unknown, key: string) => {
    if (typeof value === "string") keys.set(key, /\{\s*\w+/.test(value));
    else for (const [name, child] of Object.entries(value as object)) walk(child, `${key}.${name}`);
  };
  for (const file of readdirSync(MESSAGES)) {
    const namespace = file.replace(/\.json$/, "");
    const content = JSON.parse(readFileSync(join(MESSAGES, file), "utf8")) as object;
    walk(content, namespace);
  }
  return keys;
}

function sources(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    if (["node_modules", ".next", ".turbo", "public"].includes(entry.name)) return [];
    const path = join(directory, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(entry.name) && !entry.name.includes(".test.") ? [path] : [];
  });
}

const DECLARATION =
  /(?:const|let)\s+(\w+)\s*=\s*(?:await\s+)?(?:useTranslations|getTranslations|createTranslator)\(\s*(?:"([^"]*)"|\{[^}]*?namespace:\s*"([^"]*)"[^}]*\})?\s*\)/g;
/** `t("key")` or `tSomething("key")` with no second argument. */
const BARE_CALL = /(?<![\w.])(t(?:[A-Z]\w*)?)\(\s*"([\w.]+)"\s*,?\s*\)/g;

describe("templated messages", () => {
  it("are never formatted without their values", () => {
    const keys = templatedKeys();
    const found: string[] = [];
    for (const app of ["customer", "vendor", "admin"]) {
      for (const file of sources(join(REPO, "apps", app))) {
        const source = readFileSync(file, "utf8");
        const declared = [...source.matchAll(DECLARATION)];
        for (const call of source.matchAll(BARE_CALL)) {
          const [, name, key] = call;
          const declaration = declared
            .filter((match) => match[1] === name && match.index < call.index)
            .at(-1);
          const namespace = declaration?.[2] ?? declaration?.[3];
          // Without a literal namespace, flag only if every message the key could be is a template.
          const candidates = declaration
            ? [namespace ? `${namespace}.${key}` : key!]
            : [...keys.keys()].filter((known) => known === key || known.endsWith(`.${key}`));
          if (candidates.length > 0 && candidates.every((candidate) => keys.get(candidate))) {
            const line = source.slice(0, call.index).split("\n").length;
            found.push(`${relative(REPO, file)}:${line} ${key}`);
          }
        }
      }
    }
    expect(found).toEqual([]);
  });
});
