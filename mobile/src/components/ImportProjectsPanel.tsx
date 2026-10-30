// Import projects from an .xlsx: a "Projects" sheet (one row per project) and an optional
// "Bill codes" sheet (bill code / role / rate per project). A project is created even when
// the file has no bill-code rows or some of them are invalid; those rows are reported as warnings.
import { useRef, useState } from "react";
import { Panel, XIcon } from "../lib/ui";
import { ApiError, projectsApi, type ProjectImportOut } from "../lib/api";
import { saveBlob } from "../lib/exportReports";
import ImportReport from "./ImportReport";

export default function ImportProjectsPanel({ onClose, onImported }: { onClose: () => void; onImported: () => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ProjectImportOut | null>(null);

  async function getTemplate() {
    setError(null);
    try {
      saveBlob("tsheet-project-import-template.xlsx", await projectsApi.importTemplate());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't download the template.");
    }
  }

  async function runImport() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await projectsApi.importXlsx(file);
      setResult(res);
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      if (res.created > 0) onImported();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't import that file.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel
      title="Import projects"
      subtitle="Create many projects at once from an Excel file, optionally with their bill codes, roles and rates."
      right={
        <button onClick={onClose} className="text-ink-faint hover:text-ink p-1" aria-label="Close">
          <XIcon />
        </button>
      }
    >
      <div className="p-5 space-y-4">
        <ol className="text-xs text-ink-soft space-y-1 list-decimal pl-4">
          <li>
            Download the template and fill one project per row on the Projects sheet.{" "}
            <button onClick={getTemplate} className="font-medium text-primary hover:text-primary-hover underline">
              Download template (.xlsx)
            </button>
          </li>
          <li>Only Project Name is required. Client, Organization, Manager Email, Status, dates and Bill Hours Per Day are optional.</li>
          <li>Optional: on the Bill codes sheet add Project Name, Bill Code, Role and Rate rows. Bill codes that don't exist yet are created for you. Projects are created even if you leave it empty.</li>
          <li>Upload the saved file below, up to 200 projects at a time.</li>
        </ol>
        <div className="flex flex-wrap items-center gap-3">
          <input
            ref={fileRef}
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setResult(null);
            }}
            className="text-xs text-ink-soft file:mr-3 file:h-8 file:px-3 file:rounded-md file:border file:border-line file:bg-surface file:text-xs file:font-medium file:text-ink hover:file:bg-paper"
          />
          <button
            onClick={runImport}
            disabled={busy || !file}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
          >
            {busy ? "Importing…" : "Import projects"}
          </button>
        </div>
        {error && <p className="text-sm text-danger">{error}</p>}

        {result && <ImportReport result={result} />}
      </div>
    </Panel>
  );
}
