import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

type Tree = { [key: string]: string | Tree };

type Catalog = "admin" | "common" | "notifications" | "services";

/** Vacuous-pass guard: a broken extractor should not yield ~0 keys. */
export const MIN_ADMIN_I18N_KEYS = 2_000;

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
  let out = "";
  let i = 0;
  const n = src.length;
  while (i < n) {
    const ch = src[i] as string;
    if (ch === '"' || ch === "'" || ch === "`") {
      const quote = ch;
      out += ch;
      i += 1;
      while (i < n) {
        const c = src[i] as string;
        if (c === "\\") {
          out += c;
          i += 1;
          if (i < n) {
            out += src[i] as string;
            i += 1;
          }
          continue;
        }
        out += c;
        if (c === quote) {
          i += 1;
          break;
        }
        i += 1;
      }
      continue;
    }
    if (ch === "/" && src[i + 1] === "*") {
      i += 2;
      while (i < n && !(src[i] === "*" && src[i + 1] === "/")) i += 1;
      i += 2;
      out += " ";
      continue;
    }
    if (ch === "/" && src[i + 1] === "/") {
      while (i < n && src[i] !== "\n") i += 1;
      out += " ";
      continue;
    }
    if (ch === "{" && src[i + 1] === "/" && src[i + 2] === "*") {
      i += 3;
      while (i < n && !(src[i] === "*" && src[i + 1] === "/")) i += 1;
      i += 2;
      if (src[i] === "}") i += 1;
      out += " ";
      continue;
    }
    out += ch;
    i += 1;
  }
  return out;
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
  const adminPrefix = namespace.replace(/^admin\./, "");
  const rest = namespace === "admin" ? key : key ? `${adminPrefix}.${key}` : adminPrefix;
  return { catalog: "admin", path: rest.replace(/^\.+|\.+$/g, "") };
}

type TranslatorBinding = { index: number; varName: string; namespace: string };

function collectTranslatorBindings(source: string): TranslatorBinding[] {
  const bindings: TranslatorBinding[] = [];
  const patterns = [
    /const\s+(\w+)\s*=\s*(?:await\s+)?getAdminTranslator\(\s*[^,]+,\s*["']([^"']+)["']\s*\)/g,
    /const\s+(\w+)\s*=\s*(?:await\s+)?useTranslations\(\s*["']([^"']+)["']\s*\)/g,
    /const\s+(\w+)\s*=\s*(?:await\s+)?getTranslations\(\s*["']([^"']+)["']\s*\)/g,
  ];
  for (const re of patterns) {
    for (const match of source.matchAll(re)) {
      const index = match.index;
      if (index === undefined) continue;
      bindings.push({ index, varName: match[1] as string, namespace: match[2] as string });
    }
  }
  bindings.sort((a, b) => a.index - b.index);
  return bindings;
}

function namespaceAt(
  bindings: TranslatorBinding[],
  varName: string,
  callIndex: number,
): string | undefined {
  let ns: string | undefined;
  for (const binding of bindings) {
    if (binding.index > callIndex) break;
    if (binding.varName === varName) ns = binding.namespace;
  }
  return ns;
}

type LocaleCatalogs = { admin: Tree; services: Tree };

function catalogTree(catalogs: LocaleCatalogs, catalog: Catalog): Tree | undefined {
  if (catalog === "admin") return catalogs.admin;
  if (catalog === "services") return catalogs.services;
  return undefined;
}

function addResolvedLeaf(ref: MessageRef, catalogs: LocaleCatalogs, out: Set<MessageRef>): void {
  const tree = catalogTree(catalogs, ref.catalog);
  if (tree && hasLeaf(tree, ref.path)) out.add(ref);
}

