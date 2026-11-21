import { useEffect, useRef, useState } from "react";
import { Avatar, StatusBadge, SearchInput, FilterTabs, PlusIcon, XIcon, Panel } from "../lib/ui";
import {
  ApiError,
  organizationsApi,
  projectsApi,
  usersApi,
  type OrganizationOut,
  type ProjectMember,
  type ProjectOut,
  type ProjectStatus,
  type User,
} from "../lib/api";
import { capitalize, formatHours } from "../lib/format";
import { nameProblem, textProblem } from "../lib/inputGuard";
import ImportProjectsPanel from "./ImportProjectsPanel";
import { useFeature } from "../lib/ui";
import ProjectBillCodesEditor, {
  ProjectBillCodesReadOnly,
  billRowsPayload,
  billRowsValid,
  type BillCodeRow,
} from "./ProjectBillCodesEditor";
import type { ProjectBillCodeOut } from "../lib/api";

const FILTERS = ["All", "Active", "Completed", "Archived"];
const STATUS_OPTIONS: ProjectStatus[] = ["active", "completed", "archived"];

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const [y, m, d] = iso.split("-").map(Number);
  const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${monthNames[m - 1]} ${d}, ${y}`;
}

export default function ProjectsPage({
  role,
  isSuperuser = false,
  currentUserId,
}: {
  role: "employee" | "manager";
  /** Gates whether the project list is org-wide (superuser) or restricted
   * to the caller's own projects (a regular manager) — see reload() below. */
  isSuperuser?: boolean;
  /** Lets a manager edit bill codes & rates on the projects they manage. */
  currentUserId?: string;
}) {
  const [filter, setFilter] = useState("All");
  const [search, setSearch] = useState("");
  const [projects, setProjects] = useState<ProjectOut[] | null>(null);
  const [managers, setManagers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const importEnabled = useFeature("project_import");
  const [addMenu, setAddMenu] = useState(false);
  const [newCode, setNewCode] = useState("");
  const [newName, setNewName] = useState("");
  const [newClient, setNewClient] = useState("");
  const [newManagerId, setNewManagerId] = useState("");
  const [newOrganizationId, setNewOrganizationId] = useState("");
  const [organizations, setOrganizations] = useState<OrganizationOut[]>([]);
  // When only one organization is open to this person (an Admin's own), a new project always belongs to it:
  // it is shown read-only at the top of the form instead of being picked.
  const activeOrgs = organizations.filter((o) => o.is_active);
  const orgLocked = activeOrgs.length === 1;
  const [newStartDate, setNewStartDate] = useState("");
  const [newEndDate, setNewEndDate] = useState("");
  const [newBillHours, setNewBillHours] = useState("8");
  const [newBillRows, setNewBillRows] = useState<BillCodeRow[]>([]);
  const [creating, setCreating] = useState(false);
  const editSectionRef = useRef<HTMLDivElement>(null);

  const [statusUpdatingId, setStatusUpdatingId] = useState<string | null>(null);

  // Edit modal — project details + the list of currently assigned
  // employees (with a way to remove one), opened via the "Edit" button.
  const [detailProject, setDetailProject] = useState<ProjectOut | null>(null);
  const [detailCode, setDetailCode] = useState("");
  const [detailName, setDetailName] = useState("");
  const [detailClient, setDetailClient] = useState("");
  const [detailManagerId, setDetailManagerId] = useState("");
  const [detailOrganizationId, setDetailOrganizationId] = useState("");
  const [detailStartDate, setDetailStartDate] = useState("");
  const [detailEndDate, setDetailEndDate] = useState("");
  const [detailBillHours, setDetailBillHours] = useState("8");
  const [detailMembers, setDetailMembers] = useState<ProjectMember[] | null>(null);
  // Bill codes on the project being edited: editable rows for a superuser,
  // plain read-only list for a manager. null until loaded.
  const [detailBillRows, setDetailBillRows] = useState<BillCodeRow[] | null>(null);
  const [detailBillItems, setDetailBillItems] = useState<ProjectBillCodeOut[] | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [savingDetail, setSavingDetail] = useState(false);
  const [memberBusyId, setMemberBusyId] = useState<string | null>(null);

  // Admins, or the manager of the open project, may edit its bill codes & rates.
  const canEditBillCodes =
    isSuperuser || (role === "manager" && !!detailProject && !!currentUserId && detailProject.manager_id === currentUserId);

  function reload() {
    // Employees only ever see projects they're currently assigned to, or
    // were assigned to in the past (so history stays visible even after a
    // manager unassigns them). A regular manager only sees projects they
    // manage or are a member of. Only a superuser sees every project in
    // the org — re-checked server-side too (list_projects only restricts
    // when `mine` is actually passed, so nothing here needs the backend
    // to trust the caller's role).
    const params =
      role === "employee"
        ? { mine: true, history: true }
        : isSuperuser
        ? undefined
        : { mine: true };
    projectsApi
      .list(params)
      .then(setProjects)
      .catch(() => setError("Couldn't load projects."));
  }

  useEffect(reload, [isSuperuser]);

  // Organizations (master data) a superuser can place a project in.
  useEffect(() => {
    if (!isSuperuser) return;
    organizationsApi.list().then(setOrganizations).catch(() => {});
  }, [isSuperuser]);

  // New Project: pick up the one organization automatically, and fetch the project code that belongs to it.
  useEffect(() => {
    if (!showAdd || !orgLocked || newOrganizationId) return;
    const only = activeOrgs[0];
    setNewOrganizationId(only.id);
    projectsApi.nextCode(only.id).then(setNewCode).catch(() => setNewCode(""));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showAdd, organizations, newOrganizationId]);

  useEffect(() => {
    if (role !== "manager") return;
    usersApi
      .list("manager")
      .then(setManagers)
      .catch(() => {
        // Non-fatal — the manager select just stays empty.
      });
  }, [role]);

  // Billable hours per day: a number above 0 and up to 24 (e.g. 8 or 9); null if not valid.
  function billHoursValue(v: string): number | null {
    const n = Number(v);
    return v.trim() !== "" && Number.isFinite(n) && n > 0 && n <= 24 ? n : null;
  }

  async function handleCreate() {
    if (!newName.trim()) return;
    setCreating(true);
    try {
      await projectsApi.create({
        name: newName.trim(),
        client_name: newClient.trim() || undefined,
        manager_id: newManagerId || undefined,
        organization_id: newOrganizationId || undefined,
        start_date: newStartDate || undefined,
        end_date: newEndDate || undefined,
        bill_hours: billHoursValue(newBillHours) ?? undefined,
        bill_codes: newBillRows.length > 0 ? billRowsPayload(newBillRows) : undefined,
      });
      setNewBillRows([]);
      setNewCode("");
      setNewName("");
      setNewClient("");
      setNewManagerId("");
      setNewOrganizationId("");
      setNewStartDate("");
      setNewBillHours("8");
      setNewEndDate("");
      setShowAdd(false);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create project.");
    } finally {
      setCreating(false);
    }
  }

  // Bring the inline edit section into view when it opens.
  useEffect(() => {
    if (detailProject) editSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [detailProject]);

  function openDetail(p: ProjectOut) {
    setDetailProject(p);
    setDetailCode(p.project_code ?? "");
    setDetailName(p.name);
    setDetailClient(p.client_name ?? "");
    setDetailManagerId(p.manager_id ?? "");
    setDetailOrganizationId(p.organization_id ?? "");
    setDetailStartDate(p.start_date ?? "");
    setDetailEndDate(p.end_date ?? "");
    setDetailBillHours(String(p.bill_hours ?? 8));
    setDetailError(null);
    setDetailMembers(null);
    projectsApi
      .listMembers(p.id)
      .then(setDetailMembers)
      .catch(() => setDetailError("Couldn't load assigned employees."));
    setDetailBillRows(null);
    setDetailBillItems(null);
    projectsApi
      .listBillCodes(p.id)
      .then((items) => {
        setDetailBillItems(items);
        setDetailBillRows(
          items.map((b) => ({ bill_code_id: b.bill_code_id, code: b.code, description: b.description, bill_type: b.bill_type, role_id: b.role_id ?? "", rate: String(b.bill_rate), overtime_enabled: !!b.overtime_enabled, overtime_percent: b.overtime_percent != null ? String(b.overtime_percent) : "" }))
        );
      })
      .catch(() => setDetailError("Couldn't load bill codes."));
  }

  function closeDetail() {
    setDetailProject(null);
    setDetailMembers(null);
  }

  async function handleSaveDetail() {
    if (!detailProject || !detailName.trim()) return;
    setSavingDetail(true);
    setDetailError(null);
    try {
      await projectsApi.update(detailProject.id, {
        name: detailName.trim(),
        client_name: detailClient.trim() || null,
        manager_id: detailManagerId || null,
        ...(isSuperuser ? { organization_id: detailOrganizationId || null } : {}),
        start_date: detailStartDate || null,
        end_date: detailEndDate || null,
        bill_hours: billHoursValue(detailBillHours) ?? undefined,
      });
      if (canEditBillCodes && detailBillRows) {
        await projectsApi.setBillCodes(detailProject.id, billRowsPayload(detailBillRows));
      }
      closeDetail();
      reload();
    } catch (e) {
      setDetailError(e instanceof ApiError ? e.message : "Couldn't save changes.");
    } finally {
      setSavingDetail(false);
    }
  }

  async function handleRemoveMember(userId: string) {
    if (!detailProject) return;
    setMemberBusyId(userId);
    setDetailError(null);
    try {
      await projectsApi.removeMember(detailProject.id, userId);
      setDetailMembers((prev) => (prev ? prev.filter((m) => m.id !== userId) : prev));
      reload();
    } catch (e) {
      setDetailError(e instanceof ApiError ? e.message : "Couldn't remove that employee.");
    } finally {
      setMemberBusyId(null);
    }
  }

  async function handleStatusChange(projectId: string, status: ProjectStatus) {
    setStatusUpdatingId(projectId);
    try {
      await projectsApi.update(projectId, { status });
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update status.");
    } finally {
      setStatusUpdatingId(null);
    }
  }

  if (error && !projects) {
    return <div className="max-w-5xl mx-auto text-sm text-danger">{error}</div>;
  }
  if (!projects) {
    return <div className="max-w-5xl mx-auto text-sm text-ink-soft">Loading…</div>;
  }

  // Typed text is checked as people type (the server checks again): no scripts or HTML in names.
  // Names: only letters, numbers, spaces, _ and -. When EDITING, that rule applies to a name that is being changed,
  // so older projects such as "Billing (T&M)" can still be edited and saved without renaming them.
  const newNameProblem = newName ? nameProblem(newName, "Project name") : null;
  const newClientProblem = newClient ? nameProblem(newClient, "Client name") : null;
  const detailNameProblem = detailName
    ? detailProject && detailName === detailProject.name ? textProblem(detailName, "Project name") : nameProblem(detailName, "Project name")
    : null;
  const detailClientProblem = detailClient
    ? detailProject && detailClient === (detailProject.client_name ?? "") ? textProblem(detailClient, "Client name") : nameProblem(detailClient, "Client name")
    : null;
  // New Project: name, start date, end date and bill hours are required; Create stays disabled until they are valid.
  const newEndBeforeStart = !!newStartDate && !!newEndDate && newEndDate < newStartDate;
  const newHoursOk = billHoursValue(newBillHours) !== null;
  const newFormValid =
    !!newName.trim() && !newNameProblem && !newClientProblem && !!newStartDate && !!newEndDate && !newEndBeforeStart && newHoursOk && billRowsValid(newBillRows);
  const fieldCls = (bad: boolean, h: string) =>
    `${h} rounded-md border text-sm text-ink focus:outline-none transition-all ${bad ? "border-danger focus:border-danger" : "border-line focus:border-primary"}`;

  const filtered = projects.filter(
    (p) => (filter === "All" || capitalize(p.status) === filter) && (p.name.toLowerCase().includes(search.toLowerCase()) || (p.project_code ?? "").toLowerCase().includes(search.toLowerCase()))
  );

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink-soft">{projects.filter((p) => p.status === "active").length} active projects</p>
        {/* Admins and managers can add or import projects. A manager's projects
            always land in their own organization with themselves as manager;
            organization, manager and bill codes are admin-only fields. */}
        {(isSuperuser || role === "manager") && (
          <div className="relative">
            <button
              onClick={() => setAddMenu((v) => !v)}
              onBlur={() => setTimeout(() => setAddMenu(false), 150)}
              aria-haspopup="menu"
              aria-expanded={addMenu}
              className="flex items-center gap-2 h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors"
            >
              <PlusIcon />
              Add Project
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
            </button>
            {addMenu && (
              <div role="menu" className="absolute right-0 mt-1 w-52 z-20 rounded-md border border-line bg-surface shadow-lg py-1">
                <button
                  role="menuitem"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => {
                    setAddMenu(false);
                    setShowImport(false);
                    setShowAdd(true);
                    setNewOrganizationId(""); // re-picked below (one organization) or by the person (several)
                    if (!orgLocked) projectsApi.nextCode().then(setNewCode).catch(() => setNewCode(""));
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-ink hover:bg-paper"
                >
                  Add project
                </button>
                {importEnabled && (
                  <button
                    role="menuitem"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => { setAddMenu(false); setShowAdd(false); setShowImport(true); }}
                    className="w-full text-left px-3 py-2 text-sm text-ink hover:bg-paper"
                  >
                    Import projects (.xlsx / .csv)
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {error && (
        <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">{error}</div>
      )}

      <div className="flex flex-wrap gap-3 items-center">
        <SearchInput value={search} onChange={setSearch} placeholder="Search projects..." className="w-56" />
        <FilterTabs options={FILTERS} value={filter} onChange={setFilter} />
      </div>

      {showImport && <ImportProjectsPanel onClose={() => setShowImport(false)} onImported={reload} />}

      {showAdd && (
        <div className="bg-surface border border-line rounded-lg p-5 space-y-3">
          <h3 className="text-sm font-semibold text-ink">New Project</h3>
          <div className="grid sm:grid-cols-2 gap-3">
            {isSuperuser && (
              <label className="flex flex-col gap-1 text-xs text-ink-soft sm:col-span-2">
                Organization
                {orgLocked ? (
                  <input
                    value={activeOrgs[0].name}
                    readOnly
                    aria-readonly
                    className="h-10 px-3 rounded-md border border-line bg-line/40 text-sm text-ink-soft cursor-not-allowed focus:outline-none"
                  />
                ) : (
                  <select
                    value={newOrganizationId}
                    onChange={(e) => { setNewOrganizationId(e.target.value); projectsApi.nextCode(e.target.value || undefined).then(setNewCode).catch(() => setNewCode("")); }}
                    className="h-10 px-3 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all bg-surface"
                  >
                    <option value="">No organization</option>
                    {activeOrgs.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                )}
                <span className="text-[11px] text-ink-faint">
                  {orgLocked ? "The project belongs to your organization. It can't be changed here." : "The organization the project belongs to; its code sets the project code prefix."}
                </span>
              </label>
            )}
            <label className="flex flex-col gap-1 text-xs text-ink-soft sm:col-span-2">
              Project code
              <input
                value={newCode}
                readOnly
                aria-readonly
                placeholder="Generated automatically"
                className="h-10 px-3 rounded-md border border-line bg-line/40 text-sm text-ink-soft font-mono cursor-not-allowed focus:outline-none"
              />
              <span className="text-[11px] text-ink-faint">Generated automatically from the organization code. It can't be edited.</span>
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              <span>Project name <span className="text-danger">*</span></span>
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                aria-invalid={!!newNameProblem}
                aria-required
                className={`${fieldCls(!!newNameProblem, "h-10")} px-3`}
              />
              {newNameProblem ? (
                <span className="text-[11px] text-danger">{newNameProblem}</span>
              ) : (
                <span className="text-[11px] text-ink-faint">Letters, numbers, spaces and . &amp; _ - only.</span>
              )}
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              <span>Client name</span>
              <input
                value={newClient}
                onChange={(e) => setNewClient(e.target.value)}
                aria-invalid={!!newClientProblem}
                className={`${fieldCls(!!newClientProblem, "h-10")} px-3`}
              />
              {newClientProblem ? (
                <span className="text-[11px] text-danger">{newClientProblem}</span>
              ) : (
                <span className="text-[11px] text-ink-faint">Letters, numbers, spaces and . &amp; _ - only.</span>
              )}
            </label>
            {isSuperuser && (
              <label className="flex flex-col gap-1 text-xs text-ink-soft">
                Manager
                <select
                  value={newManagerId}
                  onChange={(e) => setNewManagerId(e.target.value)}
                  className="h-10 px-3 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all bg-surface"
                >
                  <option value="">Defaults to you</option>
                  {managers.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.full_name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              <span>Start date <span className="text-danger">*</span></span>
              <input
                type="date"
                required
                value={newStartDate}
                onChange={(e) => setNewStartDate(e.target.value)}
                className={`${fieldCls(false, "h-10")} px-3`}
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              <span>End date <span className="text-danger">*</span></span>
              <input
                type="date"
                required
                min={newStartDate || undefined}
                value={newEndDate}
                onChange={(e) => setNewEndDate(e.target.value)}
                aria-invalid={newEndBeforeStart}
                className={`${fieldCls(newEndBeforeStart, "h-10")} px-3`}
              />
              {newEndBeforeStart && <span className="text-[11px] text-danger">End date can't be before the start date.</span>}
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              <span>Bill hours (per day) <span className="text-danger">*</span></span>
              <input
                type="number"
                required
                min={0.5}
                max={24}
                step={0.5}
                value={newBillHours}
                onChange={(e) => setNewBillHours(e.target.value)}
                placeholder="8"
                aria-invalid={!newHoursOk}
                className={`${fieldCls(!newHoursOk, "h-10")} px-3`}
              />
              {!newHoursOk && <span className="text-[11px] text-danger">Enter hours above 0 and up to 24.</span>}
            </label>
          </div>
          {(
          <div className="space-y-2 pt-1">
            <h4 className="text-xs font-semibold text-ink-soft uppercase tracking-wide">Bill codes &amp; rates</h4>
            <p className="text-[11px] text-ink-faint">
              Each bill code carries a rate specific to this project, and a code can belong to only one project.
            </p>
            <ProjectBillCodesEditor rows={newBillRows} onChange={setNewBillRows} organizationId={newOrganizationId || undefined} />
          </div>
          )}
          <div className="flex gap-2">
            <button
              onClick={handleCreate}
              disabled={creating || !newFormValid}
              className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-50"
            >
              Create
            </button>
            <button
              onClick={() => setShowAdd(false)}
              className="h-9 px-4 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {detailProject && (
        <div ref={editSectionRef} className="bg-surface border border-line rounded-lg">
          <div className="flex flex-col">
            <div className="px-5 pt-5 pb-4 flex-shrink-0 flex items-start justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-ink mb-1">Edit project — {detailProject.name}</h3>
                <p className="text-xs text-ink-soft leading-relaxed">Project details and assigned employees.</p>
              </div>
              <button onClick={closeDetail} className="text-ink-faint hover:text-ink p-1 flex-shrink-0" aria-label="Close">
                <XIcon size={16} />
              </button>
            </div>

            <div className="px-5 space-y-4">
              {detailError && <div className="text-xs text-danger">{detailError}</div>}

              <div className="grid sm:grid-cols-2 gap-3">
                <label className="flex flex-col gap-1 text-xs text-ink-soft sm:col-span-2">
                  Project code
                  <input
                    value={detailCode}
                    readOnly
                    aria-readonly
                    className="h-9 px-2.5 rounded-md border border-line bg-line/40 text-sm text-ink-soft font-mono cursor-not-allowed focus:outline-none"
                  />
                </label>
                <label className="flex flex-col gap-1 text-xs text-ink-soft sm:col-span-2">
                  Project name
                  <input
                    value={detailName}
                    onChange={(e) => setDetailName(e.target.value)}
                    aria-invalid={!!detailNameProblem}
                    className={`${fieldCls(!!detailNameProblem, "h-9")} px-2.5`}
                  />
                  {detailNameProblem && <span className="text-[11px] text-danger">{detailNameProblem}</span>}
                </label>
                <label className="flex flex-col gap-1 text-xs text-ink-soft">
                  Client
                  <input
                    value={detailClient}
                    onChange={(e) => setDetailClient(e.target.value)}
                    placeholder="Client"
                    aria-invalid={!!detailClientProblem}
                    className={`${fieldCls(!!detailClientProblem, "h-9")} px-2.5`}
                  />
                  {detailClientProblem && <span className="text-[11px] text-danger">{detailClientProblem}</span>}
                </label>
                <label className="flex flex-col gap-1 text-xs text-ink-soft">
                  Organization
                  {isSuperuser ? (
                    <select
                      value={detailOrganizationId}
                      onChange={(e) => setDetailOrganizationId(e.target.value)}
                      className="h-9 px-2.5 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all bg-surface"
                    >
                      <option value="">—</option>
                      {organizations
                        .filter((o) => o.is_active || o.id === detailProject.organization_id)
                        .map((o) => (
                          <option key={o.id} value={o.id}>
                            {o.name}
                            {o.is_active ? "" : " (inactive)"}
                          </option>
                        ))}
                    </select>
                  ) : (
                    <p className="h-9 flex items-center text-sm text-ink-soft px-0.5">{detailProject.organization_name ?? "—"}</p>
                  )}
                </label>
                <label className="flex flex-col gap-1 text-xs text-ink-soft">
                  Manager
                  {isSuperuser ? (
                    <select
                      value={detailManagerId}
                      onChange={(e) => setDetailManagerId(e.target.value)}
                      className="h-9 px-2.5 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all bg-surface"
                    >
                      <option value="">—</option>
                      {managers.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.full_name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <p
                      className="h-9 flex items-center text-sm text-ink-soft px-0.5"
                      title="Reassigning a project's manager is a Superuser-only action."
                    >
                      {detailProject.manager_name ?? "—"}
                    </p>
                  )}
                </label>
                <label className="flex flex-col gap-1 text-xs text-ink-soft">
                  Start date
                  <input
                    type="date"
                    value={detailStartDate}
                    onChange={(e) => setDetailStartDate(e.target.value)}
                    className="h-9 px-2.5 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all"
                  />
                </label>
                <label className="flex flex-col gap-1 text-xs text-ink-soft">
                  End date
                  <input
                    type="date"
                    value={detailEndDate}
                    onChange={(e) => setDetailEndDate(e.target.value)}
                    className="h-9 px-2.5 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all"
                  />
                </label>
                <label className="flex flex-col gap-1 text-xs text-ink-soft">
                  Bill hours (per day)
                  <input
                    type="number"
                    min={0.5}
                    max={24}
                    step={0.5}
                    value={detailBillHours}
                    onChange={(e) => setDetailBillHours(e.target.value)}
                    placeholder="8"
                    className="h-9 px-2.5 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all"
                  />
                </label>
              </div>

              <div>
                <h4 className="text-xs font-semibold text-ink-soft uppercase tracking-wide mb-2">Bill codes &amp; rates</h4>
                {canEditBillCodes ? (
                  detailBillRows ? (
                    <ProjectBillCodesEditor rows={detailBillRows} onChange={setDetailBillRows} projectId={detailProject.id} organizationId={detailOrganizationId || detailProject.organization_id} />
                  ) : (
                    <p className="text-sm text-ink-soft py-1">Loading…</p>
                  )
                ) : detailBillItems ? (
                  <ProjectBillCodesReadOnly items={detailBillItems} organizationId={detailProject.organization_id} />
                ) : (
                  <p className="text-sm text-ink-soft py-1">Loading…</p>
                )}
              </div>

              <div>
                <h4 className="text-xs font-semibold text-ink-soft uppercase tracking-wide mb-2">Assigned employees</h4>
                {!detailMembers && <p className="text-sm text-ink-soft py-2">Loading…</p>}
                {detailMembers && detailMembers.length === 0 && (
                  <p className="text-sm text-ink-soft py-2">No one is assigned to this project yet.</p>
                )}
                {detailMembers && detailMembers.length > 0 && (
                  <div className="space-y-1">
                    {detailMembers.map((m) => (
                      <div key={m.id} className="flex items-center gap-2.5 py-1.5">
                        <Avatar name={m.full_name} size={26} />
                        <span className="text-sm text-ink flex-1 min-w-0 truncate">
                          {m.full_name} <span className="text-ink-soft">· {m.email}</span>
                        </span>
                        <button
                          onClick={() => handleRemoveMember(m.id)}
                          disabled={memberBusyId === m.id}
                          className="text-ink-faint hover:text-danger p-0.5 disabled:opacity-40"
                          aria-label={`Remove ${m.full_name}`}
                        >
                          <XIcon size={12} />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="flex justify-end gap-3 px-5 py-4 border-t border-line mt-4">
              <button
                onClick={closeDetail}
                className="h-9 px-5 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveDetail}
                disabled={savingDetail || !detailName.trim() || !!detailNameProblem || !!detailClientProblem || billHoursValue(detailBillHours) === null || (canEditBillCodes && !!detailBillRows && !billRowsValid(detailBillRows))}
                className="h-9 px-5 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-50"
              >
                {savingDetail ? "Saving…" : "Save changes"}
              </button>
            </div>
          </div>
        </div>
      )}

      <Panel>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-line bg-paper">
                {[
                  "Code",
                  "Project Name",
                  "Client",
                  "Manager",
                  "Status",
                  "Start Date",
                  "End Date",
                  "Total Hours",
                  ...(role === "manager" ? ["Actions"] : []),
                ].map((h) => (
                  <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.map((p) => (
                <tr key={p.id} className="border-b border-line last:border-0 hover:bg-paper transition-colors">
                  <td className="px-5 py-3.5 text-xs font-mono text-ink-soft whitespace-nowrap">{p.project_code ?? "—"}</td>
                  <td className="px-5 py-3.5">
                    <p className="text-sm font-semibold text-ink">{p.name}</p>
                  </td>
                  <td className="px-5 py-3.5 text-sm text-ink-soft">{p.client_name ?? "—"}</td>
                  <td className="px-5 py-3.5 text-sm text-ink-soft">{p.manager_name ?? "—"}</td>
                  <td className="px-5 py-3.5">
                    {role === "manager" ? (
                      <select
                        value={p.status}
                        disabled={statusUpdatingId === p.id}
                        onChange={(e) => handleStatusChange(p.id, e.target.value as ProjectStatus)}
                        className="h-8 px-2 rounded-md border border-line text-xs text-ink focus:outline-none focus:border-primary transition-all bg-surface disabled:opacity-50"
                      >
                        {STATUS_OPTIONS.map((s) => (
                          <option key={s} value={s}>
                            {capitalize(s)}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <StatusBadge status={capitalize(p.status)} />
                    )}
                  </td>
                  <td className="px-5 py-3.5 text-sm text-ink-soft font-mono tabular-nums">{formatDate(p.start_date)}</td>
                  <td className="px-5 py-3.5 text-sm text-ink-soft font-mono tabular-nums">{formatDate(p.end_date)}</td>
                  <td className="px-5 py-3.5 text-sm font-semibold text-ink font-mono tabular-nums">{formatHours(p.total_hours)}h</td>
                  {role === "manager" && (
                    <td className="px-5 py-3.5">
                      <div className="flex gap-1.5">
                        <button
                          onClick={() => openDetail(p)}
                          className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-surface transition-colors"
                        >
                          Edit
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={role === "manager" ? 8 : 7} className="px-5 py-12 text-center">
                    <p className="text-sm text-ink-soft">No projects found.</p>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>

    </div>
  );
}
