// Project Assignment — Admin (any project) or a manager (only the projects they manage,
// via `managerId`). Create an assignment: pick a project,
// a user, a project role and a start/end date. The bill code (and rate) that
// is mapped to that role on the project is applied automatically. The
// assignment's end date must be before the project's end date.
//
// Roles are mapped to bill codes in the project's Edit dialog (Projects
// page). Reassigning a project's manager now lives in that same dialog.
import { useEffect, useMemo, useState } from "react";
import { Panel, XIcon } from "../lib/ui";
import {
  ApiError,
  assignmentsApi,
  projectsApi,
  usersApi,
  type AssignmentOut,
  type ProjectBillCodeOut,
  type ProjectOut,
  type User,
} from "../lib/api";
import { formatCurrency } from "../lib/format";

/** ISO date string one day before `iso` (used as the latest allowed assignment end). */
function dayBefore(iso: string): string {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

const inputCls = "h-9 w-full rounded-md border border-line bg-surface px-2.5 text-sm text-ink disabled:opacity-50";

export default function ProjectAssignmentPage({ managerId }: { managerId?: string } = {}) {
  const [projects, setProjects] = useState<ProjectOut[] | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [assignments, setAssignments] = useState<AssignmentOut[] | null>(null);
  const [projectBills, setProjectBills] = useState<ProjectBillCodeOut[] | null>(null);

  const [projectId, setProjectId] = useState("");
  const [userId, setUserId] = useState("");
  const [roleId, setRoleId] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // The list only ever shows the selected project's assignments.
  function reloadAssignments(forProject: string = projectId) {
    if (!forProject) {
      setAssignments(null);
      return;
    }
    const request = managerId
      ? assignmentsApi.managed().then((all) => all.filter((a) => a.project_id === forProject))
      : assignmentsApi.list(forProject);
    request.then(setAssignments).catch(() => setError("Couldn't load assignments."));
  }

  useEffect(() => {
    projectsApi
      .list()
      .then((all) => setProjects(managerId ? all.filter((p) => p.manager_id === managerId) : all))
      .catch(() => setError("Couldn't load projects."));
    usersApi
      .list()
      .then((all) => setUsers(all.filter((u) => u.role !== "admin")))
      .catch(() => {});
  }, []);

  useEffect(() => {
    setAssignments(null);
    reloadAssignments(projectId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  // Roles available for assignment = those mapped to a bill code on the chosen project.
  useEffect(() => {
    setRoleId("");
    setProjectBills(null);
    if (!projectId) return;
    projectsApi
      .listBillCodes(projectId)
      .then(setProjectBills)
      .catch(() => setProjectBills([]));
  }, [projectId]);

  const project = useMemo(() => projects?.find((p) => p.id === projectId) ?? null, [projects, projectId]);
  const mappedRoles = (projectBills ?? []).filter((b) => b.role_id);
  const selected = mappedRoles.find((b) => b.role_id === roleId) ?? null;
  const maxEnd = project?.end_date ? dayBefore(project.end_date) : undefined;

  const datesOk = !!startDate && !!endDate && startDate <= endDate && (!maxEnd || endDate <= maxEnd);
  const canSubmit = !!projectId && !!userId && !!roleId && datesOk && !busy;

  async function submit() {
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await assignmentsApi.create({
        project_id: projectId,
        user_id: userId,
        role_id: roleId,
        start_date: startDate,
        end_date: endDate,
      });
      setNotice(`${created.assignment_code ? `${created.assignment_code}: ` : ""}${created.user_name} assigned as ${created.role_name} on ${created.project_name} (bill code ${created.bill_code}).`);
      setUserId("");
      setRoleId("");
      setStartDate("");
      setEndDate("");
      reloadAssignments();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create the assignment.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(a: AssignmentOut) {
    if (!confirm(`Remove ${a.user_name}'s ${a.role_name} assignment on ${a.project_name}?`)) return;
    setError(null);
    setNotice(null);
    try {
      await assignmentsApi.remove(a.id);
      reloadAssignments();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't remove that assignment.");
    }
  }

  return (
    <div className="space-y-5">
      <Panel title="Create Assignment" subtitle="Assign a user to a project and choose the bill code they work under. Its position and rate are applied automatically.">
        <div className="p-5 space-y-4">
          {error && <p className="text-sm text-danger">{error}</p>}
          {notice && <p className="text-sm text-success">{notice}</p>}

          <div className="grid sm:grid-cols-2 gap-4">
            <label className="block text-xs font-medium text-ink-soft">
              Project
              <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={inputCls + " mt-1"}>
                <option value="">{projects ? (projects.length === 0 ? "You don't manage any projects" : "Select a project…") : "Loading…"}</option>
                {(projects ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              {project && (
                <span className="block text-[11px] text-ink-faint mt-1">
                  Project runs {project.start_date ?? "—"} to {project.end_date ?? "no end date"}
                </span>
              )}
            </label>

            <label className="block text-xs font-medium text-ink-soft">
              User
              <select value={userId} onChange={(e) => setUserId(e.target.value)} className={inputCls + " mt-1"}>
                <option value="">Select a user…</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.full_name} ({u.email})
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs font-medium text-ink-soft">
              Assignment start date
              <input
                type="date"
                value={startDate}
                min={project?.start_date ?? undefined}
                max={maxEnd}
                onChange={(e) => setStartDate(e.target.value)}
                className={inputCls + " mt-1"}
              />
            </label>

            <label className="block text-xs font-medium text-ink-soft">
              Assignment end date
              <input
                type="date"
                value={endDate}
                min={startDate || undefined}
                max={maxEnd}
                onChange={(e) => setEndDate(e.target.value)}
                className={inputCls + " mt-1"}
              />
              {project?.end_date && (
                <span className="block text-[11px] text-ink-faint mt-1">Must be before the project end date ({project.end_date}).</span>
              )}
            </label>

            <label className="block text-xs font-medium text-ink-soft sm:col-span-2">
              Assign Bill Code
              <select
                value={roleId}
                onChange={(e) => setRoleId(e.target.value)}
                disabled={!projectId || projectBills === null}
                className={inputCls + " mt-1"}
              >
                <option value="">
                  {!projectId
                    ? "Select a project first"
                    : projectBills === null
                    ? "Loading…"
                    : mappedRoles.length === 0
                    ? "No positions are mapped to bill codes on this project"
                    : "Select a bill code…"}
                </option>
                {mappedRoles.map((b) => (
                  <option key={b.role_id!} value={b.role_id!}>
                    {b.role_name} — {b.code} · {formatCurrency(b.bill_rate)}
                  </option>
                ))}
              </select>
              {projectId && projectBills !== null && mappedRoles.length === 0 && (
                <span className="block text-[11px] text-danger mt-1">
                  Open this project's Edit dialog on the Projects page and choose a position for at least one bill code.
                </span>
              )}
            </label>
          </div>

          {selected && (
            <div className="rounded-md border border-line bg-paper px-3 py-2 text-sm text-ink">
              Bill code mapped automatically: <span className="font-mono font-semibold">{selected.code}</span>
              {selected.description ? ` — ${selected.description}` : ""} at{" "}
              <span className="font-mono tabular-nums">{formatCurrency(selected.bill_rate)}</span>
            </div>
          )}
          {startDate && endDate && !datesOk && (
            <p className="text-[11px] text-danger">
              {startDate > endDate ? "The end date can't be before the start date." : "The end date must be before the project's end date."}
            </p>
          )}

          <button
            onClick={submit}
            disabled={!canSubmit}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-40"
          >
            {busy ? "Creating…" : "Create assignment"}
          </button>
        </div>
      </Panel>

      <Panel title={project ? `Assignments — ${project.name}` : "Assignments"}>
        {!projectId && (
          <div className="px-5 py-8 text-center text-sm text-ink-soft">Select a project above to see its assignments.</div>
        )}
        {projectId && !assignments && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
        {assignments && assignments.length === 0 && (
          <div className="px-5 py-8 text-center text-sm text-ink-soft">No assignments on this project yet.</div>
        )}
        {assignments && assignments.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {["Code", "User", "Position", "Bill code", "Start", "End", ""].map((h) => (
                    <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-4 py-3 uppercase tracking-wide">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {assignments.map((a) => (
                  <tr key={a.id} className="border-b border-line last:border-0 text-sm text-ink">
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-ink-soft whitespace-nowrap">{a.assignment_code ?? "—"}</td>
                    <td className="px-4 py-3">
                      <p className="font-medium">{a.user_name}</p>
                      <p className="text-xs text-ink-soft">{a.user_email}</p>
                    </td>
                    <td className="px-4 py-3">{a.role_name}</td>
                    <td className="px-4 py-3">
                      <span className="font-mono font-semibold">{a.bill_code}</span>
                      <span className="block text-xs text-ink-soft font-mono tabular-nums">{formatCurrency(a.bill_rate)}</span>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">{a.start_date}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{a.end_date}</td>
                    <td className="px-4 py-3">
                      <button onClick={() => remove(a)} className="text-ink-faint hover:text-danger p-1" aria-label="Remove assignment">
                        <XIcon size={12} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