function expandTemplate(
  namespace: string,
  template: string,
  catalogs: LocaleCatalogs,
  out: Set<MessageRef>,
): boolean {
  if (!template.includes("${")) {
    addResolvedLeaf(parseMessageRef(namespace, template), catalogs, out);
    return true;
  }

  const segments = template.match(/([^$]+|\$\{[^}]+\})/g);
  const matchAffix = (prefix: string, suffix: string): boolean => {
    const ref = parseMessageRef(namespace, "");
    const tree = catalogTree(catalogs, ref.catalog);
    if (!tree) return false;
    const basePath = ref.path;
    const branch = basePath ? getNode(tree, basePath) : tree;
    if (!isTree(branch)) return false;
    let matched = false;
    for (const leaf of leavesUnder(branch, basePath)) {
      const relative = basePath ? leaf.slice(basePath.length + 1) : leaf;
      if (relative.startsWith(prefix) && (suffix === "" || relative.endsWith(suffix))) {
        addResolvedLeaf({ catalog: ref.catalog, path: leaf }, catalogs, out);
        matched = true;
      }
    }
    return matched;
  };

  if (segments?.length === 3 && segments[1]?.startsWith("${")) {
    if (matchAffix(segments[0] as string, segments[2] as string)) return true;
  }
  if (segments?.length === 2 && segments[1]?.startsWith("${")) {
    if (matchAffix(segments[0] as string, "")) return true;
  }

  const parts = template.split(/\$\{[^}]+\}/);
  const head = parts[0]?.replace(/\.$/, "") ?? "";
  const tail = parts[1] ?? "";

  if (parts.length === 3 && head === "vendorPlans" && parts[1] === "." && parts[2] === "") {
    const ref = parseMessageRef(namespace, "vendorPlans");
    const tree = catalogTree(catalogs, ref.catalog);
    if (!tree) return false;
    const branch = getNode(tree, ref.path);
    if (!isTree(branch)) return false;
    for (const leaf of leavesUnder(branch, ref.path)) {
      addResolvedLeaf({ catalog: ref.catalog, path: leaf }, catalogs, out);
    }
    return true;
  }

  if (parts.length >= 3 && parts.slice(1).every((part) => part === "")) {
    const ref = parseMessageRef(namespace, head);
    const tree = catalogTree(catalogs, ref.catalog);
    if (!tree) return false;
    const parentDot = ref.path.lastIndexOf(".");
    if (parentDot > 0) {
      const parentPath = ref.path.slice(0, parentDot);
      const prefix = ref.path.slice(parentDot + 1);
      const parent = getNode(tree, parentPath);
      if (isTree(parent)) {
        let matched = false;
        for (const key of Object.keys(parent)) {
          if (key.startsWith(prefix) && key.length > prefix.length) {
            addResolvedLeaf({ catalog: ref.catalog, path: `${parentPath}.${key}` }, catalogs, out);
            matched = true;
          }
        }
        if (matched) return true;
      }
    }
  }

  if (parts.length === 2 && tail === "") {
    const ref = parseMessageRef(namespace, head);
    const tree = catalogTree(catalogs, ref.catalog);
    if (!tree) return false;
    const leaves = leafChildren(tree, ref.path);
    for (const child of leaves) {
      addResolvedLeaf({ catalog: ref.catalog, path: `${ref.path}.${child}` }, catalogs, out);
    }
    return leaves.length > 0;
  }

  if (parts.length === 2 && head === "" && tail.startsWith(".")) {
    const suffix = tail.slice(1);
    const ref = parseMessageRef(namespace, "");
    const tree = catalogTree(catalogs, ref.catalog);
    if (!tree) return false;
    const branch = getNode(tree, ref.path);
    if (!isTree(branch)) return false;
    for (const child of Object.keys(branch)) {
      if (!isTree(branch[child])) continue;
      addResolvedLeaf(
        { catalog: ref.catalog, path: `${ref.path}.${child}.${suffix}` },
        catalogs,
        out,
      );
    }
    return true;
  }

  if (parts.length === 2 && head && tail.startsWith(".")) {
    const suffix = tail.slice(1);
    const ref = parseMessageRef(namespace, head);
    const tree = catalogTree(catalogs, ref.catalog);
    if (!tree) return false;
    const branch = getNode(tree, ref.path);
    if (!isTree(branch)) return false;
    for (const child of Object.keys(branch)) {
      if (!isTree(branch[child])) continue;
      addResolvedLeaf(
        { catalog: ref.catalog, path: `${ref.path}.${child}.${suffix}` },
        catalogs,
        out,
      );
    }
    return true;
  }

  if (parts.length === 2 && head && tail && !tail.startsWith(".")) {
    const ref = parseMessageRef(namespace, head);
    const tree = catalogTree(catalogs, ref.catalog);
    if (!tree) return false;
    const branch = getNode(tree, ref.path);
    if (isTree(branch)) {
      for (const key of Object.keys(branch)) {
        if (key.endsWith(tail)) {
          addResolvedLeaf({ catalog: ref.catalog, path: `${ref.path}.${key}` }, catalogs, out);
        }
      }
      return true;
    }
    const parentDot = head.lastIndexOf(".");
    if (parentDot > 0) {
      const parentKey = head.slice(0, parentDot);
      const leafPrefix = head.slice(parentDot + 1);
      const parentRef = parseMessageRef(namespace, parentKey);
      const parent = getNode(tree, parentRef.path);
      if (isTree(parent)) {
        let matched = false;
        for (const key of Object.keys(parent)) {
          if (key.startsWith(leafPrefix) && key.endsWith(tail)) {
            addResolvedLeaf(
              { catalog: ref.catalog, path: `${parentRef.path}.${key}` },
              catalogs,
              out,
            );
            matched = true;
          }
        }
        if (matched) return true;
      }
    }
    return false;
  }

  return false;
}

