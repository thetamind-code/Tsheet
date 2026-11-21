// User & Access Setup. Change an account's access level — Employee <-> Manager,
// and Employee/Manager -> Admin. Granting or removing Admin is superuser-only
// (`canGrantAdmin`); the superuser account itself is never listed or editable.
// Every write here is re-checked server-side.
import { useEffect, useState } from "react";
import { Avatar, Panel, StatusBadge, XIcon } from "../lib/ui";
import { ApiError, organizationsApi, roleLabel, usersApi, type OrganizationOut, type Role, type User } from "../lib/api";
import CreateUserPanel from "./CreateUserPanel";
import { emailProblem, personNameProblem } from "../lib/inputGuard";

// Shared column template for the header and every row.
const ROW = "grid grid-cols-[minmax(220px,1.6fr)_150px_100px_minmax(240px,1.3fr)_minmax(200px,1fr)_minmax(480px,2.2fr)] items-center gap-3 px-5";

export default function AssignRolePage({ canGrantAdmin = false }: { canGrantAdmin?: boolean }) {
  const [users, setUsers] = useState<User[] | null>(null);
  const [removedUsers, setRemovedUsers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [orgs, setOrgs] = useState<OrganizationOut[]>([]);
  const [orgPicks, setOrgPicks] = useState<Record<string, string>>({});
  const [managerPicks, setManagerPicks] = useState<Record<string, string>>({});
  // Superuser only: narrow the table to one organization's people.
  const [orgFilter, setOrgFilter] = useState("");
  // The user being edited (name / email), if the edit dialog is open.
  const [editing, setEditing] = useState<User | null>(null);
  const [editName, setEditName] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editError, setEditError] = useState<string | null>(null);
  const [editSaving, setEditSaving] = useState(false);

  const [newPw, setNewPw] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwMsg, setPwMsg] = useState<{ ok: boolean; text: string; temp?: string } | null>(null);

  async function resetPassword() {
    if (!editing) return;
    setPwBusy(true);
    setPwMsg(null);
    try {
      const r = await usersApi.resetPassword(editing.id, newPw.trim());
      setNewPw("");
      setPwMsg({ ok: true, text: r.message, temp: r.temporary_password ?? undefined });
    } catch (e) {
      setPwMsg({ ok: false, text: e instanceof ApiError ? e.message : "Couldn't reset the password." });
    } finally {
      setPwBusy(false);
    }
  }

  // Superuser: permanently delete an account, after seeing what goes with it and typing the email to confirm.
  const [delUser, setDelUser] = useState<User | null>(null);
  const [delImpact, setDelImpact] = useState<Awaited<ReturnType<typeof usersApi.deleteImpact>> | null>(null);
  const [delConfirm, setDelConfirm] = useState("");
  const [delBusy, setDelBusy] = useState(false);
  const [delError, setDelError] = useState<string | null>(null);

  async function openDelete(u: User) {
    setDelUser(u);
    setDelImpact(null);
    setDelConfirm("");
    setDelError(null);
    try {
      setDelImpact(await usersApi.deleteImpact(u.id));
    } catch (e) {
      setDelError(e instanceof ApiError ? e.message : "Couldn't check this account.");
    }
  }

  async function confirmDelete() {
    if (!delUser) return;
    setDelBusy(true);
    setDelError(null);
    try {
      await usersApi.remove(delUser.id);
      setUsers((prev) => (prev ? prev.filter((x) => x.id !== delUser.id) : prev));
      setDelUser(null);
    } catch (e) {
      setDelError(e instanceof ApiError ? e.message : "Couldn't delete the account.");
    } finally {
      setDelBusy(false);
    }
  }

  function openEdit(u: User) {
    setNewPw("");
    setPwMsg(null);
    setEditing(u);
    setEditName(u.full_name);
    setEditEmail(u.email);
    setEditError(null);
  }

  async function saveEdit() {
    if (!editing) return;
    setEditSaving(true);
    setEditError(null);
    try {
      const fields: { full_name?: string; email?: string } = {};
      if (editName.trim() !== editing.full_name) fields.full_name = editName.trim();
      if (editEmail.trim() !== editing.email) fields.email = editEmail.trim();
      if (Object.keys(fields).length) {
        const updated = await usersApi.update(editing.id, fields);
        setUsers((prev) => (prev ? prev.map((x) => (x.id === updated.id ? { ...x, ...updated } : x)) : prev));
      }
      setEditing(null);
    } catch (e) {
      setEditError(e instanceof ApiError ? e.message : "Couldn't save the changes.");
    } finally {
      setEditSaving(false);
    }
  }

  function reload() {
    const opts = orgFilter ? { organization_id: orgFilter } : undefined;
    usersApi
      .list(undefined, opts)
      .then((all) => setUsers(all.filter((u) => !u.is_superuser)))
      .catch(() => setError("Couldn't load users."));
    usersApi
      .list(undefined, { ...opts, removed: true })
      .then((all) => setRemovedUsers(all.filter((u) => !u.is_superuser)))
      .catch(() => setRemovedUsers([]));
  }

  // Remove someone from the organization (they can't sign in, their seat is released); undo / archive from "Removed users".
  async function handleRemoveUser(user: User) {
    if (!confirm(`Remove ${user.full_name}? They won't be able to sign in and their license seat is released. You can restore them, or archive them for data purging, from "Removed users".`)) return;
    setBusyId(user.id);
    setError(null);
    try {
      const updated = await usersApi.removeFromOrg(user.id);
      setUsers((prev) => (prev ? prev.filter((u) => u.id !== user.id) : prev));
      setRemovedUsers((prev) => [updated, ...prev]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't remove that user.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleArchiveUser(user: User) {
    if (!confirm(`Archive ${user.full_name}? They are marked for the data purging job and can't be restored afterwards.`)) return;
    setBusyId(user.id);
    setError(null);
    try {
      const updated = await usersApi.archive(user.id);
      setRemovedUsers((prev) => prev.map((u) => (u.id === user.id ? updated : u)));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't archive that user.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleRestoreUser(user: User) {
    setBusyId(user.id);
    setError(null);
    try {
      await usersApi.restore(user.id);
      setRemovedUsers((prev) => prev.filter((u) => u.id !== user.id));
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't restore that user.");
    } finally {
      setBusyId(null);
    }
  }

  useEffect(reload, [orgFilter]);
  useEffect(() => {
    organizationsApi.list().then(setOrgs).catch(() => {});
  }, []);
  async function handleSetRole(user: User, nextRole: Role) {
    if (nextRole === "admin" && !confirm(`Give ${user.full_name} Admin access? Admins can manage users, projects and assignments.`)) return;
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

  // Enable or disable an account (a disabled person can't sign in; nothing is deleted).
  async function handleToggleActive(user: User) {
    setBusyId(user.id);
    setError(null);
    try {
      const updated = await usersApi.setActive(user.id, user.is_active === false);
      setUsers((prev) => (prev ? prev.map((u) => (u.id === user.id ? { ...u, ...updated } : u)) : prev));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't change that account.");
    } finally {
      setBusyId(null);
    }
  }

  // Superuser only: the one organization an Admin manages.
  async function handleSetOrg(user: User) {
    const orgId = orgPicks[user.id] ?? user.organization_id ?? "";
    setBusyId(user.id);
    setError(null);
    try {
      const updated = await usersApi.assignOrganization(user.id, orgId || null);
      setUsers((prev) => (prev ? prev.map((u) => (u.id === user.id ? updated : u)) : prev));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't assign that organization.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleSetManager(user: User) {
    const managerId = managerPicks[user.id] ?? user.manager_id ?? "";
    if (!managerId) return; // a manager must be chosen; "No manager" is no longer offered
    setBusyId(user.id);
    setError(null);
    try {
      const updated = await usersApi.assignManager(user.id, managerId || null);
      setUsers((prev) => (prev ? prev.map((u) => (u.id === user.id ? updated : u)) : prev));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't reassign that employee's manager.");
    } finally {
      setBusyId(null);
    }
  }

  // Everyone's organization: an Admin's own, otherwise that of whoever they (ultimately) report to.
  const orgNameOf = (u: User): string => {
    const byId = new Map((users ?? []).map((x) => [x.id, x]));
    let cur: User | undefined = u;
    for (let hops = 0; cur && hops < 20; hops++) {
      if (cur.organization_id) return orgs.find((o) => o.id === cur!.organization_id)?.name ?? "";
      cur = cur.manager_id ? byId.get(cur.manager_id) : undefined;
    }
    return "";
  };

  type SortKey = "user" | "status" | "role" | "reports" | "org";
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 } | null>(null);
  function toggleSort(key: SortKey) {
    setSort((prev) => (prev && prev.key === key ? { key, dir: prev.dir === 1 ? -1 : 1 } : { key, dir: 1 }));
  }
  const sortedUsers = (() => {
    const list = users ?? [];
    if (!sort) return list;
    const byId = new Map(list.map((x) => [x.id, x]));
    const rank = { admin: 0, manager: 1, employee: 2 } as Record<string, number>;
    const val = (u: User): string | number => {
      switch (sort.key) {
        case "user": return u.full_name.toLowerCase();
        case "status": return u.is_active === false ? 1 : 0;
        case "role": return rank[u.role] ?? 9;
        case "reports": return (u.manager_id ? byId.get(u.manager_id)?.full_name ?? "" : "").toLowerCase() || "\uffff";
        case "org": return orgNameOf(u).toLowerCase() || "\uffff";
      }
    };
    return [...list].sort((a, b) => {
      const x = val(a), y = val(b);
      const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      return c * sort.dir || a.full_name.localeCompare(b.full_name);
    });
  })();
  const sortHead = (key: SortKey, label: string) => (
    <button
      type="button"
      onClick={() => toggleSort(key)}
      className="inline-flex items-center gap-1 uppercase tracking-wide text-left hover:text-ink transition-colors"
      title={`Sort by ${label}`}
    >
      {label}
      <span className={sort?.key === key ? "text-ink" : "text-ink-faint/60"} aria-hidden>
        {sort?.key === key ? (sort.dir === 1 ? "▲" : "▼") : "↕"}
      </span>
    </button>
  );

  const managers = (users ?? []).filter((u) => u.role === "manager");
  // Who someone can report to: any manager, or an admin (e.g. the first manager under an admin).
  const reportTargets = (users ?? []).filter((u) => u.role === "manager" || u.role === "admin");

  // Edit user: a name or email is checked only when it is being changed, so existing accounts can still be saved.
  const editNameProblem = editing && editName.trim() !== editing.full_name ? personNameProblem(editName, "Full name") : null;
  const editEmailProblem = editing && editEmail.trim() !== editing.email ? emailProblem(editEmail) : null;

  return (
    <div className="space-y-4">
    <CreateUserPanel managers={reportTargets} onCreated={reload} isSuperuser={canGrantAdmin} orgs={orgs} />
    <Panel
      title="Edit User"
      subtitle="Change a user's access level (Employee, Manager, Admin) or choose who each employee or manager reports to."
    >
      {canGrantAdmin && (
        <div className="flex flex-wrap items-center gap-3 px-5 py-3 border-b border-line">
          <label className="text-xs font-semibold uppercase tracking-wide text-ink-soft" htmlFor="access-org-filter">
            Organization
          </label>
          <select
            id="access-org-filter"
            value={orgFilter}
            onChange={(e) => setOrgFilter(e.target.value)}
            className="rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink"
          >
            <option value="">All organizations</option>
            {orgs.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
          {orgFilter && (
            <button type="button" onClick={() => setOrgFilter("")} className="text-xs text-ink-soft underline">
              Clear
            </button>
          )}
        </div>
      )}
      {error && <div className="px-5 py-3 text-sm text-danger bg-danger-bg border-b border-line">{error}</div>}
      {!users && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
      {users && users.length === 0 && (
        <div className="px-5 py-8 text-center text-sm text-ink-soft">No users found.</div>
      )}
      {users && users.length > 0 && (
        <div className="overflow-x-auto">
          <div className="min-w-[1200px]">
            <div className={`${ROW} py-2 bg-paper border-b border-line text-[11px] font-semibold uppercase tracking-wide text-ink-soft`}>
              {sortHead("user", "User")}
              {sortHead("status", "Status")}
              {sortHead("role", "Access Level")}
              {sortHead("reports", "Reports To")}
              {sortHead("org", "Org")}
              <span>Change Access</span>
            </div>
            <div className="divide-y divide-line">
              {sortedUsers.map((u) => {
                const managerPicked = managerPicks[u.id] ?? u.manager_id ?? "";
                const managerUnchanged = managerPicked === (u.manager_id ?? "");
                const canReport = u.role === "employee" || u.role === "manager";
                return (
                  <div key={u.id} className={`${ROW} py-3`}>
                    <div className="flex items-center gap-3 min-w-0">
                      <Avatar name={u.full_name} size={32} />
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-ink truncate">{u.full_name}</p>
                        <p className="text-xs text-ink-soft truncate">{u.email}</p>
                      </div>
                    </div>
                    {/* Every listed account is a real, already-active user —
                        there's no inactive/pending state in the data model yet. */}
                    <div className="flex items-center gap-2">
                      {u.is_active === false ? (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm text-xs font-semibold bg-danger-bg text-danger">
                          <span className="w-1.5 h-1.5 rounded-full bg-current opacity-70" />
                          Disabled
                        </span>
                      ) : (
                        <StatusBadge status="Active" />
                      )}
                      {(canGrantAdmin || u.role !== "admin") && (
                        <button
                          role="switch"
                          aria-checked={u.is_active !== false}
                          aria-label={u.is_active === false ? `Enable ${u.full_name}` : `Disable ${u.full_name}`}
                          title={u.is_active === false ? "Enable this account" : "Disable this account"}
                          disabled={busyId === u.id}
                          onClick={() => void handleToggleActive(u)}
                          className={`relative inline-flex h-5 w-9 flex-shrink-0 items-center rounded-full transition-colors disabled:opacity-50 ${u.is_active === false ? "bg-line" : "bg-success"}`}
                        >
                          <span className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${u.is_active === false ? "translate-x-0.5" : "translate-x-4"}`} />
                        </button>
                      )}
                    </div>
                    <span className="text-xs text-ink-soft">{roleLabel(u)}</span>
                    <div className="flex items-center gap-2">
                      {canReport ? (
                        <>
                          <select
                            value={managerPicked}
                            disabled={busyId === u.id}
                            onChange={(e) => setManagerPicks((prev) => ({ ...prev, [u.id]: e.target.value }))}
                            className="h-8 w-40 rounded-md border border-line bg-surface px-2 text-xs text-ink disabled:opacity-50"
                          >
                            <option value="" disabled>Select manager…</option>
                            {/* A manager can report to another manager, never to themselves. */}
                            {reportTargets
                              .filter((m) => m.id !== u.id)
                              .map((m) => (
                                <option key={m.id} value={m.id}>
                                  {m.full_name}
                                  {m.role === "admin" ? " (Admin)" : ""}
                                </option>
                              ))}
                          </select>
                          <button
                            onClick={() => handleSetManager(u)}
                            disabled={busyId === u.id || managerUnchanged || !managerPicked}
                            className="px-3 h-8 rounded-md text-xs font-medium border border-primary text-primary hover:bg-primary hover:text-primary-foreground transition-colors disabled:opacity-40 disabled:pointer-events-none"
                          >
                            Set
                          </button>
                        </>
                      ) : (
                        <span className="text-xs text-ink-faint">—</span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      {u.role !== "admin" ? (
                        <span className="text-xs text-ink-soft">{orgNameOf(u) || "—"}</span>
                      ) : canGrantAdmin ? (
                        <>
                          <select
                            value={orgPicks[u.id] ?? u.organization_id ?? ""}
                            disabled={busyId === u.id}
                            onChange={(e) => setOrgPicks((prev) => ({ ...prev, [u.id]: e.target.value }))}
                            className="h-8 w-36 rounded-md border border-line bg-surface px-2 text-xs text-ink disabled:opacity-50"
                          >
                            <option value="">Not assigned</option>
                            {orgs.map((o) => (
                              <option key={o.id} value={o.id}>
                                {o.name}
                              </option>
                            ))}
                          </select>
                          <button
                            onClick={() => handleSetOrg(u)}
                            disabled={busyId === u.id || (orgPicks[u.id] ?? u.organization_id ?? "") === (u.organization_id ?? "")}
                            className="px-3 h-8 rounded-md text-xs font-medium border border-primary text-primary hover:bg-primary hover:text-primary-foreground transition-colors disabled:opacity-40 disabled:pointer-events-none"
                          >
                            Set
                          </button>
                        </>
                      ) : (
                        <span className="text-xs text-ink-soft">{orgs.find((o) => o.id === u.organization_id)?.name ?? "Not assigned"}</span>
                      )}
                    </div>
                    <div className="flex flex-nowrap items-center gap-2 whitespace-nowrap">
                      {(canGrantAdmin || u.role !== "admin") && (
                        <button
                          onClick={() => openEdit(u)}
                          className="px-3 h-8 rounded-md text-xs font-medium border border-primary text-primary hover:bg-primary hover:text-primary-foreground transition-colors"
                        >
                          Edit
                        </button>
                      )}
                      {canGrantAdmin && (
                        <button
                          onClick={() => void openDelete(u)}
                          className="px-3 h-8 rounded-md text-xs font-medium border border-danger text-danger hover:bg-danger hover:text-white transition-colors"
                        >
                          Delete
                        </button>
                      )}
                      {[
                        u.role === "employee" && { label: "Promote to Manager", to: "manager" as Role, admin: false },
                        u.role === "manager" && { label: "Demote to Employee", to: "employee" as Role, admin: false },
                        u.role !== "admin" && { label: "Promote to Admin", to: "admin" as Role, admin: true },
                        u.role === "admin" && { label: "Demote to Manager", to: "manager" as Role, admin: true },
                        u.role === "admin" && { label: "Demote to Employee", to: "employee" as Role, admin: true },
                      ]
                        .filter((x): x is { label: string; to: Role; admin: boolean } => Boolean(x))
                        // Anything that grants or removes Admin access is superuser-only.
                        .filter((x) => canGrantAdmin || !x.admin)
                        .map((x) => (
                          <button
                            key={x.to}
                            onClick={() => handleSetRole(u, x.to)}
                            disabled={busyId === u.id}
                            className="px-3 h-8 rounded-md text-xs font-medium border border-line text-ink-soft hover:bg-paper hover:text-ink transition-colors disabled:opacity-50"
                          >
                            {busyId === u.id ? "Saving…" : x.label}
                          </button>
                        ))}
                      {u.role === "admin" && !canGrantAdmin && (
                        <span className="text-[11px] text-ink-faint">Contact Product Administrator can update the Organization Administrator details</span>
                      )}
                      {(canGrantAdmin || u.role !== "admin") && (
                        <button
                          onClick={() => void handleRemoveUser(u)}
                          disabled={busyId === u.id}
                          title="Remove user"
                          aria-label={`Remove ${u.full_name}`}
                          className="ml-1 w-8 h-8 inline-flex items-center justify-center rounded-md border border-line text-ink-faint hover:border-danger hover:text-danger hover:bg-danger-bg transition-colors disabled:opacity-50"
                        >
                          <XIcon size={13} />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </Panel>
    <Panel
      title="Removed users"
      subtitle="People removed from the organization. They can't sign in and no longer use a license seat. Archive a removed user to mark them for the data purging job."
    >
      {removedUsers.length === 0 ? (
        <p className="px-5 py-6 text-sm text-ink-soft">No removed users.</p>
      ) : (
        <div className="overflow-x-auto">
          <div className="min-w-[760px]">
            <div className="grid grid-cols-[minmax(220px,1.6fr)_110px_150px_minmax(200px,1.2fr)_minmax(180px,1fr)] items-center gap-3 px-5 py-2.5 bg-paper border-y border-line text-[11px] font-semibold uppercase tracking-wide text-ink-soft">
              <div>User</div>
              <div>Access level</div>
              <div>Removed on</div>
              <div>Status</div>
              <div>Action</div>
            </div>
            {removedUsers.map((u) => (
              <div key={u.id} className="grid grid-cols-[minmax(220px,1.6fr)_110px_150px_minmax(200px,1.2fr)_minmax(180px,1fr)] items-center gap-3 px-5 py-3 border-b border-line last:border-b-0">
                <div className="flex items-center gap-3 min-w-0">
                  <Avatar name={u.full_name} />
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-ink truncate">{u.full_name}</p>
                    <p className="text-[11px] text-ink-soft truncate">{u.email}</p>
                  </div>
                </div>
                <div className="text-sm text-ink-soft">{roleLabel(u)}</div>
                <div className="text-sm text-ink-soft">{u.removed_at ? new Date(u.removed_at).toLocaleDateString() : "—"}</div>
                <div>
                  {u.archived_at ? (
                    <span className="inline-flex items-center rounded-md bg-warning-bg px-2 py-1 text-[11px] font-medium text-warning">
                      Archived · {u.purge_status === "pending" ? "marked for data purging" : u.purge_status ?? "purged"}
                    </span>
                  ) : (
                    <span className="inline-flex items-center rounded-md bg-danger-bg px-2 py-1 text-[11px] font-medium text-danger">Removed</span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {!u.archived_at && (
                    <>
                      <button
                        onClick={() => void handleArchiveUser(u)}
                        disabled={busyId === u.id}
                        className="px-3 h-8 rounded-md text-xs font-medium border border-primary text-primary hover:bg-primary hover:text-primary-foreground transition-colors disabled:opacity-50"
                      >
                        Archive
                      </button>
                      <button
                        onClick={() => void handleRestoreUser(u)}
                        disabled={busyId === u.id}
                        className="px-3 h-8 rounded-md text-xs font-medium border border-line text-ink-soft hover:bg-paper hover:text-ink transition-colors disabled:opacity-50"
                      >
                        Restore
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </Panel>
    {delUser && (
      <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 p-4">
        <div className="bg-surface-raised rounded-lg shadow-2xl w-full max-w-md p-6 animate-fade-in">
          <h3 className="text-base font-semibold text-danger mb-1">Delete account</h3>
          <p className="text-sm text-ink mb-3">
            {delUser.full_name} <span className="text-ink-soft">({delUser.email})</span> will be deleted permanently. This can't be undone.
          </p>
          {delError && <div className="mb-3 rounded-md bg-danger-bg px-3 py-2 text-sm text-danger">{delError}</div>}
          {delImpact && (
            <ul className="mb-3 text-xs text-ink-soft space-y-1 list-disc pl-5">
              <li>Removed with the account: {delImpact.timesheets} timesheet(s) ({delImpact.approved_timesheets} submitted or approved), {delImpact.leaves} leave(s), {delImpact.assignments} project assignment(s).</li>
              {delImpact.direct_reports > 0 && <li>{delImpact.direct_reports} person/people who report to them will have no manager.</li>}
              {delImpact.projects_managed > 0 && <li>{delImpact.projects_managed} project(s) they manage will have no manager.</li>}
              {delImpact.tasks_owned > 0 && <li>{delImpact.tasks_owned} task(s) they own will be unassigned.</li>}
            </ul>
          )}
          <label className="block text-xs font-semibold uppercase tracking-wide text-ink-soft mb-1" htmlFor="del-confirm">
            Type the email to confirm
          </label>
          <input
            id="del-confirm"
            value={delConfirm}
            onChange={(e) => setDelConfirm(e.target.value)}
            placeholder={delUser.email}
            autoComplete="off"
            className="w-full h-9 rounded-md border border-line bg-surface px-3 text-sm text-ink"
          />
          <div className="flex gap-3 mt-5">
            <button onClick={() => setDelUser(null)}
              className="flex-1 h-9 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors">
              Cancel
            </button>
            <button
              onClick={confirmDelete}
              disabled={delBusy || !delImpact || delConfirm.trim().toLowerCase() !== delUser.email.toLowerCase()}
              className="flex-1 h-9 rounded-md bg-danger text-white text-sm font-semibold hover:opacity-90 transition-opacity disabled:opacity-50"
            >
              {delBusy ? "Deleting…" : "Delete permanently"}
            </button>
          </div>
        </div>
      </div>
    )}
    {editing && (
      <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 p-4">
        <div className="bg-surface-raised rounded-lg shadow-2xl w-full max-w-md p-6 animate-fade-in">
          <h3 className="text-base font-semibold text-ink mb-4">Edit user</h3>
          {editError && <div className="mb-3 rounded-md bg-danger-bg px-3 py-2 text-sm text-danger">{editError}</div>}
          <label className="block text-xs font-semibold uppercase tracking-wide text-ink-soft mb-1" htmlFor="edit-user-name">
            Full name
          </label>
          <input
            id="edit-user-name"
            value={editName}
            onChange={(e) => setEditName(e.target.value)}
            aria-invalid={!!editNameProblem}
            className={`w-full h-9 rounded-md border bg-surface px-3 text-sm text-ink ${editNameProblem ? "border-danger mb-1" : "border-line mb-3"}`}
          />
          {editNameProblem && <p className="mb-3 text-[11px] text-danger">{editNameProblem}</p>}
          <label className="block text-xs font-semibold uppercase tracking-wide text-ink-soft mb-1" htmlFor="edit-user-email">
            Email
          </label>
          <input
            id="edit-user-email"
            type="email"
            value={editEmail}
            onChange={(e) => setEditEmail(e.target.value)}
            disabled={editing.auth_provider !== "local"}
            aria-invalid={!!editEmailProblem}
            className={`w-full h-9 rounded-md border bg-surface px-3 text-sm text-ink disabled:opacity-60 ${editEmailProblem ? "border-danger" : "border-line"}`}
          />
          {editEmailProblem && <p className="mt-1 text-[11px] text-danger">{editEmailProblem}</p>}
          {editing.auth_provider !== "local" && (
            <p className="mt-1 text-[11px] text-ink-faint">This account signs in with Google, Microsoft or Apple, so the email can't be changed.</p>
          )}
          {editing.auth_provider === "local" && (canGrantAdmin || editing.role !== "admin") && (
            <div className="mt-5 pt-4 border-t border-line">
              <label className="block text-xs font-semibold uppercase tracking-wide text-ink-soft mb-1" htmlFor="reset-pw">
                Reset password
              </label>
              <div className="flex gap-2">
                <input
                  id="reset-pw"
                  type="text"
                  autoComplete="off"
                  value={newPw}
                  onChange={(e) => setNewPw(e.target.value)}
                  placeholder="New password (blank = generate)"
                  className="flex-1 h-9 rounded-md border border-line bg-surface px-3 text-sm text-ink"
                />
                <button
                  onClick={resetPassword}
                  disabled={pwBusy}
                  className="h-9 px-3 rounded-md border border-line text-sm font-medium text-ink hover:bg-paper disabled:opacity-60"
                >
                  {pwBusy ? "Resetting…" : "Reset"}
                </button>
              </div>
              {pwMsg && (
                <p className={`mt-2 text-xs ${pwMsg.ok ? "text-success" : "text-danger"}`}>
                  {pwMsg.text}
                  {pwMsg.temp && (
                    <>
                      {" "}Temporary password: <span className="font-mono select-all text-ink">{pwMsg.temp}</span> (shown once. Share it securely.)
                    </>
                  )}
                </p>
              )}
            </div>
          )}
          <div className="flex gap-3 mt-5">
            <button
              onClick={() => setEditing(null)}
              className="flex-1 h-9 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors"
            >
              Cancel
            </button>
            <button
              onClick={saveEdit}
              disabled={editSaving || !editName.trim() || !editEmail.trim() || !!editNameProblem || !!editEmailProblem}
              className="flex-1 h-9 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60"
            >
              {editSaving ? "Saving…" : "Save"}
            </button>
          </div>
        </div>
      </div>
    )}
    </div>
  );
}
