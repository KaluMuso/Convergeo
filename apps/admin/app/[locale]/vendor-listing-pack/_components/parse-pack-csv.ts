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
