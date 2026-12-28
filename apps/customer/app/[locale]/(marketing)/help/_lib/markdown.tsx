import type { ReactNode } from "react";

/**
 * Minimal, dependency-free Markdown renderer for founder-editable Help articles.
 * Builds React elements directly (never dangerouslySetInnerHTML) so article content
 * cannot inject markup. Supports the subset used by Help content: headings, ordered
 * and unordered lists, blockquotes, fenced code, paragraphs, and inline bold / italic
 * / code / links.
 */

type Block =
  | { kind: "heading"; level: 2 | 3 | 4; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "ol"; items: string[] }
  | { kind: "quote"; text: string }
  | { kind: "code"; text: string }
  | { kind: "p"; text: string };

const HEADING = /^(#{1,6})\s+(.*)$/;
const UL_ITEM = /^[-*]\s+(.*)$/;
const OL_ITEM = /^\d+\.\s+(.*)$/;
const QUOTE = /^>\s?(.*)$/;
const FENCE = /^```/;

/** Return the captured item text for `re` against `line`, or null if it does not match. */
function matchItem(re: RegExp, line: string): string | null {
  const match = re.exec(line);
  return match ? (match[1] ?? "").trim() : null;
}

export function parseBlocks(markdown: string): Block[] {
  const lines = markdown.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let paragraph: string[] = [];

  const flushParagraph = (): void => {
    if (paragraph.length > 0) {
      blocks.push({ kind: "p", text: paragraph.join(" ").trim() });
      paragraph = [];
    }
  };

  const collectItems = (
    re: RegExp,
    startIndex: number,
    first: string,
  ): { items: string[]; end: number } => {
    const items = [first];
    let index = startIndex;
    while (index + 1 < lines.length) {
      const rawNext = lines[index + 1] ?? "";
      const next = matchItem(re, rawNext.trim());
      if (next === null) {
        // An indented, non-empty line continues the previous item (wrapped list text),
        // so inline markers like **bold** that span the wrap still render.
        if (/^\s+\S/.test(rawNext) && re !== QUOTE) {
          items[items.length - 1] = `${items[items.length - 1] ?? ""} ${rawNext.trim()}`;
          index += 1;
          continue;
        }
        break;
      }
      items.push(next);
      index += 1;
    }
    return { items, end: index };
  };

  for (let i = 0; i < lines.length; i += 1) {
    const trimmed = (lines[i] ?? "").trim();

    if (FENCE.test(trimmed)) {
      flushParagraph();
      const code: string[] = [];
      i += 1;
      while (i < lines.length && !FENCE.test((lines[i] ?? "").trim())) {
        code.push(lines[i] ?? "");
        i += 1;
      }
      blocks.push({ kind: "code", text: code.join("\n") });
      continue;
    }

    if (trimmed.length === 0) {
      flushParagraph();
      continue;
    }

    const heading = HEADING.exec(trimmed);
    if (heading) {
      flushParagraph();
      const level = Math.min(4, Math.max(2, (heading[1] ?? "").length)) as 2 | 3 | 4;
      blocks.push({ kind: "heading", level, text: (heading[2] ?? "").trim() });
      continue;
    }

    const ulText = matchItem(UL_ITEM, trimmed);
    if (ulText !== null) {
      flushParagraph();
      const { items, end } = collectItems(UL_ITEM, i, ulText);
      i = end;
      blocks.push({ kind: "ul", items });
      continue;
    }

    const olText = matchItem(OL_ITEM, trimmed);
    if (olText !== null) {
      flushParagraph();
      const { items, end } = collectItems(OL_ITEM, i, olText);
      i = end;
      blocks.push({ kind: "ol", items });
      continue;
    }

    const quoteText = matchItem(QUOTE, trimmed);
    if (quoteText !== null) {
      flushParagraph();
      const { items, end } = collectItems(QUOTE, i, quoteText);
      i = end;
      blocks.push({ kind: "quote", text: items.join(" ") });
      continue;
    }

    paragraph.push(trimmed);
  }

  flushParagraph();
  return blocks;
}

const LINK_PREFIX = /^\[([^\]]+)\]\(([^)]+)\)/;

/** WCAG 2.5.5: help article inline links need a 44px-tall tap target without overlapping neighbours. */
export const HELP_MARKDOWN_LINK_CLASS =
  "inline-flex min-h-11 items-center rounded-sm text-primary underline underline-offset-2 hover:underline focus-visible:shadow-focusRing focus-visible:outline-none";

function indexOfItalicDelimiter(text: string, from: number): number {
  for (let index = from; index < text.length; index += 1) {
    if (text[index] !== "*") {
      continue;
    }
    if (text.startsWith("**", index)) {
      index += 1;
      continue;
    }
    return index;
  }
  return -1;
}

function indexOfInlineMarkup(text: string, from: number): number {
  for (let index = from; index < text.length; index += 1) {
    const ch = text[index];
    if (ch === "`" || ch === "[" || ch === "*") {
      return index;
    }
  }
  return text.length;
}

