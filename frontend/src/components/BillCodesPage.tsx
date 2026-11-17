// Bill Codes — superuser-only master data. Create and edit bill codes
// (code + description) and switch each Active / Inactive. There is no delete
// on purpose: deactivate a code instead so anything that referenced it stays
// meaningful. Every write is re-checked server-side (require_superuser).
import { useEffect, useMemo, useState } from "react";
import { FilterTabs, Panel, PlusIcon, SearchInput } from "../lib/ui";
import { ApiError, billCodesApi, organizationsApi, projectsApi, type BillCodeOut, type BillType, type OrganizationOut, type ProjectOut } from "../lib/api";

const TYPE_LABEL: Record<BillType, string> = { billable: "Billable", non_billable: "Non-billable" };

function TypeBadge({ type }: { type: BillType }) {
  return (
    <span
      className={`inline-flex items-center rounded-sm px-2 py-0.5 text-xs font-medium ${
        type === "billable" ? "bg-success-bg text-success" : "bg-paper border border-line text-ink-soft"
      }`}
    >
      {TYPE_LABEL[type]}
    </span>
  );
}

function Toggle({ on, disabled, onChange, label }: { on: boolean; disabled?: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={`relative inline-flex h-5 w-9 flex-shrink-0 items-center rounded-full transition-colors disabled:opacity-50 ${on ? "bg-success" : "bg-line"}`}
    >
      <span className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${on ? "translate-x-4" : "translate-x-0.5"}`} />
    </button>
  );
}

export default function BillCodesPage({ isSuperuser = false, isAdmin = false, userId }: { isSuperuser?: boolean; isAdmin?: boolean; userId?: string }) {
  const [codes, setCodes] = useState<BillCodeOut[] | null>(null);
  // Superuser only: which organization a code belongs to (org admins' codes always go to their own).
  const [orgs, setOrgs] = useState<OrganizationOut[]>([]);
  // Projects a code can be mapped to: an admin picks any project of their organization, a manager their own.
  const [projects, setProjects] = useState<ProjectOut[]>([]);
  const [newProject, setNewProject] = useState("");
  const [newRate, setNewRate] = useState("");
  const [editProject, setEditProject] = useState("");
  const [editRate, setEditRate] = useState("");
  const [editOrg, setEditOrg] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("All");
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  // Add form
  const [newCode, setNewCode] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newType, setNewType] = useState<BillType>("billable");
  const [adding, setAdding] = useState(false);

  // Inline edit
  const [editId, setEditId] = useState<string | null>(null);
  const [editCode, setEditCode] = useState("");
  // The project-derived start of the code (BC-<project code>-) is shown but can't be edited; editCode holds the rest.
  const [editLocked, setEditLocked] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editType, setEditType] = useState<BillType>("billable");

  function reload() {
    billCodesApi
      .list()
      .then(setCodes)
      .catch(() => setError("Couldn't load bill codes."));
  }
  useEffect(reload, []);
  useEffect(() => {
    projectsApi
      .list()
      // Admins and the superuser see every project; a manager their own (not closed ones).
      .then((all) => setProjects(isAdmin || isSuperuser ? all : all.filter((p) => p.manager_id === userId && p.status !== "completed" && p.status !== "archived")))
      .catch(() => {});
  }, [isAdmin, isSuperuser, userId]);
  useEffect(() => {
    if (isSuperuser) organizationsApi.list().then(setOrgs).catch(() => {});
  }, [isSuperuser]);

  function replace(updated: BillCodeOut) {
    setCodes((prev) => (prev ? prev.map((c) => (c.id === updated.id ? updated : c)) : prev));
  }

  async function add() {
    if (!newCode.trim()) return;
    if (!newDesc.trim()) {
      setError("Description is required — say what this code is for.");
      return;
    }
    if (!newProject) {
      setError("Select the project this bill code belongs to.");
      return;
    }
    setAdding(true);
    setError(null);
    try {
      await billCodesApi.create(codePrefix + newCode.trim(), newDesc.trim(), true, newType, null, newProject ? { project_id: newProject, bill_rate: Number(newRate) || 0 } : null);
      setNewCode("");
      setNewDesc("");
      setNewType("billable");
      setNewProject("");
      setNewRate("");
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add that bill code.");
    } finally {
      setAdding(false);
    }
  }

  async function toggle(c: BillCodeOut, next: boolean) {
    setBusyId(c.id);
    setError(null);
    try {
      replace(await billCodesApi.update(c.id, { is_active: next }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update that bill code.");
    } finally {
      setBusyId(null);
    }
  }

  function startEdit(c: BillCodeOut) {
    setEditId(c.id);
    const pc = (projects.find((p) => p.id === c.project_id)?.project_code ?? "").trim();
    const locked = pc ? [`BC-${pc}-`, `${pc}-`].find((pre) => c.code.toUpperCase().startsWith(pre.toUpperCase())) : undefined;
    setEditLocked(locked ? c.code.slice(0, locked.length) : "");
    setEditCode(locked ? c.code.slice(locked.length) : c.code);
    setEditDesc(c.description ?? "");
    setEditType(c.bill_type ?? "billable");
    setEditOrg(c.organization_id ?? "");
    setEditProject(c.project_id ?? "");
    setEditRate(c.bill_rate != null ? String(c.bill_rate) : "");
  }

  // The locked prefix; moving the code to another project re-bases it on that project's code.
  function editPrefix(c: BillCodeOut) {
    if (!editLocked) return "";
    if (editProject && editProject !== (c.project_id ?? "")) {
      const pc = projects.find((p) => p.id === editProject)?.project_code;
      return `BC-${pc ? pc + "-" : ""}`;
    }
    return editLocked;
  }

  async function saveEdit(c: BillCodeOut) {
    if (!editCode.trim()) return;
    setBusyId(c.id);
    setError(null);
    try {
      // description is always sent so it can be cleared ("" → null server-side).
      replace(await billCodesApi.update(c.id, { code: editPrefix(c) + editCode.trim(), description: editDesc.trim(), bill_type: editType, ...(isSuperuser ? { organization_id: editOrg || null } : {}),
        // Only touch the project mapping when it was changed (or a new rate was typed).
        ...(editProject !== (c.project_id ?? "") || (editProject && editRate !== "" && Number(editRate) !== c.bill_rate)
          ? { project_id: editProject || null, ...(editProject && editRate !== "" ? { bill_rate: Number(editRate) || 0 } : {}) }
          : {}) }));
      setEditId(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't save that bill code.");
    } finally {
      setBusyId(null);
    }
  }

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (codes ?? [])
      .filter((c) => filter === "All" || (filter === "Active" ? c.is_active : !c.is_active))
      .filter((c) => !q || c.code.toLowerCase().includes(q) || (c.project_name ?? "").toLowerCase().includes(q) || (c.description ?? "").toLowerCase().includes(q));
  }, [codes, filter, search]);

  const selectedProject = projects.find((p) => p.id === newProject);
  // Every bill code starts with BC-<project code>-; the person types the rest.
  const codePrefix = selectedProject ? `BC-${selectedProject.project_code ? selectedProject.project_code + "-" : ""}` : "BC-";
  const input = "mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";

  return (
    <div className="space-y-4 max-w-6xl">
      <Panel title="Add a bill code" subtitle="Master data used for billing. Hours logged under a non-billable code are not chargeable. Deactivate a code instead of deleting it.">
        <div className="p-5 flex flex-wrap items-end gap-3">
          <div className="w-64">
            <label className="text-[11px] font-medium text-ink-soft">Project *</label>
            <select value={newProject} onChange={(e) => { setNewProject(e.target.value); setNewCode(""); }} className={input}>
              <option value="">Select a project…</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.project_code ? `${p.project_code} · ${p.name}` : p.name}
                </option>
              ))}
            </select>
          </div>
          <div className="w-72">
            <label className="text-[11px] font-medium text-ink-soft">Bill code *</label>
            <div className={`${input} flex items-center overflow-hidden p-0 ${newProject ? "" : "opacity-50"}`}>
              <span className="pl-2.5 pr-1 font-mono text-sm text-ink-soft whitespace-nowrap select-none">{codePrefix}</span>
              <input
                value={newCode}
                onChange={(e) => setNewCode(e.target.value.replace(/\s/g, ""))}
                onKeyDown={(e) => e.key === "Enter" && add()}
                disabled={!newProject}
                placeholder={newProject ? "DEV" : "Select a project first"}
                aria-label="Bill code suffix"
                className="flex-1 min-w-0 h-full bg-transparent px-1 text-sm font-mono text-ink outline-none"
              />
            </div>
          </div>
          <div className="flex-1 min-w-[220px]">
            <label className="text-[11px] font-medium text-ink-soft">Description *</label>
            <input
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && add()}
              placeholder="What this code is for"
              className={input}
            />
          </div>
          <div className="w-28">
            <label className="text-[11px] font-medium text-ink-soft">Bill rate</label>
            <input
              type="number" min={0} step="0.01" value={newRate} onChange={(e) => setNewRate(e.target.value)}
              disabled={!newProject} placeholder={newProject ? "0" : "Pick a project"}
              title={newProject ? undefined : "A bill rate belongs to a project, so pick a project first"}
              className={`${input} disabled:opacity-50`}
            />
          </div>
          <div className="w-40">
            <label className="text-[11px] font-medium text-ink-soft">Type</label>
            <select value={newType} onChange={(e) => setNewType(e.target.value as BillType)} className={input}>
              <option value="billable">Billable</option>
              <option value="non_billable">Non-billable</option>
            </select>
          </div>
          <button
            onClick={add}
            disabled={adding || !newCode.trim() || !newDesc.trim() || !newProject}
            className="h-9 px-4 inline-flex items-center gap-1.5 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
          >
            <PlusIcon size={12} />
            {adding ? "Adding…" : "Add"}
          </button>
        </div>
        {error && <div className="px-5 pb-4 text-sm text-danger">{error}</div>}
      </Panel>

      <Panel
        title="Bill codes"
        right={
          <div className="flex flex-wrap items-center gap-2">
            <FilterTabs options={["All", "Active", "Inactive"]} value={filter} onChange={setFilter} />
            <SearchInput value={search} onChange={setSearch} placeholder="Search codes or projects" />
          </div>
        }
      >
        {!codes && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
        {codes && visible.length === 0 && (
          <div className="px-5 py-8 text-center text-sm text-ink-soft">
            {codes.length === 0 ? "No bill codes yet — add the first one above." : "No bill codes match."}
          </div>
        )}
        {codes && visible.length > 0 && (
          <div className="divide-y divide-line">
            <div className="hidden sm:grid grid-cols-[14rem_1fr_13rem_6rem_8rem_7rem_6rem] gap-3 px-5 py-2 text-[11px] font-medium text-ink-faint">
              <span>Bill code</span>
              <span>Description</span>
              <span>Project</span>
              <span>Bill rate</span>
              <span>Type</span>
              <span>Status</span>
              <span />
            </div>
            {visible.map((c) => {
              const editing = editId === c.id;
              return (
                <div key={c.id} className="grid sm:grid-cols-[14rem_1fr_13rem_6rem_8rem_7rem_6rem] items-center gap-3 px-5 py-3">
                  {editing ? (
                    <>
                      <div className="flex items-center h-8 rounded-md border border-line bg-surface overflow-hidden min-w-0">
                        {editLocked && (
                          <span className="pl-2 pr-0.5 text-sm font-mono text-ink-soft whitespace-nowrap select-none" title="The project prefix can't be edited">
                            {editPrefix(c)}
                          </span>
                        )}
                        <input
                          value={editCode}
                          onChange={(e) => setEditCode(editLocked ? e.target.value.replace(/\s/g, "") : e.target.value)}
                          aria-label="Bill code"
                          className="flex-1 min-w-0 h-full bg-transparent px-1.5 text-sm font-mono text-ink outline-none"
                        />
                      </div>
                      <div className="flex flex-col gap-1.5">
                        <input
                          value={editDesc}
                          onChange={(e) => setEditDesc(e.target.value)}
                          onKeyDown={(e) => e.key === "Enter" && saveEdit(c)}
                          placeholder="Description"
                          className="h-8 px-2 rounded-md border border-line text-sm bg-surface text-ink"
                        />
                        {isSuperuser && (
                          <select value={editOrg} onChange={(e) => setEditOrg(e.target.value)} className="h-8 px-2 rounded-md border border-line text-sm bg-surface text-ink" aria-label="Organization">
                            <option value="">No organization yet</option>
                            {orgs.map((o) => (
                              <option key={o.id} value={o.id}>
                                {o.name}
                              </option>
                            ))}
                          </select>
                        )}
                      </div>
                    </>
                  ) : (
                    <>
                      <span className={`text-sm font-mono font-semibold ${c.is_active ? "text-ink" : "text-ink-faint"}`}>{c.code}</span>
                      <span className={`text-sm ${c.is_active ? "text-ink-soft" : "text-ink-faint"}`}>
                        {c.description || "—"}
                        {isSuperuser && (
                          <span className="block text-[11px] text-ink-faint">{c.organization_name ?? "No organization yet"}</span>
                        )}
                      </span>
                    </>
                  )}
                  {editing ? (
                    <div className="flex flex-col gap-1.5 min-w-0">
                      <select value={editProject} onChange={(e) => setEditProject(e.target.value)} className="h-8 px-2 rounded-md border border-line text-sm bg-surface text-ink" aria-label="Project">
                        <option value="">Not mapped to a project</option>
                        {c.project_id && !projects.some((p) => p.id === c.project_id) && <option value={c.project_id}>{c.project_name}</option>}
                        {projects.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  ) : (
                    <span className={`text-sm truncate ${c.project_name ? "text-ink" : "text-ink-faint"}`} title={c.project_name ?? "Not assigned to a project"}>
                      {c.project_name || "Unassigned"}
                    </span>
                  )}
                  {editing ? (
                    <input
                      type="number" min={0} step="0.01" value={editRate} onChange={(e) => setEditRate(e.target.value)}
                      disabled={!editProject} placeholder={editProject ? "0" : "—"} aria-label="Bill rate"
                      title={editProject ? undefined : "Pick a project to set a bill rate"}
                      className="h-8 w-full px-2 rounded-md border border-line text-sm font-mono bg-surface text-ink disabled:opacity-50"
                    />
                  ) : (
                    <span className={`text-sm font-mono tabular-nums ${c.bill_rate != null ? "text-ink" : "text-ink-faint"}`}>
                      {c.bill_rate != null ? c.bill_rate.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"}
                    </span>
                  )}
                  {editing ? (
                    <select value={editType} onChange={(e) => setEditType(e.target.value as BillType)} className="h-8 px-2 rounded-md border border-line text-sm bg-surface text-ink">
                      <option value="billable">Billable</option>
                      <option value="non_billable">Non-billable</option>
                    </select>
                  ) : (
                    <div>
                      <TypeBadge type={c.bill_type ?? "billable"} />
                    </div>
                  )}
                  <div className="flex items-center gap-2">
                    <Toggle on={c.is_active} disabled={busyId === c.id} onChange={(v) => toggle(c, v)} label={`${c.code} active`} />
                    <span className={`text-xs ${c.is_active ? "text-success" : "text-ink-faint"}`}>{c.is_active ? "Active" : "Inactive"}</span>
                  </div>
                  <div className="flex justify-end gap-2">
                    {editing ? (
                      <>
                        <button
                          onClick={() => saveEdit(c)}
                          disabled={busyId === c.id || !editCode.trim() || !editDesc.trim()}
                          className="h-8 px-3 rounded-md bg-primary text-primary-foreground text-xs font-semibold disabled:opacity-50"
                        >
                          Save
                        </button>
                        <button onClick={() => setEditId(null)} className="h-8 px-2 text-xs text-ink-soft hover:text-ink">
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        onClick={() => startEdit(c)}
                        className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-paper hover:text-ink"
                      >
                        Edit
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Panel>
    </div>
  );
}
