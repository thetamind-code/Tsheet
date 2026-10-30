// Superuser landing page.
//
// Reachable only by users who pass the backend's superuser gate (role
// "admin" AND is_superuser — see app/dependencies.py:require_superuser on
// the backend). Every write here is re-checked server-side, so a stale
// client-side check can at worst show controls that then 403 on save.
//
// Four sections, tabbed:
//  - Pricing: the existing licensing/pricing admin UI, reused as-is.
//  - Manager Roles: promote an employee to manager, or demote a manager
//    back to employee.
//  - Project Assignment: reassign which user manages a given project
//    (replaces — and so effectively "removes from" — whoever managed it
//    before).
//  - Activation Codes: register a license activation code issued outside
//    this system (a vendor/sales process — this page never generates one
//    itself) and map users onto it, up to the code's seat count.
import { useEffect, useState } from "react";
import { Avatar, FilterTabs, Panel, PlusIcon, StatusBadge, XIcon } from "../lib/ui";
import {
  ApiError,
  licensingApi,
  projectsApi,
  usersApi,
  type ActivationCodeOut,
  type PlanOut,
  type ProjectOut,
  type User,
} from "../lib/api";
import PricingPage from "./PricingPage";

const TABS = ["Pricing", "Manager Roles", "Project Assignment", "Activation Codes"] as const;
type Tab = (typeof TABS)[number];

export default function SuperuserPage() {
  const [tab, setTab] = useState<Tab>("Pricing");

  return (
    <div className="space-y-4">
      <FilterTabs options={[...TABS]} value={tab} onChange={(v) => setTab(v as Tab)} />
      {tab === "Pricing" && <PricingPage isAdmin={true} />}
      {tab === "Manager Roles" && <ManagerRolesPanel />}
      {tab === "Project Assignment" && <ProjectAssignmentPanel />}
      {tab === "Activation Codes" && <ActivationCodesPanel />}
    </div>
  );
}

/* ----------------------------- Manager Roles ----------------------------- */

