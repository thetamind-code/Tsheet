// Import tasks and milestones from an .xlsx (the template's layout: Project, Task, Reference, Type, Status,
// Owner, Start Date, Due Date, Estimated Hours, Description, Depends On). Valid rows are imported even when
// others fail; every row is reported. Rows without a Project go to the project chosen on the Tasks page.
import { useRef, useState } from "react";
import { Panel, XIcon } from "../lib/ui";
import { ApiError, tasksApi, type ProjectImportOut } from "../lib/api";
import { saveBlob } from "../lib/exportReports";
import ImportReport from "./ImportReport";

export default function ImportTasksPanel({
  projectId, projectName, onClose, onImported,
}: { projectId: string; projectName: string; onClose: () => void; onImported: () => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [onExisting, setOnExisting] = useState<"skip" | "update">("skip");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ProjectImportOut | null>(null);

  async function getTemplate() {
    setError(null);
    try {
      saveBlob("tsheet-task-import-template.xlsx", await tasksApi.importTemplate(projectId));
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
      const res = await tasksApi.importXlsx(file, { projectId, onExisting });
      setResult(res);
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      if (res.created + (res.updated ?? 0) > 0) onImported();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't import that file.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel
      title="Import tasks and milestones"
      subtitle="Add many tasks and milestones at once from an Excel file."
      right={<button onClick={onClose} className="text-ink-faint hover:text-ink p-1" aria-label="Close"><XIcon /></button>}
    >
      <div className="p-5 space-y-4">
        <ol className="text-xs text-ink-soft space-y-1 list-decimal pl-4">
          <li>
            Download the template and fill one task or milestone per row.{" "}
            <button onClick={getTemplate} className="font-medium text-primary hover:text-primary-hover underline">Download template (.xlsx)</button>
          </li>
          <li>Task is required. Type is Task or Milestone (a milestone needs a Due Date). Status, Owner (email), dates, Estimated Hours and Depends On are optional.</li>
          <li>
            Project must name an existing project. Rows with no Project go to <span className="font-medium text-ink">{projectName}</span>, the project selected above.
            You can only import into projects you manage.
          </li>
          <li>Upload the saved file below, up to 5,000 rows at a time.</li>
        </ol>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label className="text-[11px] font-medium text-ink-soft block mb-1">Excel file</label>
            <input
              ref={fileRef} type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); }}
              className="text-xs text-ink-soft file:mr-3 file:h-8 file:px-3 file:rounded-md file:border file:border-line file:bg-surface file:text-xs file:font-medium file:text-ink hover:file:bg-paper"
            />
          </div>
          <div>
            <label className="text-[11px] font-medium text-ink-soft block mb-1">If a task already exists</label>
            <select value={onExisting} onChange={(e) => setOnExisting(e.target.value as "skip" | "update")} className="h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface">
              <option value="skip">Skip it</option>
              <option value="update">Update it from the file</option>
            </select>
          </div>
          <button onClick={runImport} disabled={busy || !file} className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50">
            {busy ? "Importing…" : "Import tasks"}
          </button>
        </div>
        <p className="text-[11px] text-ink-faint">An existing task is found by its Reference, or by its name when it has none.</p>
        {error && <p className="text-sm text-danger">{error}</p>}
        {result && <ImportReport result={result} />}
      </div>
    </Panel>
  );
}
