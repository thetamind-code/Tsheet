import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  documentsApi,
  organizationsApi,
  type DocAccess,
  type OrganizationOut,
  type RagDocument,
  type RagStatus,
} from "../lib/api";
import { Panel } from "../lib/ui";

const ACCEPT = ".pdf,.txt,.docx,.xlsx";
const MAX_MB = 25;

const STATUS_STYLE: Record<RagDocument["status"], string> = {
  queued: "bg-info-bg text-info",
  processing: "bg-warning-bg text-warning",
  ready: "bg-success-bg text-success",
  failed: "bg-danger-bg text-danger",
};
const STATUS_LABEL: Record<RagDocument["status"], string> = {
  queued: "Queued",
  processing: "Processing",
  ready: "Ready",
  failed: "Failed",
};

const ACCESS_OPTIONS: { value: DocAccess; label: string; hint: string }[] = [
  { value: "managers", label: "Managers, admins and superuser", hint: "Managers can search and ask about it" },
  { value: "admins", label: "Admins and superuser", hint: "Hidden from managers" },
  { value: "superuser", label: "Superuser only", hint: "Hidden from managers and admins" },
];

const sizeLabel = (b: number) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
const when = (iso: string) => {
  const d = new Date(iso.includes("T") ? iso : iso.replace(" ", "T") + "Z");
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
};

interface UploadRow {
  name: string;
  state: "uploading" | "done" | "error";
  message?: string;
}

/** Admin: the knowledge base. Upload PDF / TXT / DOCX / XLSX files; they're split into passages, embedded and stored in
 *  Milvus in the background. Managers and admins then search and ask about them from the chat widget. */
