type Messages = { [key: string]: string | Messages };

/** Marks bem/nya JSON values that are English passthrough pending native review (#1382). */
export const ENGLISH_PLACEHOLDER_PREFIX = "⚠ ";

export function isEnglishPlaceholder(value: string): boolean {
  return value.startsWith(ENGLISH_PLACEHOLDER_PREFIX);
}

export function stripEnglishPlaceholderPrefix(value: string): string {
  return isEnglishPlaceholder(value) ? value.slice(ENGLISH_PLACEHOLDER_PREFIX.length) : value;
}

/**
 * Remove placeholder prefixes from a nested message tree (post–expandDottedKeys shape).
 * Optional `onPlaceholderKey` receives dotted keys relative to the namespace root.
 */
export function stripEnglishPlaceholdersInTree(
  messages: Messages,
  onPlaceholderKey?: (dottedKey: string) => void,
  keyPrefix = "",
): Messages {
  const out: Messages = {};

  for (const [key, value] of Object.entries(messages)) {
    const dotted = keyPrefix ? `${keyPrefix}.${key}` : key;
    if (typeof value === "string") {
      if (isEnglishPlaceholder(value)) {
        onPlaceholderKey?.(dotted);
        out[key] = stripEnglishPlaceholderPrefix(value);
      } else {
        out[key] = value;
      }
    } else {
      out[key] = stripEnglishPlaceholdersInTree(value, onPlaceholderKey, dotted);
    }
  }

  return out;
}

export type EnglishPlaceholderSidecar = {
  bem: string[];
  nya: string[];
};
