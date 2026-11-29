import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

type Tree = { [key: string]: string | Tree };

type Catalog = "admin" | "common" | "notifications" | "services";

const ADMIN_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SKIP_DIR = new Set(["node_modules", ".next", "__snapshots__"]);

function walkSourceFiles(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (SKIP_DIR.has(name)) continue;
    const stat = statSync(full);
    if (stat.isDirectory()) walkSourceFiles(full, out);
    else if (/\.tsx?$/.test(name) && !/\.(test|spec)\.tsx?$/.test(name)) out.push(full);
  }
  return out;
}

function stripComments(src: string): string {
  return src
    .replace(/\{\/\*[\s\S]*?\*\/\}/g, " ")
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/(^|[^:])\/\/[^\n]*/g, "$1 ");
}

function isTree(value: unknown): value is Tree {
  return typeof value === "object" && value !== null;
}

function getNode(tree: Tree, path: string): unknown {
  let node: unknown = tree;
  for (const part of path.split(".")) {
    if (!part) continue;
    if (!isTree(node) || !Object.hasOwn(node, part)) return undefined;
    node = node[part];
  }
  return node;
}

function hasLeaf(tree: Tree, path: string): boolean {
  const node = getNode(tree, path);
  return typeof node === "string";
}

function leavesUnder(node: Tree, prefix = ""): string[] {
  const out: string[] = [];
  for (const [key, value] of Object.entries(node)) {
    const here = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") out.push(here);
    else if (isTree(value)) out.push(...leavesUnder(value, here));
  }
  return out;
}

function leafChildren(tree: Tree, path: string): string[] {
  const node = getNode(tree, path);
  if (!isTree(node)) return [];
  return leavesUnder(node);
}

export type MessageRef = { catalog: Catalog; path: string };

export function parseMessageRef(namespace: string, key: string): MessageRef {
  if (namespace === "common" || namespace.startsWith("common.")) {
    const rest = namespace === "common" ? key : `${namespace.slice("common.".length)}.${key}`;
    return { catalog: "common", path: rest.replace(/^\.+/, "") };
  }
  if (namespace.startsWith("notifications")) {
    const rest =
      namespace === "notifications"
        ? key
        : `${namespace.slice("notifications.".length)}.${key}`.replace(/^\.+/, "");
    return { catalog: "notifications", path: rest };
  }
  if (namespace.startsWith("services")) {
    const rest =
      namespace === "services"
        ? key
        : `${namespace.slice("services.".length)}.${key}`.replace(/^\.+/, "");
    return { catalog: "services", path: rest };
  }
  const rest = namespace === "admin" ? key : `${namespace.replace(/^admin\./, "")}.${key}`;
  return { catalog: "admin", path: rest.replace(/^\.+/, "") };
}

function collectTranslatorBindings(source: string): Map<string, string> {
  const bindings = new Map<string, string>();
  const patterns = [
    /const\s+(\w+)\s*=\s*(?:await\s+)?getAdminTranslator\(\s*[^,]+,\s*["']([^"']+)["']\s*\)/g,
    /const\s+(\w+)\s*=\s*(?:await\s+)?useTranslations\(\s*["']([^"']+)["']\s*\)/g,
    /const\s+(\w+)\s*=\s*(?:await\s+)?getTranslations\(\s*["']([^"']+)["']\s*\)/g,
  ];
  for (const re of patterns) {
    for (const match of source.matchAll(re)) bindings.set(match[1] as string, match[2] as string);
  }
  return bindings;
}

function expandTemplate(
  namespace: string,
  template: string,
  adminEn: Tree,
  out: Set<MessageRef>,
): void {
  if (!template.includes("${")) {
    out.add(parseMessageRef(namespace, template));
    return;
  }
  const parts = template.split(/\$\{[^}]+\}/);
  const head = parts[0]?.replace(/\.$/, "") ?? "";
  const tail = parts[1] ?? "";

  if (parts.length === 2 && tail === "") {
    const ref = parseMessageRef(namespace, head);
    if (ref.catalog !== "admin") return;
    for (const child of leafChildren(adminEn, ref.path)) {
      out.add({ catalog: "admin", path: `${ref.path}.${child}` });
    }
    return;
  }

  if (parts.length === 2 && head && tail.startsWith(".")) {
    const suffix = tail.slice(1);
    const ref = parseMessageRef(namespace, head);
    if (ref.catalog !== "admin") return;
    const branch = getNode(adminEn, ref.path);
    if (!isTree(branch)) return;
    for (const child of Object.keys(branch)) {
      out.add({ catalog: "admin", path: `${ref.path}.${child}.${suffix}` });
    }
    return;
  }
}

function recordLiteralObjectValues(
  source: string,
  objectName: string,
  namespace: string,
  prefix: string,
  out: Set<MessageRef>,
): void {
  const re = new RegExp(`const\\s+${objectName}[\\s\\S]*?=\\s*\\{([\\s\\S]*?)\\n\\}`, "m");
  const match = re.exec(source);
  const objectBody = match?.[1];
  if (!objectBody) return;
  for (const value of objectBody.matchAll(/:\s*["']([^"']+)["']/g)) {
    out.add(parseMessageRef(namespace, `${prefix}.${value[1] as string}`));
  }
}

