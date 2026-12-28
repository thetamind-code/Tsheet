// Trial Requests — superuser-only. Prospects ask for a free trial on the landing page; nothing is created until a
// superuser approves here. Approving sets up the prospect's organization, an Admin login and a short-lived licence
// seat, then emails them a link to choose a password (see backend/app/services/trial_service.py).
// The "Trial settings" panel controls which trial lengths can be picked (default 5 / 7 / 14 days).
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError } from "../lib/api";
import { trialApi, type TrialApproved, type TrialPlan, type TrialRequest, type TrialSettings } from "../lib/trialApi";
import { FilterTabs, Panel, StatusBadge, XIcon } from "../lib/ui";

const input = "h-9 px-3 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary";
const btnPrimary = "h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60";
const btnGhost = "h-9 px-4 rounded-md border border-line bg-surface text-ink text-sm font-medium hover:bg-paper transition-colors disabled:opacity-60";

const TABS = ["Pending", "Active", "Expired", "Rejected", "All"] as const;
const LABEL: Record<string, string> = { pending: "Pending", active: "Active", expired: "Expired", rejected: "Rejected" };

function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

function errText(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong. Please try again.";
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-black/40" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title} className="w-full max-w-[480px] max-h-[92vh] overflow-y-auto bg-surface rounded-lg border border-line shadow-xl">
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          <button onClick={onClose} aria-label="Close" className="text-ink-soft hover:text-ink p-1"><XIcon /></button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------- Settings ---

function SettingsPanel({ plans, onSaved }: { plans: TrialPlan[]; onSaved: (s: TrialSettings) => void }) {
  const [s, setS] = useState<TrialSettings | null>(null);
  const [newDay, setNewDay] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => { trialApi.getSettings().then(setS).catch((e) => setMsg({ ok: false, text: errText(e) })); }, []);
  if (!s) return <Panel title="Trial settings"><p className="px-5 py-4 text-sm text-ink-soft">{msg?.text ?? "Loading…"}</p></Panel>;

  const addDay = () => {
    const n = Math.floor(Number(newDay));
    if (!n || n < 1 || n > 90) { setMsg({ ok: false, text: "Enter a number of days between 1 and 90." }); return; }
    if (s.allowed_days.includes(n)) { setNewDay(""); return; }
    if (s.allowed_days.length >= 6) { setMsg({ ok: false, text: "You can offer at most 6 trial lengths." }); return; }
    setS({ ...s, allowed_days: [...s.allowed_days, n].sort((a, b) => a - b) });
    setNewDay(""); setMsg(null);
  };
  const removeDay = (d: number) => {
    if (s.allowed_days.length === 1) { setMsg({ ok: false, text: "Keep at least one trial length." }); return; }
    const rest = s.allowed_days.filter((x) => x !== d);
    setS({ ...s, allowed_days: rest, default_days: s.default_days === d ? rest[0] : s.default_days });
    setMsg(null);
  };
  async function save() {
    setBusy(true); setMsg(null);
    try {
      const saved = await trialApi.saveSettings(s!);
      setS(saved); onSaved(saved); setMsg({ ok: true, text: "Saved." });
    } catch (e) { setMsg({ ok: false, text: errText(e) }); } finally { setBusy(false); }
  }

  return (
    <Panel title="Trial settings" subtitle="What you can choose when approving, and whether the landing page accepts new requests.">
      <div className="p-5 space-y-5">
        <label className="flex items-center gap-2.5 text-sm text-ink cursor-pointer">
          <input type="checkbox" checked={s.enabled} onChange={(e) => setS({ ...s, enabled: e.target.checked })} className="w-4 h-4 accent-[var(--color-primary)]" />
          Accept new trial requests on the landing page
          <span className="text-xs text-ink-soft">(the "Start free trial" button is hidden when this is off)</span>
        </label>

        <div>
          <label className="flex items-center gap-2.5 text-sm text-ink cursor-pointer">
            <input type="checkbox" checked={s.sample_data} onChange={(e) => setS({ ...s, sample_data: e.target.checked })} className="w-4 h-4 accent-[var(--color-primary)]" />
            Add sample data to every new trial
          </label>
          <p className="text-xs text-ink-soft mt-1 ml-[26px]">
            1 project, 2 positions, 2 bill codes, a manager and an employee (reporting to the manager) assigned to the project, and 1 task each.
            Needs at least 3 seats.
          </p>
        </div>

        <div>
          <div className="text-xs font-medium text-ink-soft mb-2">Trial lengths you can choose from</div>
          <div className="flex flex-wrap items-center gap-2">
            {s.allowed_days.map((d) => (
              <span key={d} className="inline-flex items-center gap-1.5 h-8 pl-3 pr-1.5 rounded-full bg-primary-soft text-primary text-sm font-medium">
                {d} days
                <button onClick={() => removeDay(d)} aria-label={`Remove ${d} days`} className="w-5 h-5 rounded-full flex items-center justify-center hover:bg-primary/10"><XIcon size={10} /></button>
              </span>
            ))}
            <input aria-label="Add trial length in days" type="number" min={1} max={90} placeholder="Days" value={newDay} onChange={(e) => setNewDay(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), addDay())} className={`${input} w-24`} />
            <button onClick={addDay} className={btnGhost}>Add</button>
          </div>
        </div>

        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <label className="block text-xs font-medium text-ink-soft">Default length
            <select value={s.default_days} onChange={(e) => setS({ ...s, default_days: Number(e.target.value) })} className={`${input} w-full mt-1.5`}>
              {s.allowed_days.map((d) => <option key={d} value={d}>{d} days</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium text-ink-soft">Licence plan
            <select value={s.plan_key ?? ""} onChange={(e) => setS({ ...s, plan_key: e.target.value || null })} className={`${input} w-full mt-1.5`}>
              <option value="">First plan</option>
              {plans.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium text-ink-soft">Default seats
            <input type="number" min={1} value={s.default_seats} onChange={(e) => setS({ ...s, default_seats: Number(e.target.value) })} className={`${input} w-full mt-1.5`} />
          </label>
          <label className="block text-xs font-medium text-ink-soft">Most seats per trial
            <input type="number" min={1} value={s.max_seats} onChange={(e) => setS({ ...s, max_seats: Number(e.target.value) })} className={`${input} w-full mt-1.5`} />
          </label>
        </div>

        <div className="flex items-center gap-3">
          <button onClick={save} disabled={busy} className={btnPrimary}>{busy ? "Saving…" : "Save settings"}</button>
          {msg && <span role={msg.ok ? "status" : "alert"} className={`text-xs ${msg.ok ? "text-success" : "text-danger"}`}>{msg.text}</span>}
        </div>
      </div>
    </Panel>
  );
}

// ------------------------------------------------------------- Dialogs ---

function ApproveDialog({ req, settings, plans, onClose, onDone }: {
  req: TrialRequest; settings: TrialSettings; plans: TrialPlan[]; onClose: () => void; onDone: (r: TrialApproved) => void;
}) {
  const [days, setDays] = useState(settings.default_days);
  const minSeats = settings.sample_data ? 3 : 1; // the sample manager and employee each take a seat
  const [seats, setSeats] = useState(Math.max(minSeats, Math.min(Math.max(req.team_size, 1), settings.max_seats, Math.max(settings.default_seats, req.team_size))));
  const [plan, setPlan] = useState<string>(settings.plan_key ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ends = useMemo(() => { const d = new Date(); d.setDate(d.getDate() + days - 1); return d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" }); }, [days]);

  async function go() {
    setBusy(true); setError(null);
    try { onDone(await trialApi.approve(req.id, { days, seats, plan_key: plan || null })); }
    catch (e) { setError(errText(e)); setBusy(false); }
  }
  return (
    <Modal title="Approve trial" onClose={onClose}>
      <p className="text-sm text-ink"><b>{req.full_name}</b> · {req.company}<br /><span className="text-ink-soft">{req.email} · asked for about {req.team_size} {req.team_size === 1 ? "person" : "people"}</span></p>
      <div className="grid grid-cols-2 gap-4 mt-4">
        <label className="block text-xs font-medium text-ink-soft">Trial length
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={`${input} w-full mt-1.5`}>
            {settings.allowed_days.map((d) => <option key={d} value={d}>{d} days</option>)}
          </select>
        </label>
        <label className="block text-xs font-medium text-ink-soft">Seats (max {settings.max_seats})
          <input type="number" min={minSeats} max={settings.max_seats} value={seats} onChange={(e) => setSeats(Number(e.target.value))} className={`${input} w-full mt-1.5`} />
        </label>
        <label className="block text-xs font-medium text-ink-soft col-span-2">Licence plan
          <select value={plan} onChange={(e) => setPlan(e.target.value)} className={`${input} w-full mt-1.5`}>
            <option value="">{settings.plan_key ? "Default from settings" : "First plan"}</option>
            {plans.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
          </select>
        </label>
      </div>
      <div className="mt-4 rounded-md bg-paper border border-line px-3 py-2.5 text-xs text-ink-soft leading-relaxed">
        Approving creates the organization <b className="text-ink">{req.company}</b> and an Admin login for {req.email}, gives them a seat that runs
        through <b className="text-ink">{ends}</b>, and emails them a link to set their password. Access stops by itself after that date.
      </div>
      {error && <div role="alert" className="mt-3 px-3 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">{error}</div>}
      <div className="flex justify-end gap-2 mt-5">
        <button onClick={onClose} className={btnGhost} disabled={busy}>Cancel</button>
        <button onClick={go} className={btnPrimary} disabled={busy}>{busy ? "Approving…" : "Approve & send invite"}</button>
      </div>
    </Modal>
  );
}

function RejectDialog({ req, onClose, onDone }: { req: TrialRequest; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function go() {
    setBusy(true); setError(null);
    try { await trialApi.reject(req.id, reason.trim()); onDone(); } catch (e) { setError(errText(e)); setBusy(false); }
  }
  return (
    <Modal title="Reject request" onClose={onClose}>
      <p className="text-sm text-ink"><b>{req.full_name}</b> · {req.company}<br /><span className="text-ink-soft">{req.email}</span></p>
      <label className="block text-xs font-medium text-ink-soft mt-4">Note to include in the email (optional)
        <textarea rows={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className="w-full mt-1.5 px-3 py-2 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary resize-none" />
      </label>
      <p className="text-xs text-ink-soft mt-2">They'll get a short email saying the request wasn't approved.</p>
      {error && <div role="alert" className="mt-3 px-3 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}
      <div className="flex justify-end gap-2 mt-5">
        <button onClick={onClose} className={btnGhost} disabled={busy}>Cancel</button>
        <button onClick={go} className={btnPrimary} disabled={busy}>{busy ? "Rejecting…" : "Reject request"}</button>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- Page ---

export default function TrialRequestsPage() {
  const [rows, setRows] = useState<TrialRequest[] | null>(null);
  const [plans, setPlans] = useState<TrialPlan[]>([]);
  const [settings, setSettings] = useState<TrialSettings | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]>("Pending");
  const [error, setError] = useState<string | null>(null);
  const [approving, setApproving] = useState<TrialRequest | null>(null);
  const [rejecting, setRejecting] = useState<TrialRequest | null>(null);
  const [result, setResult] = useState<TrialApproved | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    try { setRows(await trialApi.list()); setError(null); } catch (e) { setError(errText(e)); }
  }, []);
  useEffect(() => {
    load();
    trialApi.plans().then(setPlans).catch(() => {});
    trialApi.getSettings().then(setSettings).catch(() => {});
  }, [load]);

  const counts = useMemo(() => {
    const c: Record<string, number> = { Pending: 0, Active: 0, Expired: 0, Rejected: 0, All: rows?.length ?? 0 };
    (rows ?? []).forEach((r) => { c[LABEL[r.state]] = (c[LABEL[r.state]] ?? 0) + 1; });
    return c;
  }, [rows]);
  const shown = (rows ?? []).filter((r) => tab === "All" || LABEL[r.state] === tab);

  async function remove(r: TrialRequest) {
    if (!window.confirm(`Delete the request from ${r.full_name} (${r.company})? This can't be undone.`)) return;
    try { await trialApi.remove(r.id); await load(); } catch (e) { setError(errText(e)); }
  }

  return (
    <div className="space-y-6 max-w-[1100px]">
      <div>
        <h1 className="text-xl font-semibold text-ink">Trial Requests</h1>
        <p className="text-sm text-ink-soft mt-1">People who asked for a free trial on the landing page. Nothing is set up until you approve a request.</p>
      </div>

      <SettingsPanel plans={plans} onSaved={setSettings} />

      {result && (
        <div className={`rounded-lg border px-4 py-3 text-sm ${result.email_sent ? "bg-success-bg border-success/30 text-success" : "bg-warning-bg border-warning/30 text-warning"}`} role="status">
          <div className="flex items-start justify-between gap-3">
            <div>
              {result.email_sent
                ? <>Approved. An invitation was emailed to <b>{result.request.email}</b>; their trial runs through <b>{fmtDate(result.request.expires_on)}</b>.</>
                : <>Approved, but the invitation email <b>couldn't be sent</b> (check Notification Settings → Email sender). Send {result.request.full_name} this link yourself — it works for 72 hours and only once:</>}
            </div>
            <button onClick={() => { setResult(null); setCopied(false); }} aria-label="Dismiss" className="shrink-0"><XIcon /></button>
          </div>
          {result.sample_data && (
            <p className={`mt-2 text-xs ${result.sample_data_ok ? "" : "font-semibold"}`}>{result.sample_data}</p>
          )}
          {!result.email_sent && result.setup_link && (
            <div className="mt-2 flex items-center gap-2">
              <input readOnly value={result.setup_link} onFocus={(e) => e.currentTarget.select()} className={`${input} flex-1 text-xs text-ink`} aria-label="Password setup link" />
              <button className={btnGhost} onClick={() => navigator.clipboard.writeText(result.setup_link!).then(() => setCopied(true))}>{copied ? "Copied" : "Copy"}</button>
            </div>
          )}
        </div>
      )}

      <Panel title="Requests" right={<FilterTabs options={[...TABS]} value={tab} onChange={(v) => setTab(v as (typeof TABS)[number])} counts={{ Pending: counts.Pending }} />}>
        {error && <div role="alert" className="m-4 px-3 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}
        {rows === null && !error && <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>}
        {rows !== null && shown.length === 0 && <p className="px-5 py-8 text-sm text-ink-soft text-center">No {tab === "All" ? "" : tab.toLowerCase() + " "}trial requests.</p>}
        <ul className="divide-y divide-line">
          {shown.map((r) => (
            <li key={r.id} className="px-5 py-4 flex flex-wrap items-start gap-x-6 gap-y-3">
              <div className="min-w-[220px] flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-sm font-semibold text-ink">{r.company}</span>
                  <StatusBadge status={LABEL[r.state]} />
                </div>
                <div className="text-sm text-ink mt-0.5">{r.full_name} · <a className="text-primary hover:underline" href={`mailto:${r.email}`}>{r.email}</a></div>
                <div className="text-xs text-ink-soft mt-0.5">
                  {r.team_size} {r.team_size === 1 ? "person" : "people"}{r.phone ? ` · ${r.phone}` : ""} · asked {fmtDate(r.requested_at)}
                </div>
                {r.message && <p className="text-xs text-ink-soft mt-2 italic leading-relaxed">“{r.message}”</p>}
              </div>

              <div className="text-xs text-ink-soft min-w-[200px] leading-relaxed">
                {r.status === "approved" && <>
                  <div><b className="text-ink">{r.trial_days}-day</b> trial · {r.seats} {r.seats === 1 ? "seat" : "seats"}</div>
                  <div>{r.state === "active" ? <>Ends {fmtDate(r.expires_on)} ({r.days_left} {r.days_left === 1 ? "day" : "days"} left)</> : <>Ended {fmtDate(r.expires_on)}</>}</div>
                  <div>Organization: {r.organization_name ?? "—"}</div>
                  <div>Approved by {r.decided_by_name ?? "—"} on {fmtDate(r.decided_at)}</div>
                </>}
                {r.status === "rejected" && <>
                  <div>Rejected by {r.decided_by_name ?? "—"} on {fmtDate(r.decided_at)}</div>
                  {r.reject_reason && <div>Note: {r.reject_reason}</div>}
                </>}
              </div>

              <div className="flex items-center gap-2 ml-auto">
                {r.status === "pending" && settings && <>
                  <button onClick={() => setApproving(r)} className={btnPrimary}>Approve</button>
                  <button onClick={() => setRejecting(r)} className={btnGhost}>Reject</button>
                </>}
                {r.status !== "approved" && <button onClick={() => remove(r)} className="h-9 px-3 text-sm text-danger hover:underline">Delete</button>}
              </div>
            </li>
          ))}
        </ul>
      </Panel>

      {approving && settings && (
        <ApproveDialog req={approving} settings={settings} plans={plans} onClose={() => setApproving(null)}
          onDone={(r) => { setApproving(null); setResult(r); setCopied(false); load(); }} />
      )}
      {rejecting && <RejectDialog req={rejecting} onClose={() => setRejecting(null)} onDone={() => { setRejecting(null); load(); }} />}
    </div>
  );
}