export default function DocumentsPage({ isSuperuser = false }: { isSuperuser?: boolean }) {
  const [orgs, setOrgs] = useState<OrganizationOut[] | null>(null);
  const [orgId, setOrgId] = useState("");
  const [status, setStatus] = useState<RagStatus | null>(null);
  const [docs, setDocs] = useState<RagDocument[] | null>(null);
  const [uploads, setUploads] = useState<UploadRow[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<RagDocument | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [access, setAccess] = useState<DocAccess>("managers"); // applies to files added next
  // only the superuser can make a document superuser-only (and sees those documents); admins never see that option
  const accessOptions = ACCESS_OPTIONS.filter((o) => isSuperuser || o.value !== "superuser");
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    organizationsApi
      .list(!isSuperuser)
      .then((o) => {
        setOrgs(o);
        if (o[0]) setOrgId(o[0].id);
      })
      .catch(() => setMsg({ ok: false, text: "Couldn't load organizations." }));
    documentsApi.status().then(setStatus).catch(() => setStatus(null));
  }, [isSuperuser]);

  const load = useCallback(async () => {
    if (!orgId) return;
    try {
      setDocs(await documentsApi.list(orgId));
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Couldn't load documents." });
    }
  }, [orgId]);

  useEffect(() => {
    setDocs(null);
    void load();
  }, [load]);

  // keep refreshing while anything is still being processed
  const working = !!docs?.some((d) => d.status === "queued" || d.status === "processing");
  useEffect(() => {
    if (!working) return;
    const t = setInterval(() => void load(), 2500);
    return () => clearInterval(t);
  }, [working, load]);

  async function addFiles(files: FileList | File[]) {
    const list = Array.from(files);
    if (!list.length || !orgId) return;
    setMsg(null);
    for (const f of list) {
      const ext = f.name.split(".").pop()?.toLowerCase() ?? "";
      const setRow = (row: UploadRow) =>
        setUploads((u) => [...u.filter((x) => x.name !== f.name), row]);
      if (!["pdf", "txt", "docx", "xlsx"].includes(ext)) {
        setRow({ name: f.name, state: "error", message: "Only PDF, TXT, DOCX and XLSX files can be added." });
        continue;
      }
      if (f.size > MAX_MB * 1024 * 1024) {
        setRow({ name: f.name, state: "error", message: `Files can be up to ${MAX_MB} MB.` });
        continue;
      }
      setRow({ name: f.name, state: "uploading" });
      try {
        await documentsApi.upload(f, orgId, access);
        setRow({ name: f.name, state: "done" });
        await load();
      } catch (e) {
        setRow({ name: f.name, state: "error", message: e instanceof ApiError ? e.message : "Upload failed." });
      }
    }
    if (fileInput.current) fileInput.current.value = "";
  }

  async function act(id: string, fn: () => Promise<unknown>, ok?: string) {
    setBusyId(id);
    setMsg(null);
    try {
      await fn();
      if (ok) setMsg({ ok: true, text: ok });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Something went wrong." });
    } finally {
      setBusyId(null);
    }
  }

  async function download(d: RagDocument) {
    try {
      const blob = await documentsApi.download(d.id);
      const url = URL.createObjectURL(blob);
      const a = Object.assign(document.createElement("a"), { href: url, download: d.filename });
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Couldn't download the file." });
    }
  }

  const needsAttention = docs?.filter((d) => d.stale || d.status === "failed").length ?? 0;
  const btn = "h-8 px-3 rounded-md border border-line text-xs font-semibold text-ink hover:bg-paper disabled:opacity-50 whitespace-nowrap";
  const field = "rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink";

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <p className="text-sm text-ink-soft">
        Add the files your managers should be able to search and ask about: policies, handbooks, price lists, project sheets.
        Documents belong to one organization. For each one you choose who can search and ask about it: managers (and above) or admins only.{isSuperuser ? " Documents marked superuser-only are visible to you alone." : ""}
      </p>

      {status && !status.configured && (
        <div role="alert" className="rounded-md border border-warning/40 bg-warning-bg px-4 py-3 text-sm text-warning">
          <strong className="font-semibold">Document search isn't ready.</strong> {status.message || "Check the backend configuration."}
          <div className="text-xs mt-1 opacity-90">Uploads are paused until this is fixed.</div>
        </div>
      )}
      {status?.configured && !status.answering && (
        <div className="rounded-md border border-line bg-surface px-4 py-3 text-xs text-ink-soft">
          No answering model is connected, so questions return the closest passages instead of a written answer. Set
          RAG_LLM_BASE_URL (or the Insights model) in the backend to enable written answers.
        </div>
      )}
      {msg && <p role="status" className={`text-sm ${msg.ok ? "text-success" : "text-danger"}`}>{msg.text}</p>}
      {orgs && orgs.length === 0 && <p className="text-sm text-ink-soft">No organization is set up for you yet.</p>}

      {orgs && orgs.length > 1 && (
        <Panel title="Organization">
          <div className="p-5">
            <select aria-label="Organization" value={orgId} onChange={(e) => { setOrgId(e.target.value); setUploads([]); setMsg(null); }} className={`${field} min-w-64`}>
              {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          </div>
        </Panel>
      )}

      {orgId && (
        <>
          <Panel title="Add documents" subtitle={`PDF, TXT, DOCX or XLSX, up to ${MAX_MB} MB each`}>
            <div className="p-5 space-y-3">
              <label className="block text-xs font-semibold uppercase tracking-wide text-ink-soft">
                Who can search these documents
                <select value={access} onChange={(e) => setAccess(e.target.value as DocAccess)} className={`${field} mt-1 w-full sm:w-80 normal-case font-normal block`}>
                  {accessOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                <span className="block mt-1 text-xs font-normal normal-case text-ink-soft">
                  {ACCESS_OPTIONS.find((o) => o.value === access)?.hint}. You can change this for each document later.
                </span>
              </label>
              <div
                onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => { e.preventDefault(); setDragging(false); void addFiles(e.dataTransfer.files); }}
                className={`rounded-lg border-2 border-dashed px-6 py-8 text-center transition-colors ${dragging ? "border-primary bg-primary-soft" : "border-line-strong bg-paper"}`}
              >
                <p className="text-sm text-ink">Drop files here, or</p>
                <button
                  type="button"
                  disabled={status ? !status.configured : false}
                  onClick={() => fileInput.current?.click()}
                  className="mt-2 h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
                >
                  Choose files
                </button>
                <input ref={fileInput} type="file" multiple accept={ACCEPT} className="sr-only" aria-label="Choose documents to upload"
                  onChange={(e) => e.target.files && void addFiles(e.target.files)} />
                <p className="text-xs text-ink-soft mt-3">Scanned PDFs with no text layer need OCR first.</p>
              </div>
              {uploads.length > 0 && (
                <ul className="text-sm space-y-1" aria-live="polite">
                  {uploads.map((u) => (
                    <li key={u.name} className="flex items-center gap-2">
                      <span className="truncate max-w-xs">{u.name}</span>
                      <span className={u.state === "error" ? "text-danger" : u.state === "done" ? "text-success" : "text-ink-soft"}>
                        {u.state === "uploading" ? "Uploading…" : u.state === "done" ? "Uploaded, processing" : u.message}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Panel>

          <Panel
            title={`Documents${docs ? ` (${docs.length})` : ""}`}
            right={needsAttention > 0 ? (
              <button className={btn} onClick={() => void act("all", () => documentsApi.reindexAll(orgId), "Re-indexing started.")} disabled={busyId === "all"}>
                Re-index {needsAttention} that need it
              </button>
            ) : undefined}
          >
            {docs === null ? (
              <p className="p-5 text-sm text-ink-soft">Loading…</p>
            ) : docs.length === 0 ? (
              <p className="p-5 text-sm text-ink-soft">No documents yet. Add some above and your managers can start asking questions.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs uppercase tracking-wide text-ink-soft border-b border-line">
                      <th className="px-5 py-2 font-semibold">File</th>
                      <th className="px-3 py-2 font-semibold">Status</th>
                      <th className="px-3 py-2 font-semibold">Visible to</th>
                      <th className="px-3 py-2 font-semibold">Passages</th>
                      <th className="px-3 py-2 font-semibold">Added</th>
                      <th className="px-5 py-2" />
                    </tr>
                  </thead>
                  <tbody>
                    {docs.map((d) => (
                      <tr key={d.id} className="border-b border-line last:border-0 align-top">
                        <td className="px-5 py-3">
                          <div className="font-medium text-ink break-all">{d.filename}</div>
                          <div className="text-xs text-ink-soft">{d.file_type.toUpperCase()} · {sizeLabel(d.size_bytes)}{d.uploaded_by ? ` · ${d.uploaded_by}` : ""}</div>
                          {d.status === "failed" && d.error && <div className="text-xs text-danger mt-1 max-w-md">{d.error}</div>}
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap">
                          <span className={`inline-flex px-2.5 py-1 rounded-sm text-xs font-semibold ${STATUS_STYLE[d.status]}`}>{STATUS_LABEL[d.status]}</span>
                          {d.stale && <div className="text-xs text-warning mt-1">Needs re-index</div>}
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap">
                          <select aria-label={`Who can search ${d.filename}`} value={d.access_level} disabled={busyId === d.id}
                            onChange={(e) => void act(d.id, () => documentsApi.setAccess(d.id, e.target.value as DocAccess), "Visibility updated.")}
                            className="rounded-md border border-line bg-surface px-2 py-1.5 text-xs text-ink max-w-44">
                            {accessOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                          </select>
                        </td>
                        <td className="px-3 py-3 text-ink-soft whitespace-nowrap">{d.status === "ready" ? d.chunk_count : "–"}</td>
                        <td className="px-3 py-3 text-ink-soft whitespace-nowrap">{when(d.created_at)}</td>
                        <td className="px-5 py-3">
                          <div className="flex flex-nowrap gap-2 justify-end">
                            <button className={btn} onClick={() => void download(d)}>Download</button>
                            <button className={btn} disabled={busyId === d.id || d.status === "processing" || (status ? !status.configured : false)}
                              onClick={() => void act(d.id, () => documentsApi.reindex(d.id))}>Re-index</button>
                            <button className={`${btn} text-danger`} disabled={busyId === d.id} onClick={() => setConfirmDelete(d)}>Delete</button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </>
      )}

      {confirmDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label="Delete document">
          <div className="bg-surface rounded-lg border border-line p-6 max-w-md w-full">
            <h3 className="text-base font-semibold text-ink">Delete this document?</h3>
            <p className="text-sm text-ink-soft mt-2 break-all">
              {confirmDelete.filename} will be removed from search and its stored file deleted. This can't be undone.
            </p>
            <div className="flex justify-end gap-2 mt-5">
              <button className="h-9 px-4 rounded-md border border-line text-sm font-semibold" onClick={() => setConfirmDelete(null)}>Cancel</button>
              <button className="h-9 px-4 rounded-md bg-danger text-white text-sm font-semibold"
                onClick={() => { const d = confirmDelete; setConfirmDelete(null); void act(d.id, () => documentsApi.remove(d.id), "Document deleted."); }}>
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
