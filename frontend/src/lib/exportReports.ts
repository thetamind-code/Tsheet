// Export helpers for the Reports tab. The charts' data is sent to the server
// (POST /reports/org/export-xlsx and /export-zip), which builds the Excel
// workbook (native charts, one sheet per chart) or a .zip with one CSV / JSON
// table per chart — files Excel, Tableau and Power BI open directly.

export type ExportKind = "donut" | "hbar" | "column" | "line";
export type ExportCell = string | number | null;

/** One chart's data, exactly as the Reports tab shows it. */
export interface ExportSet {
  section: string;
  title: string;
  subtitle?: string;
  /** "h" = hours (one decimal in the exported file). */
  unit?: string;
  kind: ExportKind;
  columns: string[];
  rows: ExportCell[][];
}

export const exportFileName = (name: string, ext: string) => `${name}-${new Date().toISOString().slice(0, 10)}.${ext}`;

export function saveBlob(name: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