function collectMetadataKeys(source: string, out: Set<MessageRef>): void {
  for (const match of source.matchAll(/adminNavPageMetadata\(\s*[^,]+,\s*["']([^"']+)["']\s*\)/g)) {
    out.add({ catalog: "admin", path: `nav.${match[1] as string}` });
  }
  for (const match of source.matchAll(
    /adminSectionPageMetadata\(\s*[^,]+,\s*["']([^"']+)["'](?:,\s*["']([^"']+)["'])?\s*\)/g,
  )) {
    const ns = match[1] as string;
    const titleKey = (match[2] as string | undefined) ?? "title";
    out.add(parseMessageRef(ns, titleKey));
  }
}

function collectConfigShellKeys(source: string, relFile: string, out: Set<MessageRef>): void {
  if (!relFile.includes("/config/")) return;
  for (const match of source.matchAll(/\btitleKey="([^"]+)"/g)) {
    out.add(parseMessageRef("admin.config", match[1] as string));
  }
  for (const match of source.matchAll(/\bsubtitleKey="([^"]+)"/g)) {
    out.add(parseMessageRef("admin.config", match[1] as string));
  }
}

function collectKeysFromFile(file: string, adminEn: Tree): Set<MessageRef> {
  const source = stripComments(readFileSync(file, "utf8"));
  const relFile = relative(ADMIN_ROOT, file).replace(/\\/g, "/");
  const keys = new Set<MessageRef>();
  const bindings = collectTranslatorBindings(source);

  collectMetadataKeys(source, keys);
  collectConfigShellKeys(source, relFile, keys);

  if (relFile.endsWith("ConfigPageShell.tsx")) {
    for (const tab of source.matchAll(/\{\s*slug:\s*"[^"]+",\s*key:\s*"([^"]+)"\s*\}/g)) {
      keys.add(parseMessageRef("admin.config", `nav.${tab[1] as string}`));
    }
  }

  for (const [varName, namespace] of bindings) {
    const callRe = new RegExp(
      `\\b${varName}\\s*(?:\\.(?:rich|markup|raw|has))?\\s*\\(\\s*(["'\`])([^"'\`]*?)\\1`,
      "g",
    );
    for (const match of source.matchAll(callRe)) {
      const raw = (match[2] as string).trim();
      if (!raw || raw.includes("\n")) continue;
      if (raw.includes("${")) {
        expandTemplate(namespace, raw, adminEn, keys);
        if (raw.includes("DOOR_ERROR_KEYS")) {
          recordLiteralObjectValues(
            source,
            "DOOR_ERROR_KEYS",
            namespace,
            "doorPayment.errors",
            keys,
          );
        }
      } else {
        keys.add(parseMessageRef(namespace, raw));
      }
    }
  }

  return keys;
}

function refKey(ref: MessageRef): string {
  return `${ref.catalog}:${ref.path}`;
}

export function collectAdminUsedKeys(adminEn: Tree): { keys: Set<MessageRef>; files: number } {
  const files = [
    ...walkSourceFiles(join(ADMIN_ROOT, "app")),
    ...walkSourceFiles(join(ADMIN_ROOT, "lib")),
  ];
  const keys = new Set<MessageRef>();
  const seen = new Set<string>();
  for (const file of files) {
    for (const ref of collectKeysFromFile(file, adminEn)) {
      const id = refKey(ref);
      if (seen.has(id)) continue;
      seen.add(id);
      keys.add(ref);
    }
  }
  return { keys, files: files.length };
}

export function loadCatalog(messagesRoot: string, catalog: Catalog, locale: string): Tree {
  const raw = readFileSync(join(messagesRoot, locale, `${catalog}.json`), "utf8");
  return JSON.parse(raw) as Tree;
}

export function findMissingRefs(
  used: Iterable<MessageRef>,
  locale: string,
  messagesRoot: string,
): string[] {
  const catalogs: Record<Catalog, Tree> = {
    admin: loadCatalog(messagesRoot, "admin", locale),
    common: loadCatalog(messagesRoot, "common", locale),
    notifications: loadCatalog(messagesRoot, "notifications", locale),
    services: loadCatalog(messagesRoot, "services", locale),
  };
  const missing: string[] = [];
  for (const ref of used) {
    if (!hasLeaf(catalogs[ref.catalog], ref.path)) {
      missing.push(`${locale}: ${ref.catalog}.${ref.path}`);
    }
  }
  return missing.sort();
}

export function auditAdminI18n(messagesRoot: string): {
  used: Set<MessageRef>;
  missingEn: string[];
  missingFr: string[];
  missingZh: string[];
  filesScanned: number;
} {
  const enAdmin = loadCatalog(messagesRoot, "admin", "en");
  const { keys, files } = collectAdminUsedKeys(enAdmin);
  return {
    used: keys,
    missingEn: findMissingRefs(keys, "en", messagesRoot),
    missingFr: findMissingRefs(keys, "fr", messagesRoot),
    missingZh: findMissingRefs(keys, "zh", messagesRoot),
    filesScanned: files,
  };
}

/** @deprecated Use MessageRef — kept for unit tests. */
export function adminKeyToJsonPath(fullKey: string): string {
  return fullKey.startsWith("admin.") ? fullKey.slice("admin.".length) : fullKey;
}
