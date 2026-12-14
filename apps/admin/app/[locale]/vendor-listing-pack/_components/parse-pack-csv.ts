/** Client-side CSV parse for the admin listing pack (rows POSTed as JSON). */

export const PACK_MAX_CSV_ROWS = 500;

const REQUIRED_COLUMNS = new Set(["sku", "title", "price_ngwee", "stock_mode", "condition"]);

export type ParsePackCsvResult =
  | { ok: true; rows: Record<string, string>[] }
  | {
      ok: false;
      errorKey: "emptyCsv" | "missingHeaders" | "duplicateHeaders" | "rowLimit" | "parseFailed";
    };

/** RFC 4180-ish row parse (handles quoted fields with commas). */
function parseCsvLine(line: string): string[] {
  const fields: string[] = [];
  let current = "";
  let inQuotes = false;
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (inQuotes) {
      if (char === '"') {
        const next = line[index + 1];
        if (next === '"') {
          current += '"';
          index += 1;
        } else {
          inQuotes = false;
        }
      } else {
        current += char;
      }
      continue;
    }
    if (char === '"') {
      inQuotes = true;
    } else if (char === ",") {
      fields.push(current);
      current = "";
    } else {
      current += char;
    }
  }
  fields.push(current);
  return fields;
}

function splitCsvRecords(text: string): string[] {
  const records: string[] = [];
  let current = "";
  let inQuotes = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (char === '"') {
      inQuotes = !inQuotes;
      current += char;
      continue;
    }
    if (!inQuotes && (char === "\n" || char === "\r")) {
      if (char === "\r" && text[index + 1] === "\n") {
        index += 1;
      }
      if (current.trim().length > 0) {
        records.push(current);
      }
      current = "";
      continue;
    }
    current += char;
  }
  if (current.trim().length > 0) {
    records.push(current);
  }
  return records;
}

export function parsePackCsvText(csvText: string): ParsePackCsvResult {
  const trimmed = csvText.trim();
  if (!trimmed) {
    return { ok: false, errorKey: "emptyCsv" };
  }

  const records = splitCsvRecords(trimmed);
  if (records.length === 0) {
    return { ok: false, errorKey: "emptyCsv" };
  }

  const headerFields = parseCsvLine(records[0] ?? "").map((cell) => cell.trim());
  if (headerFields.length === 0 || headerFields.every((cell) => !cell)) {
    return { ok: false, errorKey: "missingHeaders" };
  }
  if (new Set(headerFields).size !== headerFields.length) {
    return { ok: false, errorKey: "duplicateHeaders" };
  }

  for (const column of REQUIRED_COLUMNS) {
    if (!headerFields.includes(column)) {
      return { ok: false, errorKey: "missingHeaders" };
    }
  }

  const rows: Record<string, string>[] = [];
  for (let recordIndex = 1; recordIndex < records.length; recordIndex += 1) {
    const dataRowIndex = recordIndex;
    if (dataRowIndex > PACK_MAX_CSV_ROWS) {
      return { ok: false, errorKey: "rowLimit" };
    }
    const values = parseCsvLine(records[recordIndex] ?? "");
    if (values.length > headerFields.length) {
      return { ok: false, errorKey: "parseFailed" };
    }
    const row: Record<string, string> = {};
    headerFields.forEach((header, columnIndex) => {
      row[header] = (values[columnIndex] ?? "").trim();
    });
    if (!Object.values(row).some((value) => value.length > 0)) {
      continue;
    }
    rows.push(row);
  }

  if (rows.length === 0) {
    return { ok: false, errorKey: "emptyCsv" };
  }

  return { ok: true, rows };
}

/** Append `photo_public_ids` to a server template when the column is missing. */
export function augmentPackTemplateCsv(csv: string): string {
  const firstBreak = csv.indexOf("\n");
  if (firstBreak < 0) {
    return `${csv},photo_public_ids`;
  }
  const header = csv.slice(0, firstBreak);
  if (header.split(",").some((cell) => cell.trim() === "photo_public_ids")) {
    return csv;
  }
  return `${header},photo_public_ids${csv.slice(firstBreak)}`;
}

/**
 * Columns of the vendor listing CSV (mirrors `ALL_COLUMNS` in the API's csv_import.py,
 * minus `vendor_id`, which the pack sets from the chosen vendor) plus `photo_public_ids`.
 * Built in the browser: the API's `/listings/import/template` is vendor-only, so an
 * admin session gets a 403 from it.
 */
export const PACK_TEMPLATE_COLUMNS = [
  "condition",
  "min_steps",
  "moq",
  "price_ngwee",
  "price_tiers",
  "product_id",
  "return_window_hours",
  "returnable",
  "sale_unit",
  "sku",
  "status",
  "stock_mode",
  "stock_qty",
  "title",
  "unit_step_milli",
  "wholesale",
  "photo_public_ids",
] as const;

const PACK_TEMPLATE_SAMPLE_ROWS: readonly Record<string, string>[] = [
  {
    sku: "TOM-001",
    title: "Fresh tomatoes per kg",
    sale_unit: "kg",
    unit_step_milli: "1000",
    min_steps: "1",
    price_ngwee: "2500",
    stock_mode: "tracked",
    stock_qty: "50",
    condition: "new",
    wholesale: "false",
    moq: "1",
    status: "draft",
    photo_public_ids: "staging/example-photo-1;staging/example-photo-2",
  },
  {
    sku: "RICE-10KG",
    title: "White rice 10kg bag",
    price_ngwee: "18500",
    stock_mode: "tracked",
    stock_qty: "20",
    condition: "new",
    status: "draft",
  },
];

function csvCell(value: string): string {
  return /[",\n\r]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

/** Build the pack template CSV locally (header plus two sample rows). */
export function buildPackTemplateCsv(): string {
  const lines = [PACK_TEMPLATE_COLUMNS.join(",")];
  for (const row of PACK_TEMPLATE_SAMPLE_ROWS) {
    lines.push(PACK_TEMPLATE_COLUMNS.map((column) => csvCell(row[column] ?? "")).join(","));
  }
  return `${lines.join("\n")}\n`;
}