function skipQuotedSegment(source: string, start: number): number {
  const quote = source[start];
  let i = start + 1;
  while (i < source.length) {
    if (source[i] === "\\") {
      i += 2;
      continue;
    }
    if (source[i] === quote) return i + 1;
    i += 1;
  }
  return source.length;
}

function extractConstObjectBody(source: string, objectName: string): string | undefined {
  const decl = new RegExp(`\\bconst\\s+${objectName}\\b`);
  const match = decl.exec(source);
  if (!match) return undefined;
  const braceStart = source.indexOf("{", match.index);
  if (braceStart < 0) return undefined;
  let depth = 0;
  let i = braceStart;
  while (i < source.length) {
    const c = source[i] as string;
    if (c === '"' || c === "'" || c === "`") {
      i = skipQuotedSegment(source, i);
      continue;
    }
    if (c === "{") depth += 1;
    else if (c === "}") {
      depth -= 1;
      if (depth === 0) return source.slice(braceStart + 1, i);
    }
    i += 1;
  }
  return undefined;
}

function recordLiteralObjectValues(
  source: string,
  objectName: string,
  namespace: string,
  prefix: string,
  out: Set<MessageRef>,
): void {
  const objectBody = extractConstObjectBody(source, objectName);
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

function collectKeysFromFile(
  file: string,
  catalogs: LocaleCatalogs,
): { keys: Set<MessageRef>; unsupportedTemplates: string[] } {
  const source = stripComments(readFileSync(file, "utf8"));
  const relFile = relative(ADMIN_ROOT, file).replace(/\\/g, "/");
  const keys = new Set<MessageRef>();
  const unsupportedTemplates: string[] = [];
  const bindings = collectTranslatorBindings(source);

  collectMetadataKeys(source, keys);
  collectConfigShellKeys(source, relFile, keys);

  if (relFile.endsWith("ConfigPageShell.tsx")) {
    for (const tab of source.matchAll(/\{\s*slug:\s*"[^"]+",\s*key:\s*"([^"]+)"\s*\}/g)) {
      keys.add(parseMessageRef("admin.config", `nav.${tab[1] as string}`));
    }
  }

  const varNames = [...new Set(bindings.map((b) => b.varName))];
  for (const varName of varNames) {
    const callRe = new RegExp(
      `\\b${varName}\\s*(?:\\.(?:rich|markup|raw|has))?\\s*\\(\\s*(["'\`])([^"'\`]*?)\\1`,
      "g",
    );
    for (const match of source.matchAll(callRe)) {
      const callIndex = match.index;
      if (callIndex === undefined) continue;
      const namespace = namespaceAt(bindings, varName, callIndex);
      if (!namespace) continue;
      const raw = (match[2] as string).trim();
      if (!raw || raw.includes("\n")) continue;
      if (raw.includes("${")) {
        const expanded = expandTemplate(namespace, raw, catalogs, keys);
        if (!expanded) {
          unsupportedTemplates.push(`${relFile}: ${namespace} → ${raw}`);
        } else if (raw.includes("DOOR_ERROR_KEYS")) {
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

  return { keys, unsupportedTemplates };
}

function refKey(ref: MessageRef): string {
  return `${ref.catalog}:${ref.path}`;
}

export function collectAdminUsedKeys(catalogs: LocaleCatalogs): {
  keys: Set<MessageRef>;
  files: number;
  unsupportedTemplates: string[];
} {
  const files = [
    ...walkSourceFiles(join(ADMIN_ROOT, "app")),
    ...walkSourceFiles(join(ADMIN_ROOT, "lib")),
  ];
  const keys = new Set<MessageRef>();
  const seen = new Set<string>();
  const unsupportedTemplates: string[] = [];
  for (const file of files) {
    const collected = collectKeysFromFile(file, catalogs);
    unsupportedTemplates.push(...collected.unsupportedTemplates);
    for (const ref of collected.keys) {
      const id = refKey(ref);
      if (seen.has(id)) continue;
      seen.add(id);
      keys.add(ref);
    }
  }
  return { keys, files: files.length, unsupportedTemplates };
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
  unsupportedTemplates: string[];
} {
  const catalogs: LocaleCatalogs = {
    admin: loadCatalog(messagesRoot, "admin", "en"),
    services: loadCatalog(messagesRoot, "services", "en"),
  };
  const { keys, files, unsupportedTemplates } = collectAdminUsedKeys(catalogs);
  return {
    used: keys,
    missingEn: findMissingRefs(keys, "en", messagesRoot),
    missingFr: findMissingRefs(keys, "fr", messagesRoot),
    missingZh: findMissingRefs(keys, "zh", messagesRoot),
    filesScanned: files,
    unsupportedTemplates,
  };
}

/** @deprecated Use MessageRef — kept for unit tests. */
export function adminKeyToJsonPath(fullKey: string): string {
  return fullKey.startsWith("admin.") ? fullKey.slice("admin.".length) : fullKey;
}
