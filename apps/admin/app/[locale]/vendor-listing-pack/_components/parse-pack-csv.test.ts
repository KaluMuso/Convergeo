import { describe, expect, it } from "vitest";

import { PACK_MAX_CSV_ROWS, augmentPackTemplateCsv, parsePackCsvText } from "./parse-pack-csv";

const HEADER = "sku,title,price_ngwee,stock_mode,condition,photo_public_ids";

describe("parsePackCsvText", () => {
  it("parses rows with optional photo_public_ids", () => {
    const csv = `${HEADER}\nA-1,Thing,1000,tracked,new,staging/a;staging/b`;
    const result = parsePackCsvText(csv);
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.rows).toHaveLength(1);
      expect(result.rows[0]?.photo_public_ids).toBe("staging/a;staging/b");
    }
  });

  it("rejects packs over the row limit", () => {
    const lines = [HEADER];
    for (let index = 0; index <= PACK_MAX_CSV_ROWS; index += 1) {
      lines.push(`S${index},Item,1000,tracked,new,`);
    }
    const result = parsePackCsvText(lines.join("\n"));
    expect(result).toEqual({ ok: false, errorKey: "rowLimit" });
  });
});

describe("augmentPackTemplateCsv", () => {
  it("appends photo_public_ids when missing", () => {
    expect(augmentPackTemplateCsv("sku,title\na,b")).toBe("sku,title,photo_public_ids\na,b");
  });
});