function ManagerRolesPanel() {
  const [users, setUsers] = useState<User[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  function reload() {
    usersApi
      .list()
      .then((all) => setUsers(all.filter((u) => u.role !== "admin")))
      .catch(() => setError("Couldn't load users."));
  }

  useEffect(reload, []);

  async function handleToggle(user: User) {
    const nextRole = user.role === "manager" ? "employee" : "manager";
    setBusyId(user.id);
    setError(null);
    try {
      const updated = await usersApi.updateRole(user.id, nextRole);
      setUsers((prev) => (prev ? prev.map((u) => (u.id === user.id ? updated : u)) : prev));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update that user's role.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Panel title="Manager Roles" subtitle="Promote an employee to manager, or demote a manager back to employee.">
      {error && <div className="px-5 py-3 text-sm text-danger bg-danger-bg border-b border-line">{error}</div>}
      {!users && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
      {users && users.length === 0 && (
        <div className="px-5 py-8 text-center text-sm text-ink-soft">No users found.</div>
      )}
      {users && users.length > 0 && (
        <div className="divide-y divide-line">
          {users.map((u) => (
            <div key={u.id} className="flex items-center gap-3 px-5 py-3">
              <Avatar name={u.full_name} size={32} />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-ink truncate">{u.full_name}</p>
                <p className="text-xs text-ink-soft truncate">{u.email}</p>
              </div>
              <StatusBadge status={u.role === "manager" ? "Active" : "Draft"} />
              <span className="text-xs text-ink-soft capitalize w-16">{u.role}</span>
              <button
                onClick={() => handleToggle(u)}
                disabled={busyId === u.id}
                className="px-3 h-8 rounded-md text-xs font-medium border border-line text-ink-soft hover:bg-paper hover:text-ink transition-colors disabled:opacity-50"
              >
                {busyId === u.id ? "Saving…" : u.role === "manager" ? "Demote to Employee" : "Promote to Manager"}
              </button>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

/* -------------------------- Project Assignment --------------------------- */

function ProjectAssignmentPanel() {
  const [projects, setProjects] = useState<ProjectOut[] | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  function reload() {
    projectsApi
      .list()
      .then(setProjects)
      .catch(() => setError("Couldn't load projects."));
  }

  useEffect(reload, []);
  useEffect(() => {
    usersApi
      .list()
      .then((all) => setUsers(all.filter((u) => u.role !== "admin")))
      .catch(() => {
        // Non-fatal — the assignment select just stays short.
      });
  }, []);

  async function handleAssign(project: ProjectOut, userId: string) {
    if (!userId) return;
    setBusyId(project.id);
    setError(null);
    try {
      // Setting a new manager_id replaces whoever managed this project
      // before — there's only ever one, so this is the "remove from
      // manager" the superuser page asks for.
      const updated = await projectsApi.update(project.id, { manager_id: userId });
      setProjects((prev) => (prev ? prev.map((p) => (p.id === project.id ? updated : p)) : prev));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't reassign that project.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Panel
      title="Project Assignment"
      subtitle="Reassign who manages a project. Assigning a new manager removes the previous one."
    >
      {error && <div className="px-5 py-3 text-sm text-danger bg-danger-bg border-b border-line">{error}</div>}
      {!projects && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
      {projects && projects.length === 0 && (
        <div className="px-5 py-8 text-center text-sm text-ink-soft">No projects found.</div>
      )}
      {projects && projects.length > 0 && (
        <div className="divide-y divide-line">
          {projects.map((p) => (
            <div key={p.id} className="flex items-center gap-3 px-5 py-3">
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-ink truncate">{p.name}</p>
                <p className="text-xs text-ink-soft truncate">
                  Currently: {p.manager_name ?? "Unassigned"}
                </p>
              </div>
              <StatusBadge status={p.status === "active" ? "Active" : p.status === "completed" ? "Completed" : "Archived"} />
              <select
                defaultValue={p.manager_id ?? ""}
                disabled={busyId === p.id}
                onChange={(e) => handleAssign(p, e.target.value)}
                className="h-8 rounded-md border border-line bg-surface px-2 text-xs text-ink disabled:opacity-50"
              >
                {!p.manager_id && <option value="">Select a user…</option>}
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.full_name}
                  </option>
                ))}
              </select>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

/* --------------------------- Activation Codes ----------------------------- */

function ActivationCodesPanel() {
  const [codes, setCodes] = useState<ActivationCodeOut[] | null>(null);
  const [plans, setPlans] = useState<PlanOut[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);

  // New-code form
  const [newCode, setNewCode] = useState("");
  const [newPlanId, setNewPlanId] = useState("");
  const [newSeats, setNewSeats] = useState("1");
  const [creating, setCreating] = useState(false);

  // Per-code "assign a user" picker
  const [assignPicks, setAssignPicks] = useState<Record<string, string>>({});
  const [busyKey, setBusyKey] = useState<string | null>(null);

  function reload() {
    licensingApi
      .listActivationCodes()
      .then(setCodes)
      .catch(() => setError("Couldn't load activation codes."));
  }

  useEffect(reload, []);
  useEffect(() => {
    licensingApi
      .listPlans()
      .then((p) => {
        setPlans(p);
        setNewPlanId((prev) => prev || p[0]?.id || "");
      })
      .catch(() => {
        // Non-fatal — the plan select just stays empty.
      });
    usersApi
      .list()
      .then((all) => setUsers(all.filter((u) => u.role !== "admin")))
      .catch(() => {
        // Non-fatal — the assign picker just stays short.
      });
  }, []);

  async function handleCreate() {
    if (!newCode.trim() || !newPlanId) return;
    const seats = Number(newSeats);
    if (!Number.isInteger(seats) || seats < 1) {
      setError("Seat count must be a whole number of at least 1.");
      return;
    }
    setCreating(true);
    setError(null);
    try {
      await licensingApi.createActivationCode(newCode.trim(), newPlanId, seats);
      setNewCode("");
      setNewSeats("1");
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't register that code.");
    } finally {
      setCreating(false);
    }
  }

  async function handleDeleteCode(codeId: string) {
    setBusyKey(codeId);
    setError(null);
    try {
      await licensingApi.deleteActivationCode(codeId);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't delete that code.");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleAssign(codeId: string) {
    const userId = assignPicks[codeId];
    if (!userId) return;
    setBusyKey(codeId);
    setError(null);
    try {
      await licensingApi.assignUserToCode(codeId, userId);
      setAssignPicks((prev) => ({ ...prev, [codeId]: "" }));
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't assign that user.");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleUnassign(codeId: string, userId: string) {
    setBusyKey(`${codeId}:${userId}`);
    setError(null);
    try {
      await licensingApi.removeUserFromCode(codeId, userId);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't remove that user.");
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <div className="space-y-4">
      <Panel title="Register an activation code" subtitle="Codes are issued outside this system — register one here to start mapping users onto it.">
        <div className="p-5 flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[160px]">
            <label className="text-[11px] font-medium text-ink-soft">Code</label>
            <input
              value={newCode}
              onChange={(e) => setNewCode(e.target.value)}
              placeholder="ACME-2026-XYZ"
              className="mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface"
            />
          </div>
          <div className="min-w-[160px]">
            <label className="text-[11px] font-medium text-ink-soft">Plan</label>
            <select
              value={newPlanId}
              onChange={(e) => setNewPlanId(e.target.value)}
              className="mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface"
            >
              {plans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
          <div className="w-24">
            <label className="text-[11px] font-medium text-ink-soft">Seats</label>
            <input
              type="number"
              min={1}
              value={newSeats}
              onChange={(e) => setNewSeats(e.target.value)}
              className="mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface"
            />
          </div>
          <button
            onClick={handleCreate}
            disabled={creating || !newCode.trim() || !newPlanId}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
          >
            {creating ? "Adding…" : "Add code"}
          </button>
        </div>
        {error && <div className="px-5 pb-4 text-sm text-danger">{error}</div>}
      </Panel>

      <Panel title="Activation codes">
        {!codes && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
        {codes && codes.length === 0 && (
          <div className="px-5 py-8 text-center text-sm text-ink-soft">No activation codes registered yet.</div>
        )}
        {codes && codes.length > 0 && (
          <div className="divide-y divide-line">
            {codes.map((c) => {
              const full = c.assigned_count >= c.total_seats;
              const assignedIds = new Set(c.assigned_users.map((u) => u.user_id));
              const available = users.filter((u) => !assignedIds.has(u.id));
              return (
                <div key={c.id} className="px-5 py-4 space-y-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-mono font-semibold text-ink">{c.code}</p>
                      <p className="text-xs text-ink-soft">
                        {c.plan_name} · {c.assigned_count} / {c.total_seats} seats assigned
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={full ? "Approved" : "Pending"} />
                      <button
                        onClick={() => handleDeleteCode(c.id)}
                        disabled={busyKey === c.id}
                        className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-danger-bg hover:text-danger hover:border-danger/30 transition-colors disabled:opacity-50"
                      >
                        Delete
                      </button>
                    </div>
                  </div>

                  {c.assigned_users.length > 0 && (
                    <div className="space-y-1.5">
                      {c.assigned_users.map((u) => (
                        <div key={u.user_id} className="flex items-center gap-2 pl-1">
                          <Avatar name={u.full_name} size={22} />
                          <span className="text-xs text-ink flex-1 min-w-0 truncate">
                            {u.full_name} <span className="text-ink-soft">· {u.email}</span>
                          </span>
                          <button
                            onClick={() => handleUnassign(c.id, u.user_id)}
                            disabled={busyKey === `${c.id}:${u.user_id}`}
                            className="text-ink-faint hover:text-danger p-0.5"
                            aria-label={`Remove ${u.full_name}`}
                          >
                            <XIcon size={12} />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}

                  {!full && (
                    <div className="flex items-center gap-2">
                      <select
                        value={assignPicks[c.id] ?? ""}
                        onChange={(e) => setAssignPicks((prev) => ({ ...prev, [c.id]: e.target.value }))}
                        className="flex-1 h-8 rounded-md border border-line bg-surface px-2 text-xs text-ink"
                      >
                        <option value="">Select a user to assign…</option>
                        {available.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.full_name} ({u.email})
                          </option>
                        ))}
                      </select>
                      <button
                        onClick={() => handleAssign(c.id)}
                        disabled={busyKey === c.id || !assignPicks[c.id]}
                        className="w-7 h-7 flex-shrink-0 flex items-center justify-center rounded-md bg-primary text-primary-foreground disabled:opacity-40"
                      >
                        <PlusIcon size={12} />
                      </button>
                    </div>
                  )}
                  {full && <p className="text-[11px] text-ink-faint">All seats on this code are assigned.</p>}
                </div>
              );
            })}
          </div>
        )}
      </Panel>
    </div>
  );
}
