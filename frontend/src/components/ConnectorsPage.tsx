// Connectors (Admin / Superuser). A connector is a saved way to pull project details from somewhere:
// an uploaded file (Excel, CSV, JSON) or a URL / REST API, plus a field mapping that says which source
// field feeds which project field. Running one creates the projects (and their bill codes, roles and
// rates) with the same rules as the Excel import.
import { useEffect, useRef, useState } from "react";
import { Panel, PlusIcon, XIcon } from "../lib/ui";
import {
  ApiError, SECRET_MASK, connectorsApi, organizationsApi,
  type ConnectorConfig, type ConnectorDetect, type ConnectorSchedule, type ScheduleFrequency, type ConnectorMapping, type ConnectorOut, type ConnectorRunDetail,
  type ConnectorRunSummary, type ConnectorSchema, type ConnectorSourceType, type ConnectorTarget, type OrganizationOut,
} from "../lib/api";
import ImportReport from "./ImportReport";

const btnPrimary = "h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover disabled:opacity-50";
const btnGhost = "h-9 px-4 rounded-md border border-line text-sm font-semibold text-ink hover:bg-paper disabled:opacity-50";
const input = "w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";
const label = "text-[11px] font-medium text-ink-soft";
const errMsg = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);
const RUN_STYLE: Record<string, string> = { success: "bg-success-bg text-success", partial: "bg-warning-bg text-warning", failed: "bg-danger-bg text-danger" };

function when(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const FREQUENCIES: { value: ScheduleFrequency; label: string }[] = [
  { value: "none", label: "Off (run by hand)" }, { value: "hourly", label: "Every hour" }, { value: "daily", label: "Every day" },
  { value: "weekly", label: "Every week" }, { value: "monthly", label: "Every month" },
];
const browserOffset = () => -new Date().getTimezoneOffset();
const offsetLabel = (m: number) => `UTC${m < 0 ? "−" : "+"}${String(Math.floor(Math.abs(m) / 60)).padStart(2, "0")}:${String(Math.abs(m) % 60).padStart(2, "0")}`;
const ordinal = (n: number) => `${n}${n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th"}`;
const NO_SCHEDULE: ConnectorSchedule = { frequency: "none", time: "09:00", weekday: 0, day: 1, tz_offset: browserOffset() };

/** "Every day at 09:00 (UTC+05:30)" */
function describeSchedule(s: ConnectorSchedule): string {
  const zone = offsetLabel(s.tz_offset);
  switch (s.frequency) {
    case "hourly": return `Every hour, at ${s.time.slice(3)} past`;
    case "daily": return `Every day at ${s.time} (${zone})`;
    case "weekly": return `Every ${WEEKDAYS[s.weekday]} at ${s.time} (${zone})`;
    case "monthly": return `On the ${ordinal(s.day)} of every month at ${s.time} (${zone})`;
    default: return "Not scheduled";
  }
}

export default function ConnectorsPage({ isSuperuser = false }: { isSuperuser?: boolean }) {
  const [editing, setEditing] = useState<{ id: string | null } | null>(null);
  const [version, setVersion] = useState(0);
  if (editing) {
    return <ConnectorEditor id={editing.id} isSuperuser={isSuperuser} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); setVersion((v) => v + 1); }} />;
  }
  return <ConnectorList key={version} isSuperuser={isSuperuser} onEdit={(id) => setEditing({ id })} />;
}

// -------------------------------------------------------------------- list ---

