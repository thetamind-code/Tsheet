// Activation Codes — superuser-only. Register a license activation code
// produced by the separate codegen/ app (a vendor/ops tool — this page
// never generates one itself), then map users onto it, up to the code's
// seat count.
//
// The code itself carries its plan, seat count, and expiry date, signed
// so this page can't be fed a made-up combination — the backend decodes
// and verifies it server-side (see backend/app/services/activation_code.py).
// That's why this form only asks for the code and the organization it is for.
// Licenses are per organization: a renewal registered while one is running
// is "scheduled" and starts the day after the current one ends; Expire /
// Activate switch a license by hand. Once a code's
// expiry date passes, the backend itself stops granting login access to
// anyone assigned to it (app/services/auth_service.py) — this page just
// reflects that in `is_expired` and blocks new assignments to it.
//
// Reachable only by users who pass the backend's superuser gate (role
// "admin" AND is_superuser — see app/dependencies.py:require_superuser on
// the backend). Every write here is re-checked server-side.
import { useEffect, useMemo, useState } from "react";
import { Avatar, CheckIcon, Panel, SearchIcon, XIcon } from "../lib/ui";
import {
  ApiError,
  featureManagementApi,
  licensingApi,
  usersApi,
  type ActivationCodeOut,
  organizationsApi,
  type AppFeatureOut,
  type OrganizationOut,
  type User,
} from "../lib/api";

/** Whole days from today to a YYYY-MM-DD date (negative once it has passed). */
function daysUntil(isoDate: string): number {
  const [y, m, d] = isoDate.split("-").map(Number);
  const target = new Date(y, (m || 1) - 1, d || 1).getTime();
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.round((target - today) / 86_400_000);
}

/** Header row that opens / closes a section of a license card. */
function SectionToggle({ open, onClick, children, right }: { open: boolean; onClick: () => void; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <button type="button" onClick={onClick} aria-expanded={open} className="flex items-center gap-1.5 text-left group">
        <svg width="12" height="12" viewBox="0 0 12 12" className={`text-ink-faint group-hover:text-ink transition-transform ${open ? "rotate-90" : ""}`} aria-hidden>
          <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="text-xs font-semibold text-ink">{children}</span>
      </button>
      {right}
    </div>
  );
}

function shortCode(code: string): string {
  return code.length > 30 ? `${code.slice(0, 18)}…${code.slice(-8)}` : code;
}