function renderNonBoldInline(text: string, keyStart = 0): { nodes: ReactNode[]; nextKey: number } {
  const nodes: ReactNode[] = [];
  let index = 0;
  let key = keyStart;

  while (index < text.length) {
    const at = text.slice(index);

    if (text[index] === "`") {
      const close = text.indexOf("`", index + 1);
      if (close !== -1) {
        nodes.push(
          <code key={key} className="rounded bg-bg-2 px-1 py-0.5 font-mono text-sm">
            {text.slice(index + 1, close)}
          </code>,
        );
        key += 1;
        index = close + 1;
        continue;
      }
    }

    if (text[index] === "[") {
      const linkMatch = LINK_PREFIX.exec(at);
      if (linkMatch) {
        nodes.push(
          <a
            key={key}
            className={HELP_MARKDOWN_LINK_CLASS}
            href={linkMatch[2] ?? "#"}
            rel="noopener noreferrer"
          >
            {linkMatch[1] ?? ""}
          </a>,
        );
        key += 1;
        index += linkMatch[0].length;
        continue;
      }
    }

    if (text[index] === "*" && !at.startsWith("**")) {
      const close = indexOfItalicDelimiter(text, index + 1);
      if (close !== -1) {
        nodes.push(<em key={key}>{text.slice(index + 1, close)}</em>);
        key += 1;
        index = close + 1;
        continue;
      }
    }

    const next = indexOfInlineMarkup(text, index + 1);
    nodes.push(text.slice(index, next));
    index = next;
  }

  return { nodes, nextKey: key };
}

export function renderInline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let key = 0;
  let index = 0;
  let inBold = false;
  let chunk = "";

  const flush = (): void => {
    if (chunk.length === 0) {
      return;
    }
    const rendered = renderNonBoldInline(chunk, key);
    key = rendered.nextKey;
    if (inBold) {
      nodes.push(<strong key={key}>{rendered.nodes}</strong>);
      key += 1;
    } else {
      nodes.push(...rendered.nodes);
    }
    chunk = "";
  };

  while (index < text.length) {
    if (text.startsWith("**", index)) {
      flush();
      inBold = !inBold;
      index += 2;
      continue;
    }
    chunk += text[index];
    index += 1;
  }

  flush();
  return nodes;
}

export function Markdown({ content }: { content: string }): ReactNode {
  const blocks = parseBlocks(content);

  return (
    <div className="space-y-4 text-body leading-relaxed text-text">
      {blocks.map((block, index) => {
        const key = `${block.kind}-${index}`;
        switch (block.kind) {
          case "heading": {
            if (block.level === 2) {
              return (
                <h2 key={key} className="font-display text-h2 text-display-ink">
                  {renderInline(block.text)}
                </h2>
              );
            }
            if (block.level === 3) {
              return (
                <h3 key={key} className="font-display text-h3 text-display-ink">
                  {renderInline(block.text)}
                </h3>
              );
            }
            return (
              <h4 key={key} className="font-body text-lg font-semibold text-text">
                {renderInline(block.text)}
              </h4>
            );
          }
          case "ul":
            return (
              <ul key={key} className="list-disc space-y-2 ps-5">
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex}>{renderInline(item)}</li>
                ))}
              </ul>
            );
          case "ol":
            return (
              <ol key={key} className="list-decimal space-y-2 ps-5">
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex}>{renderInline(item)}</li>
                ))}
              </ol>
            );
          case "quote":
            return (
              <blockquote
                key={key}
                className="border-s-4 border-primary/40 bg-bg-2 px-4 py-2 text-text-2"
              >
                {renderInline(block.text)}
              </blockquote>
            );
          case "code":
            return (
              <pre
                key={key}
                className="overflow-x-auto rounded-lg bg-bg-2 p-4 font-mono text-sm text-text"
              >
                <code>{block.text}</code>
              </pre>
            );
          default:
            return (
              <p key={key} className="text-body">
                {renderInline(block.text)}
              </p>
            );
        }
      })}
    </div>
  );
}