function ConnectorList({ onEdit, isSuperuser }: { onEdit: (id: string | null) => void; isSuperuser: boolean }) {
  const [rows, setRows] = useState<ConnectorOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [orgs, setOrgs] = useState<OrganizationOut[]>([]);
  const [orgFilter, setOrgFilter] = useState("");
  const [result, setResult] = useState<{ name: string; run: ConnectorRunDetail } | null>(null);
  const [history, setHistory] = useState<{ connector: ConnectorOut; runs: ConnectorRunSummary[] } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const pending = useRef<ConnectorOut | null>(null);

  function load() {
    connectorsApi.list(orgFilter || undefined).then(setRows).catch((e) => setError(errMsg(e, "Couldn't load connectors.")));
  }
  useEffect(load, [orgFilter]);
  useEffect(() => {
    if (isSuperuser) organizationsApi.list().then((all) => setOrgs(all.filter((o) => o.is_active))).catch(() => setOrgs([]));
  }, [isSuperuser]);

  async function run(c: ConnectorOut, file?: File | null) {
    setBusyId(c.id);
    setError(null);
    setResult(null);
    try {
      const r = await connectorsApi.run(c.id, file);
      setResult({ name: c.name, run: r });
      load();
    } catch (e) {
      setError(errMsg(e, "Couldn't run that connector."));
    } finally {
      setBusyId(null);
    }
  }

  function startRun(c: ConnectorOut) {
    if (c.source_type === "file") {
      pending.current = c;
      fileRef.current?.click();
    } else if (confirm(`Run "${c.name}" now? It fetches ${c.config.url} and imports the ${c.target === "tasks" ? "tasks" : "projects"}.`)) {
      run(c);
    }
  }

  async function remove(c: ConnectorOut) {
    if (!confirm(`Delete the connector "${c.name}" and its run history? Projects it already imported are kept.`)) return;
    try {
      await connectorsApi.remove(c.id);
      load();
    } catch (e) {
      setError(errMsg(e, "Couldn't delete that connector."));
    }
  }

  async function showHistory(c: ConnectorOut) {
    try {
      setHistory({ connector: c, runs: await connectorsApi.runs(c.id) });
    } catch (e) {
      setError(errMsg(e, "Couldn't load the history."));
    }
  }

  async function openRun(r: ConnectorRunSummary, name: string) {
    try {
      setResult({ name, run: await connectorsApi.runDetail(r.id) });
    } catch (e) {
      setError(errMsg(e, "Couldn't load that run."));
    }
  }

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink-soft max-w-2xl">
          Connectors pull projects or tasks from a file (Excel, CSV, JSON) or an API, map the fields once, and import them whenever you run them.
          Project connectors bring bill codes, roles and rates along; task connectors fill the task list people log time against.
        </p>
        <button onClick={() => onEdit(null)} className={`${btnPrimary} inline-flex items-center gap-2`}>
          <PlusIcon /> New connector
        </button>
      </div>

      <input
        ref={fileRef} type="file" className="hidden" accept=".xlsx,.csv,.tsv,.json,.txt"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f && pending.current) run(pending.current, f);
          e.target.value = "";
        }}
      />
      {error && <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}

      <Panel
        title={isSuperuser ? "Connectors" : "Your organization's connectors"}
        right={
          isSuperuser ? (
            <select value={orgFilter} onChange={(e) => setOrgFilter(e.target.value)} className="h-8 px-2 rounded-md border border-line text-xs text-ink bg-surface" aria-label="Filter by organization">
              <option value="">All organizations</option>
              {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          ) : undefined
        }
      >
        {!rows ? (
          <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
        ) : rows.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-ink-soft">No connectors yet. Create one to import projects from a file or an API.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {["Connector", ...(isSuperuser ? ["Organization"] : []), "Source", "If it already exists", "Schedule", "Last run", ""].map((h, i) => (
                    <th key={i} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.id} className="border-b border-line last:border-0 text-sm align-top">
                    <td className="px-5 py-3.5 font-medium text-ink">
                      {c.name}
                      <span className="ml-2 align-middle inline-block px-1.5 py-0.5 rounded bg-paper border border-line text-[10px] font-semibold text-ink-soft uppercase tracking-wide">
                        {c.target === "tasks" ? "Tasks" : "Projects"}
                      </span>
                    </td>
                    {isSuperuser && (
                      <td className="px-5 py-3.5 text-ink">
                        {c.organization_name ?? <span className="text-xs text-warning">None yet — edit to assign</span>}
                      </td>
                    )}
                    <td className="px-5 py-3.5 text-ink-soft">
                      {c.source_type === "file" ? `File upload (${c.config.format && c.config.format !== "auto" ? String(c.config.format).toUpperCase() : "auto"})` : `API / URL (${String(c.config.format ?? "json").toUpperCase()})`}
                      {c.source_type === "http" && <p className="text-[11px] text-ink-faint truncate max-w-[260px]">{c.config.url}</p>}
                    </td>
                    <td className="px-5 py-3.5 text-ink-soft">
                      {c.target === "tasks" && c.mapping.on_existing === "update" ? "Update it" : c.on_duplicate === "skip" ? "Skip it" : "Report as error"}
                    </td>
                    <td className="px-5 py-3.5 text-xs">
                      {c.schedule.frequency === "none" ? (
                        <span className="text-ink-faint">{c.schedule.note ? "" : c.source_type === "file" ? "Needs a file each time" : "By hand"}</span>
                      ) : (
                        <>
                          <p className="text-ink">{describeSchedule(c.schedule)}</p>
                          {c.schedule.next_run_at && <p className="text-[11px] text-ink-faint">Next: {when(c.schedule.next_run_at)}</p>}
                        </>
                      )}
                      {c.schedule.note && <p className="text-[11px] text-warning max-w-[220px]">{c.schedule.note}</p>}
                      {!c.schedule.note && c.schedule.failures > 0 && <p className="text-[11px] text-warning">{c.schedule.failures} failed run{c.schedule.failures === 1 ? "" : "s"} in a row</p>}
                    </td>
                    <td className="px-5 py-3.5">
                      {c.last_run ? (
                        <button onClick={() => showHistory(c)} className="text-left">
                          <span className={`inline-block px-2 py-0.5 rounded text-xs font-medium capitalize ${RUN_STYLE[c.last_run.status]}`}>{c.last_run.status}</span>
                          <p className="text-[11px] text-ink-soft mt-0.5">
                            {c.last_run.error ? c.last_run.error : `${c.last_run.created} created · ${c.last_run.skipped} skipped · ${c.last_run.failed} failed`}
                          </p>
                          <p className="text-[11px] text-ink-faint">{when(c.last_run.started_at)}</p>
                        </button>
                      ) : (
                        <span className="text-xs text-ink-faint">Never run</span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 text-right whitespace-nowrap">
                      <button onClick={() => startRun(c)} disabled={busyId === c.id} className="text-xs font-semibold text-primary hover:underline mr-3 disabled:opacity-50">
                        {busyId === c.id ? "Running…" : c.source_type === "file" ? "Run with file…" : "Run now"}
                      </button>
                      <button onClick={() => onEdit(c.id)} className="text-xs font-semibold text-ink-soft hover:text-ink mr-3">Edit</button>
                      <button onClick={() => remove(c)} className="text-xs font-semibold text-danger hover:underline">Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {history && (
        <Panel
          title={`Run history · ${history.connector.name}`}
          right={<button onClick={() => setHistory(null)} className="text-ink-faint hover:text-ink p-1" aria-label="Close"><XIcon /></button>}
        >
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-paper text-ink-faint text-left">
                {["When", "By", "Status", "Created", "Skipped", "Failed", "Bill codes", ""].map((h, i) => <th key={i} className="px-4 py-2 font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {history.runs.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-2 text-ink">{when(r.started_at)}</td>
                  <td className="px-4 py-2 text-ink-soft">{r.trigger === "schedule" ? "Schedule" : r.triggered_by_name ?? "—"}</td>
                  <td className="px-4 py-2"><span className={`inline-block px-2 py-0.5 rounded font-medium capitalize ${RUN_STYLE[r.status]}`}>{r.status}</span></td>
                  <td className="px-4 py-2">{r.created}</td>
                  <td className="px-4 py-2">{r.skipped}</td>
                  <td className="px-4 py-2">{r.failed}</td>
                  <td className="px-4 py-2">{r.bill_codes_added}</td>
                  <td className="px-4 py-2 text-right"><button onClick={() => openRun(r, history.connector.name)} className="font-semibold text-primary hover:underline">Details</button></td>
                </tr>
              ))}
              {history.runs.length === 0 && <tr><td colSpan={8} className="px-4 py-6 text-center text-ink-soft">No runs yet.</td></tr>}
            </tbody>
          </table>
        </Panel>
      )}

      {result && (
        <Panel
          title={`Run result · ${result.name}`}
          subtitle={when(result.run.started_at)}
          right={<button onClick={() => setResult(null)} className="text-ink-faint hover:text-ink p-1" aria-label="Close"><XIcon /></button>}
        >
          <div className="p-5">
            {result.run.error && <p className="text-sm text-danger">{result.run.error}</p>}
            {result.run.report && <ImportReport result={result.run.report} />}
          </div>
        </Panel>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ editor ---

type Pair = { k: string; v: string };
const toPairs = (o: Record<string, string> | undefined): Pair[] => Object.entries(o ?? {}).map(([k, v]) => ({ k, v: String(v) }));
const fromPairs = (p: Pair[]): Record<string, string> => Object.fromEntries(p.filter((x) => x.k.trim()).map((x) => [x.k.trim(), x.v]));

function FieldInput({ value, onChange, options, placeholder, listId }: { value: string; onChange: (v: string) => void; options: string[]; placeholder?: string; listId: string }) {
  return (
    <>
      <input value={value} onChange={(e) => onChange(e.target.value)} list={listId} placeholder={placeholder ?? "Choose or type a field"} className={input} />
      <datalist id={listId}>{options.map((o) => <option key={o} value={o} />)}</datalist>
    </>
  );
}

function SecretInput({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder?: string }) {
  const masked = value === SECRET_MASK;
  return (
    <input
      type="password" autoComplete="new-password" value={masked ? "" : value} placeholder={masked ? "Saved. Type to replace." : placeholder}
      onChange={(e) => onChange(e.target.value === "" && masked ? SECRET_MASK : e.target.value)} className={input}
    />
  );
}

function PairsEditor({ title, pairs, onChange, secret }: { title: string; pairs: Pair[]; onChange: (p: Pair[]) => void; secret?: boolean }) {
  return (
    <div>
      <div className="flex items-center justify-between">
        <span className={label}>{title}</span>
        <button onClick={() => onChange([...pairs, { k: "", v: "" }])} className="text-[11px] font-semibold text-primary hover:underline">+ Add</button>
      </div>
      {pairs.map((p, i) => (
        <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2 mt-1.5">
          <input value={p.k} onChange={(e) => onChange(pairs.map((x, j) => (j === i ? { ...x, k: e.target.value } : x)))} placeholder="Name" className={input} />
          {secret ? (
            <SecretInput value={p.v} onChange={(v) => onChange(pairs.map((x, j) => (j === i ? { ...x, v } : x)))} placeholder="Value" />
          ) : (
            <input value={p.v} onChange={(e) => onChange(pairs.map((x, j) => (j === i ? { ...x, v: e.target.value } : x)))} placeholder="Value" className={input} />
          )}
          <button onClick={() => onChange(pairs.filter((_, j) => j !== i))} className="text-ink-faint hover:text-danger px-1" aria-label="Remove"><XIcon size={12} /></button>
        </div>
      ))}
    </div>
  );
}

function ConnectorEditor({ id, isSuperuser, onClose, onSaved }: { id: string | null; isSuperuser: boolean; onClose: () => void; onSaved: () => void }) {
  const [schema, setSchema] = useState<ConnectorSchema | null>(null);
  const [name, setName] = useState("");
  const [orgId, setOrgId] = useState("");
  const [orgs, setOrgs] = useState<OrganizationOut[]>([]);
  const [target, setTarget] = useState<ConnectorTarget>("projects");
  const [sourceType, setSourceType] = useState<ConnectorSourceType>("file");
  const [onDuplicate, setOnDuplicate] = useState<"skip" | "fail">("skip");
  const [cfg, setCfg] = useState<ConnectorConfig>({ format: "auto" });
  const [headers, setHeaders] = useState<Pair[]>([]);
  const [query, setQuery] = useState<Pair[]>([]);
  const [mapping, setMapping] = useState<ConnectorMapping>({ fields: {}, bill_fields: {} });
  const [statusRows, setStatusRows] = useState<Pair[]>([]);
  const [schedule, setSchedule] = useState<ConnectorSchedule>(NO_SCHEDULE);
  const [scheduleNote, setScheduleNote] = useState<string | null>(null);
  const [sampleFile, setSampleFile] = useState<File | null>(null);
  const [detect, setDetect] = useState<ConnectorDetect | null>(null);
  const [busy, setBusy] = useState<"detect" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(id === null);

  useEffect(() => {
    connectorsApi.schema().then(setSchema).catch(() => setError("Couldn't load the field list."));
    if (isSuperuser) organizationsApi.list().then((all) => setOrgs(all.filter((o) => o.is_active))).catch(() => setOrgs([]));
    if (id) {
      connectorsApi.list().then((all) => {
        const c = all.find((x) => x.id === id);
        if (!c) return setError("That connector no longer exists.");
        setName(c.name);
        setOrgId(c.organization_id ?? "");
        setTarget(c.target ?? "projects");
        setSourceType(c.source_type);
        setOnDuplicate(c.on_duplicate);
        setCfg(c.config);
        setHeaders(toPairs(c.config.headers));
        setQuery(toPairs(c.config.query));
        setMapping({ fields: {}, bill_fields: {}, ...c.mapping });
        setStatusRows(toPairs(c.mapping.status_map));
        const { next_run_at: _n, failures: _f, note, ...sch } = c.schedule;
        void _n; void _f;
        setSchedule(sch);
        setScheduleNote(note);
        setLoaded(true);
      }).catch(() => setError("Couldn't load that connector."));
    }
  }, [id]);

  const setC = (patch: ConnectorConfig) => setCfg((c) => ({ ...c, ...patch }));
  const auth = (cfg.auth ?? { type: "none" }) as Record<string, string>;
  const pg = (cfg.pagination ?? { type: "none" }) as Record<string, string | number>;
  const isTasks = target === "tasks";
  const fields = mapping.fields ?? {};
  const billFields = mapping.bill_fields ?? {};
  const defaults = mapping.defaults ?? {};

  function builtConfig(): ConnectorConfig {
    const c: ConnectorConfig = { ...cfg };
    if (sourceType === "http") {
      c.headers = fromPairs(headers);
      c.query = fromPairs(query);
    } else {
      delete c.headers; delete c.query; delete c.auth; delete c.pagination; delete c.url;
    }
    return c;
  }
  function builtMapping(): ConnectorMapping {
    const clean = (o: Record<string, string> | undefined) => Object.fromEntries(Object.entries(o ?? {}).filter(([, v]) => v && v.trim()));
    const built: ConnectorMapping = {
      ...mapping, fields: clean(mapping.fields), bill_fields: clean(mapping.bill_fields), defaults: clean(mapping.defaults),
      status_map: fromPairs(statusRows),
    };
    if (isTasks) {
      // Tasks have no bill codes.
      delete built.bill_fields; delete built.bill_sheet; delete built.bill_project_key; delete built.bill_codes_path;
      built.on_existing = mapping.on_existing ?? "skip";
    } else {
      delete built.on_existing;
    }
    return built;
  }

  async function runDetect(withMapping: boolean) {
    setBusy("detect");
    setError(null);
    try {
      const d = await connectorsApi.detect(
        { connector_id: id ?? undefined, target, source_type: sourceType, config: builtConfig(), mapping: withMapping ? builtMapping() : {} }, sampleFile,
      );
      setDetect(d);
      if (!withMapping || !fields.name) {
        setMapping((m) => ({
          ...m, ...d.suggested_mapping, defaults: m.defaults, status_map: m.status_map, date_format: m.date_format, on_existing: m.on_existing,
        }));
      }
    } catch (e) {
      setError(errMsg(e, "Couldn't read the source."));
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    if (!name.trim()) return setError("Give the connector a name.");
    if (isSuperuser && !orgId) return setError("Choose the organization this connector is for.");
    if (sourceType === "http" && !String(cfg.url ?? "").trim()) return setError("Enter the URL.");
    if (!fields.name) return setError(isTasks ? "Map the Task name field (use Detect fields first)." : "Map the Project name field (use Detect fields first).");
    if (isTasks && !fields.project && !(defaults.project ?? "").trim()) return setError("Map the Project field, or set a default project.");
    setBusy("save");
    setError(null);
    const built = builtMapping();
    const payload = {
      organization_id: isSuperuser ? orgId : undefined,
      name: name.trim(), target, source_type: sourceType, config: builtConfig(), mapping: built,
      // The stored column only knows skip / fail; "update" (tasks) lives in the mapping and counts as skip here.
      on_duplicate: (isTasks ? (built.on_existing === "fail" ? "fail" : "skip") : onDuplicate) as "skip" | "fail",
      // Only a URL / API connector can run by itself.
      schedule: sourceType === "http" ? schedule : { ...schedule, frequency: "none" as ScheduleFrequency },
    };
    try {
      if (id) await connectorsApi.update(id, payload);
      else await connectorsApi.create(payload);
      onSaved();
    } catch (e) {
      setError(errMsg(e, "Couldn't save the connector."));
      setBusy(null);
    }
  }

  if (!loaded || !schema) {
    return <div className="max-w-4xl mx-auto text-sm text-ink-soft">{error ?? "Loading…"}</div>;
  }

  // Which source columns each mapping dropdown offers.
  const tabular = detect?.format === "tabular";
  const projectOptions = !detect ? [] : tabular ? (detect.sheets[mapping.sheet ?? ""] ?? detect.fields) : detect.fields;
  const mainFields = isTasks ? schema.task_fields : schema.project_fields;
  const billOptions = !detect ? [] : tabular ? (mapping.bill_sheet ? (detect.sheets[mapping.bill_sheet] ?? []) : projectOptions)
    : (mapping.bill_codes_path ? (detect.array_paths[mapping.bill_codes_path] ?? []) : detect.fields);
  const sheetNames = detect ? Object.keys(detect.sheets) : [];
  const setField = (k: string, v: string) => setMapping((m) => ({ ...m, fields: { ...m.fields, [k]: v } }));
  const setBill = (k: string, v: string) => setMapping((m) => ({ ...m, bill_fields: { ...m.bill_fields, [k]: v } }));
  const setDefault = (k: string, v: string) => setMapping((m) => ({ ...m, defaults: { ...m.defaults, [k]: v } }));
  const selectCls = input;
  const setSched = (patch: Partial<ConnectorSchedule>) => setSchedule((x) => ({ ...x, ...patch }));
  // The time zones offered: this browser's, UTC, and whatever the connector already has.
  const zones = Array.from(new Set([browserOffset(), 0, schedule.tz_offset])).sort((a, b) => a - b);

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      <div className="flex items-center justify-between">
        <button onClick={onClose} className="text-sm font-medium text-primary hover:underline">← Connectors</button>
        <div className="flex gap-2">
          <button onClick={onClose} className={btnGhost}>Cancel</button>
          <button onClick={save} disabled={busy !== null} className={btnPrimary}>{busy === "save" ? "Saving…" : "Save connector"}</button>
        </div>
      </div>
      {error && <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}

      <Panel title={id ? "Edit connector" : "New connector"} subtitle="1. Where the data comes from">
        <div className="p-5 space-y-4">
          <div className="grid sm:grid-cols-[1fr_1fr] gap-3">
            <div>
              <label className={label}>Organization {isSuperuser ? "*" : ""}</label>
              {isSuperuser ? (
                <select value={orgId} onChange={(e) => setOrgId(e.target.value)} className={`${selectCls} mt-1`}>
                  <option value="">Select organization…</option>
                  {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select>
              ) : (
                <p className="mt-1 h-9 flex items-center text-sm text-ink-soft">Your organization</p>
              )}
              <p className="text-[11px] text-ink-faint mt-1">Everything this connector imports goes into this organization only.</p>
            </div>
          </div>
          <div className="grid sm:grid-cols-[2fr_1fr_1fr_1fr] gap-3">
            <div>
              <label className={label}>Connector name *</label>
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder={isTasks ? "Jira tasks, Sprint CSV…" : "Jira projects, Weekly CSV…"} className={`${input} mt-1`} />
            </div>
            <div>
              <label className={label}>Imports</label>
              <select
                value={target} disabled={id !== null} className={`${selectCls} mt-1 disabled:opacity-60`}
                title={id !== null ? "A connector's type can't be changed. Create a new one instead." : undefined}
                onChange={(e) => {
                  setTarget(e.target.value as ConnectorTarget);
                  setMapping({ fields: {}, bill_fields: {} });
                  setStatusRows([]);
                  setDetect(null);
                }}
              >
                <option value="projects">Projects</option>
                <option value="tasks">Tasks and milestones</option>
              </select>
            </div>
            <div>
              <label className={label}>Source</label>
              <select
                value={sourceType} className={`${selectCls} mt-1`}
                onChange={(e) => {
                  const t = e.target.value as ConnectorSourceType;
                  setSourceType(t);
                  setDetect(null);
                  setCfg(t === "file" ? { format: "auto" } : { url: "", method: "GET", format: "json", auth: { type: "none" }, pagination: { type: "none" } });
                }}
              >
                <option value="file">File upload</option>
                <option value="http">API / URL</option>
              </select>
            </div>
            <div>
              <label className={label}>{isTasks ? "If a task already exists" : "If a project already exists"}</label>
              {isTasks ? (
                <select value={mapping.on_existing ?? "skip"} onChange={(e) => setMapping((m) => ({ ...m, on_existing: e.target.value as "skip" | "update" | "fail" }))} className={`${selectCls} mt-1`}>
                  <option value="skip">Skip it</option>
                  <option value="update">Update it</option>
                  <option value="fail">Report as an error</option>
                </select>
              ) : (
                <select value={onDuplicate} onChange={(e) => setOnDuplicate(e.target.value as "skip" | "fail")} className={`${selectCls} mt-1`}>
                  <option value="skip">Skip it</option>
                  <option value="fail">Report as an error</option>
                </select>
              )}
            </div>
          </div>

          {sourceType === "file" ? (
            <div className="grid sm:grid-cols-2 gap-3">
              <div>
                <label className={label}>File format</label>
                <select value={cfg.format ?? "auto"} onChange={(e) => setC({ format: e.target.value })} className={`${selectCls} mt-1`}>
                  <option value="auto">Detect from the file</option>
                  <option value="xlsx">Excel (.xlsx)</option>
                  <option value="csv">CSV / delimited text</option>
                  <option value="json">JSON</option>
                </select>
              </div>
              {(cfg.format === "csv") && (
                <div>
                  <label className={label}>Delimiter (blank = detect)</label>
                  <input value={cfg.delimiter ?? ""} onChange={(e) => setC({ delimiter: e.target.value })} placeholder="," className={`${input} mt-1`} />
                </div>
              )}
              <p className="sm:col-span-2 text-xs text-ink-soft">The file itself is chosen each time you run the connector. Pick a sample below to set up the mapping.</p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="grid sm:grid-cols-[90px_1fr_130px] gap-3">
                <div>
                  <label className={label}>Method</label>
                  <select value={cfg.method ?? "GET"} onChange={(e) => setC({ method: e.target.value })} className={`${selectCls} mt-1`}>
                    <option>GET</option><option>POST</option>
                  </select>
                </div>
                <div>
                  <label className={label}>URL *</label>
                  <input value={cfg.url ?? ""} onChange={(e) => setC({ url: e.target.value })} placeholder="https://api.example.com/v1/projects" className={`${input} mt-1`} />
                </div>
                <div>
                  <label className={label}>Response format</label>
                  <select value={cfg.format ?? "json"} onChange={(e) => setC({ format: e.target.value })} className={`${selectCls} mt-1`}>
                    <option value="json">JSON</option><option value="csv">CSV</option><option value="xlsx">Excel</option>
                  </select>
                </div>
              </div>
              {cfg.method === "POST" && (
                <div>
                  <label className={label}>Request body (JSON)</label>
                  <textarea
                    value={typeof cfg.body === "string" ? cfg.body : cfg.body ? JSON.stringify(cfg.body) : ""} rows={2}
                    onChange={(e) => setC({ body: e.target.value })} className="mt-1 w-full px-2.5 py-2 rounded-md border border-line text-sm font-mono text-ink bg-surface"
                  />
                </div>
              )}
              <div className="grid sm:grid-cols-4 gap-3">
                <div>
                  <label className={label}>Authentication</label>
                  <select value={auth.type ?? "none"} onChange={(e) => setC({ auth: { ...auth, type: e.target.value } })} className={`${selectCls} mt-1`}>
                    <option value="none">None</option><option value="bearer">Bearer token</option><option value="api_key">API key header</option><option value="basic">Basic (user / password)</option>
                  </select>
                </div>
                {auth.type === "bearer" && (
                  <div className="sm:col-span-3"><label className={label}>Token</label><div className="mt-1"><SecretInput value={auth.token ?? ""} onChange={(v) => setC({ auth: { ...auth, token: v } })} /></div></div>
                )}
                {auth.type === "api_key" && (
                  <>
                    <div><label className={label}>Header name</label><input value={auth.header_name ?? ""} onChange={(e) => setC({ auth: { ...auth, header_name: e.target.value } })} placeholder="X-API-Key" className={`${input} mt-1`} /></div>
                    <div className="sm:col-span-2"><label className={label}>Key</label><div className="mt-1"><SecretInput value={auth.value ?? ""} onChange={(v) => setC({ auth: { ...auth, value: v } })} /></div></div>
                  </>
                )}
                {auth.type === "basic" && (
                  <>
                    <div><label className={label}>Username</label><input value={auth.username ?? ""} onChange={(e) => setC({ auth: { ...auth, username: e.target.value } })} className={`${input} mt-1`} /></div>
                    <div className="sm:col-span-2"><label className={label}>Password</label><div className="mt-1"><SecretInput value={auth.password ?? ""} onChange={(v) => setC({ auth: { ...auth, password: v } })} /></div></div>
                  </>
                )}
              </div>
              <div className="grid sm:grid-cols-2 gap-4">
                <PairsEditor title="Extra headers" pairs={headers} onChange={setHeaders} secret />
                <PairsEditor title="Query parameters" pairs={query} onChange={setQuery} />
              </div>
              {(cfg.format ?? "json") === "json" && (
                <div className="grid sm:grid-cols-4 gap-3">
                  <div className="sm:col-span-2">
                    <label className={label}>Where the project list is (optional)</label>
                    <input value={cfg.records_path ?? ""} onChange={(e) => setC({ records_path: e.target.value })} placeholder="data.projects (blank = detect)" className={`${input} mt-1`} />
                  </div>
                  <div>
                    <label className={label}>Pagination</label>
                    <select value={String(pg.type ?? "none")} onChange={(e) => setC({ pagination: { ...pg, type: e.target.value } })} className={`${selectCls} mt-1`}>
                      <option value="none">None</option><option value="page">Page number</option><option value="offset">Offset / limit</option><option value="next_link">Next link in response</option>
                    </select>
                  </div>
                  {pg.type === "page" && (
                    <>
                      <div><label className={label}>Page parameter</label><input value={pg.page_param ?? ""} onChange={(e) => setC({ pagination: { ...pg, page_param: e.target.value } })} placeholder="page" className={`${input} mt-1`} /></div>
                      <div><label className={label}>Size parameter</label><input value={pg.size_param ?? ""} onChange={(e) => setC({ pagination: { ...pg, size_param: e.target.value } })} placeholder="per_page" className={`${input} mt-1`} /></div>
                      <div><label className={label}>Page size</label><input value={pg.page_size ?? ""} onChange={(e) => setC({ pagination: { ...pg, page_size: e.target.value } })} placeholder="100" className={`${input} mt-1`} /></div>
                    </>
                  )}
                  {pg.type === "offset" && (
                    <>
                      <div><label className={label}>Offset parameter</label><input value={pg.offset_param ?? ""} onChange={(e) => setC({ pagination: { ...pg, offset_param: e.target.value } })} placeholder="offset" className={`${input} mt-1`} /></div>
                      <div><label className={label}>Limit parameter</label><input value={pg.limit_param ?? ""} onChange={(e) => setC({ pagination: { ...pg, limit_param: e.target.value } })} placeholder="limit" className={`${input} mt-1`} /></div>
                      <div><label className={label}>Page size</label><input value={pg.page_size ?? ""} onChange={(e) => setC({ pagination: { ...pg, page_size: e.target.value } })} placeholder="100" className={`${input} mt-1`} /></div>
                    </>
                  )}
                  {pg.type === "next_link" && (
                    <div className="sm:col-span-2"><label className={label}>Next link field</label><input value={pg.next_path ?? ""} onChange={(e) => setC({ pagination: { ...pg, next_path: e.target.value } })} placeholder="next" className={`${input} mt-1`} /></div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </Panel>

      <Panel title="2. Read the source" subtitle="Reads a sample so you can map its fields. Nothing is imported yet.">
        <div className="p-5 space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            {sourceType === "file" && (
              <input
                type="file" accept=".xlsx,.csv,.tsv,.json,.txt"
                onChange={(e) => { setSampleFile(e.target.files?.[0] ?? null); setDetect(null); }}
                className="text-xs text-ink-soft file:mr-3 file:h-8 file:px-3 file:rounded-md file:border file:border-line file:bg-surface file:text-xs file:font-medium file:text-ink hover:file:bg-paper"
              />
            )}
            <button onClick={() => runDetect(false)} disabled={busy !== null || (sourceType === "file" && !sampleFile)} className={btnPrimary}>
              {busy === "detect" ? "Reading…" : sourceType === "file" ? "Detect fields from this file" : "Fetch a sample and detect fields"}
            </button>
          </div>
          {detect && (
            <p className="text-xs text-ink-soft">
              Found <span className="font-semibold text-ink">{detect.record_count}</span> record{detect.record_count === 1 ? "" : "s"}
              {tabular ? ` in ${sheetNames.length} sheet${sheetNames.length === 1 ? "" : "s"} (${sheetNames.join(", ")})` : ` with ${detect.fields.length} fields`}.
              A suggested mapping was filled in below. Check it and adjust.
            </p>
          )}
        </div>
      </Panel>

      <Panel title="3. Map the fields" subtitle={`Pick the source field for each ${isTasks ? "task" : "project"} field. You can type a path such as client.name for nested JSON.`}>
        <div className="p-5 space-y-5">
          {tabular && sheetNames.length > 0 && (
            <div className="grid sm:grid-cols-3 gap-3">
              <div>
                <label className={label}>{isTasks ? "Tasks are in" : "Projects are in"}</label>
                <select value={mapping.sheet ?? ""} onChange={(e) => setMapping((m) => ({ ...m, sheet: e.target.value }))} className={`${selectCls} mt-1`}>
                  {sheetNames.map((s) => <option key={s}>{s}</option>)}
                </select>
              </div>
              {!isTasks && (
              <div>
                <label className={label}>Bill codes are in</label>
                <select value={mapping.bill_sheet ?? ""} onChange={(e) => setMapping((m) => ({ ...m, bill_sheet: e.target.value || undefined }))} className={`${selectCls} mt-1`}>
                  <option value="">Same sheet (repeated rows)</option>
                  {sheetNames.filter((s) => s !== mapping.sheet).map((s) => <option key={s}>{s}</option>)}
                </select>
              </div>
              )}
              {!isTasks && mapping.bill_sheet && (
                <div>
                  <label className={label}>Bill codes link to the project by</label>
                  <FieldInput listId="dl-key" value={mapping.bill_project_key ?? ""} onChange={(v) => setMapping((m) => ({ ...m, bill_project_key: v }))} options={detect?.sheets[mapping.bill_sheet] ?? []} placeholder="Project name column" />
                </div>
              )}
            </div>
          )}

          <div className="grid sm:grid-cols-2 gap-x-4 gap-y-3">
            {mainFields.map((f) => (
              <div key={f.key}>
                <label className={label}>{f.label}{f.required ? " *" : ""}</label>
                <div className="mt-1"><FieldInput listId={`dl-p-${f.key}`} value={fields[f.key] ?? ""} onChange={(v) => setField(f.key, v)} options={projectOptions} /></div>
              </div>
            ))}
          </div>

          {!isTasks && (
          <div className="border-t border-line pt-4">
            <p className="text-xs font-semibold text-ink mb-2">Bill codes, roles and rates (optional)</p>
            {!tabular && (
              <div className="mb-3 max-w-md">
                <label className={label}>Bill codes are a list inside each project at</label>
                <select value={mapping.bill_codes_path ?? ""} onChange={(e) => setMapping((m) => ({ ...m, bill_codes_path: e.target.value || undefined }))} className={`${selectCls} mt-1`}>
                  <option value="">Not nested (same level as the project)</option>
                  {Object.keys(detect?.array_paths ?? {}).map((p) => <option key={p}>{p}</option>)}
                </select>
              </div>
            )}
            <div className="grid sm:grid-cols-2 gap-x-4 gap-y-3">
              {schema.bill_fields.map((f) => (
                <div key={f.key}>
                  <label className={label}>{f.label}</label>
                  <div className="mt-1"><FieldInput listId={`dl-b-${f.key}`} value={billFields[f.key] ?? ""} onChange={(v) => setBill(f.key, v)} options={billOptions} /></div>
                </div>
              ))}
            </div>
            <p className="text-[11px] text-ink-faint mt-2">Leave these empty to import projects only. A bill code that doesn't exist yet is created, and projects are created even when a bill code can't be attached.</p>
          </div>
          )}

          <div className="border-t border-line pt-4">
            <p className="text-xs font-semibold text-ink mb-2">Defaults, used when the source field is empty or not mapped</p>
            <div className="grid sm:grid-cols-3 gap-3">
              {(isTasks
                ? ([["project", "Project (name)"], ["owner", "Owner (email or name)"], ["status", "Status"]] as const)
                : ([["organization", "Organization"], ["manager_email", "Manager email"], ["client", "Client"], ["status", "Status"], ["bill_hours", "Bill hours per day"]] as const)
              ).map(([k, l]) => (
                <div key={k}><label className={label}>{l}</label><input value={defaults[k] ?? ""} onChange={(e) => setDefault(k, e.target.value)} className={`${input} mt-1`} /></div>
              ))}
              <div>
                <label className={label}>Date format (if not yyyy-mm-dd)</label>
                <input value={mapping.date_format ?? ""} onChange={(e) => setMapping((m) => ({ ...m, date_format: e.target.value }))} placeholder="%d/%m/%Y" className={`${input} mt-1`} />
              </div>
            </div>
          </div>

          <div className="border-t border-line pt-4">
            <div className="flex items-center justify-between">
              <p className="text-xs font-semibold text-ink">Status value mapping (optional)</p>
              <button onClick={() => setStatusRows([...statusRows, { k: "", v: isTasks ? "todo" : "active" }])} className="text-[11px] font-semibold text-primary hover:underline">+ Add</button>
            </div>
            <p className="text-[11px] text-ink-faint mb-1">
              {isTasks ? "Translate the source's words into todo, in_progress, blocked, done or cancelled, e.g. Closed to done. Common words are understood already." : "Translate the source's words into active, completed or archived, e.g. Open to active."}
            </p>
            {statusRows.map((p, i) => (
              <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2 mt-1.5 max-w-lg">
                <input value={p.k} onChange={(e) => setStatusRows(statusRows.map((x, j) => (j === i ? { ...x, k: e.target.value } : x)))} placeholder="Source value" className={input} />
                <select value={p.v} onChange={(e) => setStatusRows(statusRows.map((x, j) => (j === i ? { ...x, v: e.target.value } : x)))} className={selectCls}>
                  {(isTasks ? ["todo", "in_progress", "blocked", "done", "cancelled"] : ["active", "completed", "archived"]).map((v) => <option key={v}>{v}</option>)}
                </select>
                <button onClick={() => setStatusRows(statusRows.filter((_, j) => j !== i))} className="text-ink-faint hover:text-danger px-1" aria-label="Remove"><XIcon size={12} /></button>
              </div>
            ))}
          </div>
        </div>
      </Panel>

      <Panel
        title="4. Preview"
        subtitle={`How the first ${isTasks ? "tasks" : "projects"} look with this mapping.`}
        right={<button onClick={() => runDetect(true)} disabled={busy !== null || !fields.name || (sourceType === "file" && !sampleFile)} className={btnGhost}>Preview mapping</button>}
      >
        <div className="p-5">
          {!detect || detect.mapped_preview.length === 0 ? (
            <p className="text-xs text-ink-soft">{isTasks ? "Map the Task name and Project, then choose Preview mapping." : "Map the Project name, then choose Preview mapping."}</p>
          ) : (
            <div className="overflow-x-auto rounded-md border border-line">
              <table className="w-full text-xs">
                <thead className="bg-paper text-ink-faint text-left">
                  <tr>{(isTasks ? ["Project", "Task", "Type", "Status", "Owner", "Due", "Estimate"] : ["Code", "Project", "Client", "Status", "Start", "End", "Bill codes"]).map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {isTasks ? detect.mapped_preview.map((r, i) => (
                    <tr key={i}>
                      <td className="px-3 py-2 text-ink">{r.project ?? "—"}</td>
                      <td className="px-3 py-2 text-ink">{r.name ?? "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{/milestone/i.test(String(r.type ?? "")) ? "Milestone" : "Task"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.status ?? "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.owner ?? "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.due_date ? String(r.due_date).slice(0, 10) : "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.estimated_hours !== null && r.estimated_hours !== undefined && r.estimated_hours !== "" ? String(r.estimated_hours) : "—"}</td>
                    </tr>
                  )) : detect.mapped_preview.map((r, i) => (
                    <tr key={i}>
                      <td className="px-3 py-2 font-mono text-ink-soft">{r.project_code ? String(r.project_code) : <span className="text-ink-faint">auto</span>}</td>
                      <td className="px-3 py-2 text-ink">{r.name ?? "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.client ?? "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.status ?? "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.start_date ? String(r.start_date).slice(0, 10) : "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{r.end_date ? String(r.end_date).slice(0, 10) : "—"}</td>
                      <td className="px-3 py-2 text-ink-soft">{(r.bill_codes ?? []).length === 0 ? "—" : (r.bill_codes ?? []).map((b) => `${b.bill_code}${b.rate !== null && b.rate !== "" ? ` @ ${b.rate}` : ""}`).join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Panel>

      <Panel
        title="5. Schedule"
        subtitle="Run this connector by itself, so new tasks and projects arrive without anyone clicking Run."
      >
        <div className="p-5 space-y-4">
          {sourceType !== "http" ? (
            <p className="text-xs text-ink-soft">Only a URL / API connector can run on a schedule. A file has to be uploaded each time, so choose "URL / API" in step 1 to schedule this one.</p>
          ) : (
            <>
              {scheduleNote && <div className="px-4 py-2.5 rounded-md bg-warning-bg text-warning text-xs">{scheduleNote}</div>}
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <div>
                  <label className={label}>Repeat</label>
                  <select value={schedule.frequency} onChange={(e) => setSched({ frequency: e.target.value as ScheduleFrequency })} className={`${selectCls} mt-1`}>
                    {FREQUENCIES.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
                  </select>
                </div>
                {schedule.frequency === "weekly" && (
                  <div>
                    <label className={label}>On</label>
                    <select value={schedule.weekday} onChange={(e) => setSched({ weekday: Number(e.target.value) })} className={`${selectCls} mt-1`}>
                      {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
                    </select>
                  </div>
                )}
                {schedule.frequency === "monthly" && (
                  <div>
                    <label className={label}>On day</label>
                    <select value={schedule.day} onChange={(e) => setSched({ day: Number(e.target.value) })} className={`${selectCls} mt-1`}>
                      {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{ordinal(d)}</option>)}
                    </select>
                  </div>
                )}
                {schedule.frequency === "hourly" && (
                  <div>
                    <label className={label}>Minutes past the hour</label>
                    <input type="number" min={0} max={59} value={Number(schedule.time.slice(3))}
                      onChange={(e) => setSched({ time: `00:${String(Math.min(59, Math.max(0, Number(e.target.value) || 0))).padStart(2, "0")}` })} className={`${input} mt-1`} />
                  </div>
                )}
                {(schedule.frequency === "daily" || schedule.frequency === "weekly" || schedule.frequency === "monthly") && (
                  <>
                    <div>
                      <label className={label}>At</label>
                      <input type="time" value={schedule.time} onChange={(e) => e.target.value && setSched({ time: e.target.value })} className={`${input} mt-1`} />
                    </div>
                    <div>
                      <label className={label}>Time zone</label>
                      <select value={schedule.tz_offset} onChange={(e) => setSched({ tz_offset: Number(e.target.value) })} className={`${selectCls} mt-1`}>
                        {zones.map((z) => <option key={z} value={z}>{offsetLabel(z)}{z === browserOffset() ? " (local)" : z === 0 ? " (UTC)" : ""}</option>)}
                      </select>
                    </div>
                  </>
                )}
              </div>
              <p className="text-xs text-ink-soft">
                {schedule.frequency === "none"
                  ? "It only runs when someone chooses Run now."
                  : `${describeSchedule(schedule)}. The run uses the account that created this connector, so the same organization rules apply. After 5 failed runs in a row it switches itself off and you get a notification.`}
              </p>
              {schedule.frequency !== "none" && schedule.frequency !== "hourly" && (
                <p className="text-[11px] text-ink-faint">The time zone is a fixed offset from UTC, so where clocks change, edit the time twice a year.</p>
              )}
            </>
          )}
        </div>
      </Panel>
    </div>
  );
}
