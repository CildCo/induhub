import type { ImportBatch } from "../../api/d2";

/**
 * Shared contract for `CsvImportDialog`.
 *
 * The dialog is endpoint-agnostic: callers declare the logical fields that
 * their API mapping expects and own the request. `key` is the backend mapping
 * key; `aliases` only improves the initial header auto-detection.
 */
export interface CsvImportField {
  key: string;
  label: string;
  required?: boolean;
  aliases?: string[];
}

export interface CsvImportPayload {
  csv: string;
  mapping: Record<string, string | null>;
  skip_existing: boolean;
}

export type CsvImportHandler = (payload: CsvImportPayload) => Promise<ImportBatch>;