export default function ActivationCodesPage({ readOnly = false }: { readOnly?: boolean }) {
  // readOnly = an organization's admin: sees only their own organization's licenses (the backend enforces it)
  // and can assign / remove users on free seats, but can't register, expire, activate, delete or see the code.
  const [codes, setCodes] = useState<ActivationCodeOut[] | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [catalog, setCatalog] = useState<AppFeatureOut[]>([]);
  const [error, setError] = useState<string | null>(null);

  // New-code form
  const [newCode, setNewCode] = useState("");
  const [newOrg, setNewOrg] = useState("");
  const [orgs, setOrgs] = useState<OrganizationOut[]>([]);
  const [filterOrg, setFilterOrg] = useState("");
  const [info, setInfo] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  function reload() {
    licensingApi
      .listActivationCodes(filterOrg || undefined)
      .then(setCodes)
      .catch(() => setError("Couldn't load activation codes."));
  }

  useEffect(reload, [filterOrg]);
  useEffect(() => {
    if (!readOnly)
      organizationsApi
        .list()
        .then((all) => setOrgs(all.filter((o) => o.is_active)))
        .catch(() => {
          // Non-fatal — the organization pickers just stay empty.
        });
    usersApi
      .list()
      .then((all) => setUsers(all.filter((u) => u.role !== "admin")))
      .catch(() => {
        // Non-fatal — the assign picker just stays short.
      });
    featureManagementApi
      .list()
      .then(setCatalog)
      .catch(() => {
        // Non-fatal — the "features included" row just stays empty.
      });
  }, []);

  async function handleCreate() {
    if (!newCode.trim() || !newOrg) return;
    setCreating(true);
    setError(null);
    setInfo(null);
    try {
      const created = await licensingApi.createActivationCode(newCode.trim(), newOrg);
      setInfo(created.note);
      setNewCode("");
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

  async function runAction(codeId: string, fn: () => Promise<ActivationCodeOut>, failMsg: string) {
    setBusyKey(codeId);
    setError(null);
    setInfo(null);
    try {
      const out = await fn();
      setInfo(out.note);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : failMsg);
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

  /** Assigns each picked user in turn (there's no bulk endpoint — each call
   * is checked server-side against seats and expiry). Returns the names that
   * failed, so the card can say exactly who didn't go through. */
  async function handleAssignMany(codeId: string, userIds: string[]): Promise<string[]> {
    const failed: string[] = [];
    for (const id of userIds) {
      try {
        await licensingApi.assignUserToCode(codeId, id);
      } catch (e) {
        const u = users.find((x) => x.id === id);
        failed.push(`${u?.full_name ?? id}${e instanceof ApiError ? ` (${e.message})` : ""}`);
      }
    }
    reload();
    return failed;
  }

  return (
    <div className="space-y-4 max-w-5xl">
      {readOnly && error && <p className="text-sm text-danger">{error}</p>}
      {readOnly && info && !error && <p className="text-sm text-ink-soft">{info}</p>}
      {!readOnly && (
      <Panel
        title="Register an activation code"
        subtitle="Paste a code from the Activation Code Generator and pick the organization it is for. If that organization already has a running license, this one is scheduled as the renewal and starts the day after the current one ends."
      >
        <div className="p-5 flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[280px]">
            <label className="text-[11px] font-medium text-ink-soft">Code</label>
            <input
              value={newCode}
              onChange={(e) => setNewCode(e.target.value)}
              placeholder="AC-eyJwbGFuIjoic3RhbmRhcmQi...-4f2a9c1b..."
              className="mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface font-mono"
            />
          </div>
          <div className="min-w-[200px]">
            <label className="text-[11px] font-medium text-ink-soft">Organization</label>
            <select
              value={newOrg}
              onChange={(e) => setNewOrg(e.target.value)}
              className="mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface"
            >
              <option value="">Select organization…</option>
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </div>
          <button
            onClick={handleCreate}
            disabled={creating || !newCode.trim() || !newOrg}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
          >
            {creating ? "Registering…" : "Register code"}
          </button>
        </div>
        {error && <div className="px-5 pb-4 text-sm text-danger">{error}</div>}
        {info && !error && <div className="px-5 pb-4 text-sm text-ink-soft">{info}</div>}
      </Panel>
      )}

      {!readOnly && (
      <div className="flex items-center gap-2">
        <label className="text-xs font-medium text-ink-soft">Show licenses for</label>
        <select
          value={filterOrg}
          onChange={(e) => setFilterOrg(e.target.value)}
          className="h-8 px-2 rounded-md border border-line text-xs text-ink bg-surface"
        >
          <option value="">All organizations</option>
          {orgs.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
      </div>
      )}

      {!codes && <p className="text-sm text-ink-soft">Loading…</p>}
      {codes && codes.length === 0 && (
        <Panel title="Licenses">
          <div className="px-5 py-8 text-center text-sm text-ink-soft">
            {readOnly ? "No license has been registered for your organization yet." : "No activation codes registered yet."}
          </div>
        </Panel>
      )}
      {codes &&
        codes.map((c) => (
          <LicenseCard
            key={c.id}
            code={c}
            users={users}
            readOnly={readOnly}
            orgs={orgs}
            catalog={catalog}
            busyKey={busyKey}
            onExpire={() => {
              if (window.confirm(`Expire this ${c.plan_name} license for ${c.organization_name ?? "its organization"} now? Assigned users lose access unless a scheduled renewal takes over.`))
                runAction(c.id, () => licensingApi.expireLicense(c.id), "Couldn't expire that license.");
            }}
            onActivate={() => runAction(c.id, () => licensingApi.activateLicense(c.id), "Couldn't activate that license.")}
            onSetOrg={(orgId) => runAction(c.id, () => licensingApi.setCodeOrganization(c.id, orgId), "Couldn't set the organization.")}
            onDelete={() => handleDeleteCode(c.id)}
            onUnassign={(userId) => handleUnassign(c.id, userId)}
            onAssignMany={(ids) => handleAssignMany(c.id, ids)}
          />
        ))}
    </div>
  );
}

function LicenseCard({
  code: c,
  users,
  readOnly,
  orgs,
  catalog,
  busyKey,
  onExpire,
  onActivate,
  onSetOrg,
  onDelete,
  onUnassign,
  onAssignMany,
}: {
  code: ActivationCodeOut;
  users: User[];
  readOnly: boolean;
  orgs: OrganizationOut[];
  catalog: AppFeatureOut[];
  busyKey: string | null;
  onExpire: () => void;
  onActivate: () => void;
  onSetOrg: (orgId: string) => void;
  onDelete: () => void;
  onUnassign: (userId: string) => void;
  onAssignMany: (userIds: string[]) => Promise<string[]>;
}) {
  const [copied, setCopied] = useState(false);
  const [showFull, setShowFull] = useState(false);
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [assigning, setAssigning] = useState(false);
  const [failures, setFailures] = useState<string[]>([]);
  // Both lists start closed so a page with many licenses stays short.
  const [showAssigned, setShowAssigned] = useState(false);
  const [showAssign, setShowAssign] = useState(false);

  const remaining = Math.max(c.total_seats - c.assigned_count, 0);
  const full = remaining === 0;
  const pct = c.total_seats > 0 ? Math.min(100, Math.round((c.assigned_count / c.total_seats) * 100)) : 0;
  const days = daysUntil(c.expires_at);
  const expiringSoon = c.status === "active" && days <= 30;
  const closed = c.status === "expired" || c.status === "deactivated";
  const busy = busyKey === c.id;
  const statusLabel = { active: "Active", scheduled: "Scheduled", expired: "Expired", deactivated: "Deactivated" }[c.status];
  const statusStyle = {
    active: "bg-success-bg text-success",
    scheduled: "bg-info-bg text-info",
    expired: "bg-danger-bg text-danger",
    deactivated: "bg-warning-bg text-warning",
  }[c.status];

  const assignedIds = useMemo(() => new Set(c.assigned_users.map((u) => u.user_id)), [c.assigned_users]);
  const available = useMemo(() => {
    const q = search.trim().toLowerCase();
    return users
      .filter((u) => !assignedIds.has(u.id))
      // a license serves one organization: skip people tied to another one (the server checks inferred membership)
      .filter((u) => !c.organization_id || !u.organization_id || u.organization_id === c.organization_id)
      .filter((u) => !q || u.full_name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q));
  }, [users, assignedIds, search, c.organization_id]);

  // Features enabled on this license's plan, per the Feature Management catalog.
  const includedFeatures = catalog
    .map((f) => ({ f, a: f.assignments.find((x) => x.plan_id === c.plan_id) }))
    .filter((r) => r.a && r.a.enabled);

  function toggle(userId: string) {
    setPicked((prev) => {
      const next = new Set(prev);
      if (next.has(userId)) next.delete(userId);
      else if (next.size < remaining) next.add(userId);
      return next;
    });
  }

  function selectAllVisible() {
    setPicked((prev) => {
      const next = new Set(prev);
      for (const u of available) {
        if (next.size >= remaining) break;
        next.add(u.id);
      }
      return next;
    });
  }

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(c.code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setShowFull(true); // clipboard blocked — reveal the full code to copy by hand
    }
  }

  async function assignPicked() {
    if (picked.size === 0) return;
    setAssigning(true);
    setFailures([]);
    const failed = await onAssignMany(Array.from(picked));
    setFailures(failed);
    setPicked(new Set());
    setAssigning(false);
  }

  return (
    <Panel
      title={c.organization_name ? `${c.organization_name} · ${c.plan_name}` : c.plan_name}
      right={
        <div className="flex items-center gap-2">
          <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm text-xs font-semibold ${statusStyle}`}>
            <span className="w-1.5 h-1.5 rounded-full bg-current opacity-70" />
            {statusLabel}
            {c.status === "scheduled" && c.starts_at ? ` · from ${c.starts_at}` : ""}
          </span>
          {!readOnly && (c.status === "active" || c.status === "scheduled") && c.organization_id && (
            <button
              onClick={onExpire}
              disabled={busy}
              className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-warning-bg hover:text-warning transition-colors disabled:opacity-50"
            >
              {c.status === "scheduled" ? "Cancel renewal" : "Expire now"}
            </button>
          )}
          {!readOnly && (c.status === "deactivated" || c.status === "scheduled") && c.organization_id && (
            <button
              onClick={onActivate}
              disabled={busy}
              className="h-8 px-3 rounded-md bg-primary text-primary-foreground text-xs font-semibold disabled:opacity-50"
            >
              {c.status === "scheduled" ? "Activate now" : "Activate"}
            </button>
          )}
          {!readOnly && (
          <button
            onClick={onDelete}
            disabled={busyKey === c.id}
            className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-danger-bg hover:text-danger hover:border-danger/30 transition-colors disabled:opacity-50"
          >
            Delete
          </button>
          )}
        </div>
      }
    >
      <div className="p-5 space-y-5">
        {/* Key facts */}
        {!readOnly && !c.organization_id && (
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-warning/30 bg-warning-bg px-3 py-2">
            <span className="text-xs text-warning flex-1 min-w-[200px]">
              This older license isn't tied to an organization, so it currently counts for all of them. Pick the one it belongs to.
            </span>
            <select
              defaultValue=""
              onChange={(e) => e.target.value && onSetOrg(e.target.value)}
              disabled={busy}
              className="h-8 px-2 rounded-md border border-line text-xs text-ink bg-surface"
            >
              <option value="">Assign organization…</option>
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </div>
        )}
        <dl className="grid grid-cols-1 sm:grid-cols-4 gap-4">
          <div>
            <dt className="text-[11px] text-ink-faint">Organization</dt>
            <dd className="text-sm font-semibold text-ink">{c.organization_name ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-[11px] text-ink-faint">Plan</dt>
            <dd className="text-sm font-semibold text-ink">{c.plan_name}</dd>
          </div>
          <div>
            <dt className="text-[11px] text-ink-faint">Seats</dt>
            <dd className="text-sm font-semibold text-ink">
              {c.assigned_count} of {c.total_seats} used
              <span className="text-xs font-normal text-ink-soft"> · {remaining} available</span>
            </dd>
            <div className="mt-1.5 h-1.5 w-full rounded-full bg-paper overflow-hidden">
              <div className={`h-full rounded-full ${full ? "bg-warning" : "bg-primary"}`} style={{ width: `${pct}%` }} />
            </div>
          </div>
          <div>
            <dt className="text-[11px] text-ink-faint">Expires</dt>
            <dd className="text-sm font-semibold text-ink">
              {c.expires_at}
              <span className={`text-xs font-normal ${c.is_expired ? "text-danger" : expiringSoon ? "text-warning" : "text-ink-soft"}`}>
                {" "}
                · {c.is_expired ? `expired ${Math.abs(days)} day${Math.abs(days) === 1 ? "" : "s"} ago` : days === 0 ? "expires today" : `${days} day${days === 1 ? "" : "s"} left`}
              </span>
            </dd>
            {c.starts_at && <dd className="text-[11px] text-ink-soft">Starts {c.starts_at}</dd>}
          </div>
        </dl>

        {/* Code (superuser only) */}
        {!readOnly && (
        <div>
          <p className="text-[11px] text-ink-faint mb-1">Activation code</p>
          <div className="flex items-start gap-2">
            <p className={`flex-1 min-w-0 text-xs font-mono text-ink-soft ${showFull ? "break-all" : "truncate"}`}>
              {showFull ? c.code : shortCode(c.code)}
            </p>
            <button onClick={() => setShowFull((v) => !v)} className="text-[11px] text-ink-soft hover:text-ink flex-shrink-0">
              {showFull ? "Hide" : "Show full"}
            </button>
            <button onClick={copyCode} className="text-[11px] font-medium text-primary hover:text-primary-hover flex-shrink-0">
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
        </div>
        )}

        {/* Features included */}
        {includedFeatures.length > 0 && (
          <div>
            <p className="text-[11px] text-ink-faint mb-1.5">Features included</p>
            <div className="flex flex-wrap gap-1.5">
              {includedFeatures.map(({ f, a }) => (
                <span key={f.id} className="inline-flex items-center gap-1 text-[11px] text-ink bg-paper border border-line rounded-full px-2 py-0.5">
                  {f.name}
                  {a && !a.is_default && <span className="text-ink-faint">(optional)</span>}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Assigned users */}
        <div className="border-t border-line pt-4">
          <SectionToggle open={showAssigned} onClick={() => setShowAssigned((v) => !v)}>
            Assigned users ({c.assigned_users.length})
          </SectionToggle>
          {showAssigned && (c.assigned_users.length === 0 ? (
            <p className="text-xs text-ink-faint">No one is assigned to this license yet.</p>
          ) : (
            <div className="space-y-1.5">
              {c.assigned_users.map((u) => (
                <div key={u.user_id} className="flex items-center gap-2 pl-1">
                  <Avatar name={u.full_name} size={22} />
                  <span className="text-xs text-ink flex-1 min-w-0 truncate">
                    {u.full_name} <span className="text-ink-soft">· {u.email}</span>
                  </span>
                  <button
                    onClick={() => onUnassign(u.user_id)}
                    disabled={busyKey === `${c.id}:${u.user_id}`}
                    className="text-ink-faint hover:text-danger p-0.5"
                    aria-label={`Remove ${u.full_name}`}
                  >
                    <XIcon size={12} />
                  </button>
                </div>
              ))}
            </div>
          ))}
        </div>

        {/* Assign users (single or bulk) */}
        {closed ? (
          <p className="text-[11px] text-danger">
            {c.status === "expired"
              ? `This license expired on ${c.expires_at} — assigned users can no longer log in with it, and it can't accept new assignments.`
              : readOnly
              ? "This license was switched off — assigned users can't log in with it. Contact your product administrator."
              : "This license was expired by hand — assigned users can't log in with it until it is activated again."}
          </p>
        ) : full ? (
          <p className="text-[11px] text-ink-faint">All {c.total_seats} seats on this license are assigned.</p>
        ) : (
          <div className="border-t border-line pt-4 space-y-2">
            <SectionToggle
              open={showAssign}
              onClick={() => setShowAssign((v) => !v)}
              right={
                showAssign ? (
              <div className="relative">
                <span className="absolute left-2 top-1/2 -translate-y-1/2 text-ink-faint">
                  <SearchIcon size={12} />
                </span>
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search name or email"
                  className="h-8 w-52 pl-7 pr-2 rounded-md border border-line bg-surface text-xs text-ink"
                />
              </div>
                ) : undefined
              }
            >
              Assign users <span className="font-normal text-ink-soft">· {remaining} seat{remaining === 1 ? "" : "s"} available</span>
            </SectionToggle>

            {showAssign && (<>
            <div className="max-h-52 overflow-y-auto rounded-md border border-line divide-y divide-line">
              {available.length === 0 && (
                <p className="px-3 py-3 text-xs text-ink-faint">{search ? "No matching users." : "Everyone eligible is already assigned."}</p>
              )}
              {available.map((u) => {
                const on = picked.has(u.id);
                const disabled = !on && picked.size >= remaining;
                return (
                  <label
                    key={u.id}
                    className={`flex items-center gap-2.5 px-3 py-2 text-xs ${disabled ? "opacity-50" : "cursor-pointer hover:bg-paper"}`}
                  >
                    <input type="checkbox" checked={on} disabled={disabled} onChange={() => toggle(u.id)} className="accent-[var(--primary)]" />
                    <Avatar name={u.full_name} size={20} />
                    <span className="flex-1 min-w-0 truncate text-ink">
                      {u.full_name} <span className="text-ink-soft">· {u.email}</span>
                    </span>
                  </label>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-3 text-[11px]">
                <button onClick={selectAllVisible} disabled={available.length === 0} className="text-primary hover:text-primary-hover disabled:opacity-40">
                  Select all{available.length > remaining ? ` (first ${remaining})` : ""}
                </button>
                <button onClick={() => setPicked(new Set())} disabled={picked.size === 0} className="text-ink-soft hover:text-ink disabled:opacity-40">
                  Clear
                </button>
              </div>
              <button
                onClick={assignPicked}
                disabled={assigning || picked.size === 0}
                className="h-8 px-3 inline-flex items-center gap-1.5 rounded-md bg-primary text-primary-foreground text-xs font-semibold disabled:opacity-40"
              >
                <CheckIcon size={12} />
                {assigning ? "Assigning…" : picked.size > 1 ? `Assign ${picked.size} users` : picked.size === 1 ? "Assign 1 user" : "Assign"}
              </button>
            </div>

            {failures.length > 0 && (
              <p className="text-[11px] text-danger">Couldn't assign: {failures.join("; ")}</p>
            )}
            </>)}
          </div>
        )}
      </div>
    </Panel>
  );
}
