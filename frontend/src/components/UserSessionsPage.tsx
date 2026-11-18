// User Session Management (superuser only). Lists every live sign-in (one row per device / browser) and lets the
// superuser end one session, or sign a person out everywhere. Ending a session stops that device from renewing
// its access; a token it already holds keeps working until it expires (a few minutes), so it is not instant.
import { useCallback, useEffect, useMemo, useState } from "react";
import { Panel } from "../lib/ui";
import { ApiError, sessionsApi, type SessionOut } from "../lib/api";

function fmt(iso: string): string {
  const d = new Date(iso.includes("T") || iso.endsWith("Z") ? iso : iso.replace(" ", "T") + "Z");
  return isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

const ROLE_LABEL: Record<string, string> = { superuser: "Super user", admin: "Admin", manager: "Manager", employee: "Employee" };

export default function UserSessionsPage({ currentUserId }: { currentUserId: string }) {
  const [rows, setRows] = useState<SessionOut[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [updated, setUpdated] = useState<Date | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await sessionsApi.list());
      setUpdated(new Date());
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load sessions.");
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    return (rows ?? []).filter((r) => !t || r.full_name.toLowerCase().includes(t) || r.email.toLowerCase().includes(t));
  }, [rows, q]);

  // One line per person: how many devices they are signed in on.
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    (rows ?? []).forEach((r) => m.set(r.user_id, (m.get(r.user_id) ?? 0) + 1));
    return m;
  }, [rows]);

  async function run(key: string, fn: () => Promise<{ message: string }>) {
    setBusy(key);
    setError(null);
    try {
      const r = await fn();
      setNotice(r.message);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "That didn't work.");
    } finally {
      setBusy(null);
    }
  }

  const people = counts.size;
  return (
    <div className="max-w-6xl space-y-4">
      <Panel
        title="Active sessions"
        subtitle={`${rows?.length ?? 0} session${(rows?.length ?? 0) === 1 ? "" : "s"} across ${people} ${people === 1 ? "person" : "people"}. Ending a session signs that device out once its current access token expires (a few minutes).`}
        right={
          <div className="flex items-center gap-2">
            {updated && <span className="text-[11px] text-ink-faint">Updated {updated.toLocaleTimeString()}</span>}
            <button onClick={() => void load()} className="px-3 h-8 rounded-md text-xs font-medium border border-line text-ink-soft hover:bg-paper hover:text-ink">Refresh</button>
          </div>
        }
      >
        <div className="p-4 border-b border-line">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name or email…" className="w-full max-w-sm h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface" />
        </div>
        {error && <p className="px-5 pt-3 text-sm text-danger">{error}</p>}
        {notice && <p className="px-5 pt-3 text-sm text-success">{notice}</p>}
        <div className="grid grid-cols-[minmax(200px,1.5fr)_110px_minmax(120px,1fr)_160px_160px_minmax(200px,1fr)] gap-3 px-5 py-2.5 bg-paper text-[11px] font-semibold uppercase tracking-wide text-ink-soft">
          <div>User</div><div>Access</div><div>Organization</div><div>Signed in</div><div>Session expires</div><div className="text-right">Action</div>
        </div>
        {rows === null ? (
          <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
        ) : shown.length === 0 ? (
          <p className="px-5 py-6 text-sm text-ink-soft">No active sessions.</p>
        ) : (
          shown.map((r) => (
            <div key={r.id} className="grid grid-cols-[minmax(200px,1.5fr)_110px_minmax(120px,1fr)_160px_160px_minmax(200px,1fr)] items-center gap-3 px-5 py-3 border-t border-line text-sm">
              <div className="min-w-0">
                <div className="font-medium text-ink truncate">{r.full_name}{r.user_id === currentUserId ? " (you)" : ""}</div>
                <div className="text-xs text-ink-soft truncate">{r.email}{!r.is_active ? " · disabled" : ""}</div>
              </div>
              <div className="text-xs text-ink-soft">{ROLE_LABEL[r.role] ?? r.role}</div>
              <div className="text-xs text-ink-soft truncate">{r.organization ?? "—"}</div>
              <div className="text-xs text-ink-soft">{fmt(r.signed_in_at)}</div>
              <div className="text-xs text-ink-soft">{fmt(r.expires_at)}</div>
              <div className="flex justify-end gap-2">
                <button disabled={busy === r.id} onClick={() => void run(r.id, () => sessionsApi.end(r.id))} className="px-3 h-8 rounded-md text-xs font-medium border border-line text-ink-soft hover:bg-paper hover:text-ink disabled:opacity-40">End session</button>
                {(counts.get(r.user_id) ?? 0) > 1 && (
                  <button disabled={busy === "u" + r.user_id} onClick={() => void run("u" + r.user_id, () => sessionsApi.endAllForUser(r.user_id))} className="px-3 h-8 rounded-md text-xs font-medium border border-danger text-danger hover:bg-danger hover:text-white disabled:opacity-40">Sign out all ({counts.get(r.user_id)})</button>
                )}
              </div>
            </div>
          ))
        )}
      </Panel>
    </div>
  );
}
