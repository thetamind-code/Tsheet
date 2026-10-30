// Approval Delegation (manager). Hand your timesheet approvals, for a period of
// time, either to a colleague (by email) or to the AI agent. The AI agent
// approves submitted timesheets that pass its checks and leaves the rest
// pending for a human.
import { useEffect, useState } from "react";
import { Panel } from "../lib/ui";
import { ApiError, delegationsApi, type AiRules, type AiRunOut, type DelegationMode, type DelegationOut } from "../lib/api";
import { formatShortDate, toISODate } from "../lib/dates";

const inputCls = "h-9 w-full rounded-md border border-line bg-surface px-2.5 text-sm text-ink disabled:opacity-50";

const STATUS_STYLE: Record<string, string> = {
  active: "bg-success-bg text-success",
  upcoming: "bg-warning-bg text-warning",
  expired: "bg-paper text-ink-soft",
  revoked: "bg-paper text-ink-soft",
};

const DEFAULT_RULES = { requireHours: true, maxDay: "12", maxWeek: "60", withinAssignment: true };

function rulesSummary(r: AiRules | null): string {
  if (!r) return "";
  const parts: string[] = [];
  if (r.require_hours) parts.push("hours logged");
  parts.push(r.max_day_hours ? `max ${r.max_day_hours}h/day` : "no daily limit");
  parts.push(r.max_week_hours ? `max ${r.max_week_hours}h/week` : "no weekly limit");
  if (r.within_assignment) parts.push("inside assignment");
  return parts.join(" · ");
}

function period(d: DelegationOut) {
  return `${formatShortDate(d.start_date)} – ${formatShortDate(d.end_date)}`;
}

export default function ApprovalDelegationPage() {
  const today = toISODate(new Date());
  const [given, setGiven] = useState<DelegationOut[] | null>(null);
  const [received, setReceived] = useState<DelegationOut[]>([]);
  const [mode, setMode] = useState<DelegationMode>("person");
  const [email, setEmail] = useState("");
  const [start, setStart] = useState(today);
  const [end, setEnd] = useState("");
  const [rules, setRules] = useState(DEFAULT_RULES);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [aiResult, setAiResult] = useState<AiRunOut | null>(null);

  function reload() {
    delegationsApi.given().then(setGiven).catch(() => setError("Couldn't load your delegations."));
    delegationsApi.received().then(setReceived).catch(() => setReceived([]));
  }
  useEffect(reload, []);

  function rulesPayload(): AiRules {
    const num = (v: string) => (v.trim() === "" ? null : Number(v));
    return {
      require_hours: rules.requireHours,
      max_day_hours: num(rules.maxDay),
      max_week_hours: num(rules.maxWeek),
      within_assignment: rules.withinAssignment,
    };
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setAiResult(null);
    setBusy(true);
    try {
      await delegationsApi.create({
        mode,
        delegate_email: mode === "person" ? email.trim() : undefined,
        start_date: start,
        end_date: end,
        ai_rules: mode === "ai" ? rulesPayload() : undefined,
      });
      if (mode === "ai") {
        // Catch anything already waiting for approval.
        setAiResult(await delegationsApi.runAi().catch(() => null));
      }
      setNotice("Delegation saved.");
      setEmail("");
      setEnd("");
      reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the delegation.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRevoke(d: DelegationOut) {
    if (!confirm("Revoke this delegation? Approvals go back to you straight away.")) return;
    setError(null);
    try {
      await delegationsApi.revoke(d.id);
      reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't revoke the delegation.");
    }
  }

  const validLimit = (v: string, max: number) => v.trim() === "" || (Number(v) > 0 && Number(v) <= max);
  const rulesOk = mode !== "ai" || (validLimit(rules.maxDay, 24) && validLimit(rules.maxWeek, 168));
  const canSave = !!start && !!end && end >= start && (mode === "ai" || email.trim().length > 3) && rulesOk && !busy;

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <p className="text-sm text-ink-soft">Hand your timesheet approvals to someone else, or to the AI agent, for a period of time.</p>

      <Panel title="New delegation">
        <form onSubmit={handleCreate} className="px-5 py-4 space-y-4">
          <div className="flex flex-wrap gap-2">
            {([
              ["person", "A person"],
              ["ai", "AI agent"],
            ] as const).map(([value, label]) => (
              <button
                key={value}
                type="button"
                onClick={() => setMode(value)}
                className={`h-9 px-4 rounded-md text-sm font-medium border ${
                  mode === value ? "bg-primary text-primary-foreground border-primary" : "border-line text-ink-soft hover:bg-paper"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {mode === "person" ? (
            <label className="block text-xs font-medium text-ink-soft">
              Email of the person to delegate to
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="colleague@company.com"
                className={inputCls + " mt-1"}
              />
              <span className="block mt-1 font-normal">They must be a manager. They will see your team's timesheets in Approvals during the period.</span>
            </label>
          ) : (
            <fieldset className="rounded-md border border-line bg-paper px-4 py-3 space-y-3">
              <legend className="px-1 text-xs font-semibold text-ink-soft uppercase tracking-wide">Approval rules</legend>
              <p className="text-xs text-ink-soft">
                During the period the AI agent approves a submitted timesheet only when it passes every rule below. Anything
                else stays Pending for you (you get a notification with the reason).
              </p>
              <label className="flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  checked={rules.requireHours}
                  onChange={(e) => setRules({ ...rules, requireHours: e.target.checked })}
                />
                Timesheet must have hours logged
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <label className="block text-xs font-medium text-ink-soft">
                  Max hours in a day
                  <input
                    type="number" min={0.5} max={24} step={0.5}
                    value={rules.maxDay}
                    onChange={(e) => setRules({ ...rules, maxDay: e.target.value })}
                    placeholder="No limit"
                    className={inputCls + " mt-1"}
                  />
                </label>
                <label className="block text-xs font-medium text-ink-soft">
                  Max hours in a week
                  <input
                    type="number" min={1} max={168} step={0.5}
                    value={rules.maxWeek}
                    onChange={(e) => setRules({ ...rules, maxWeek: e.target.value })}
                    placeholder="No limit"
                    className={inputCls + " mt-1"}
                  />
                </label>
              </div>
              <label className="flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  checked={rules.withinAssignment}
                  onChange={(e) => setRules({ ...rules, withinAssignment: e.target.checked })}
                />
                Every entry must fall inside the employee's project assignment
              </label>
              {!rulesOk && <p className="text-xs text-danger">Hour limits must be between 0 and 24 (day) and 168 (week), or left blank for no limit.</p>}
            </fieldset>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block text-xs font-medium text-ink-soft">
              From
              <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className={inputCls + " mt-1"} />
            </label>
            <label className="block text-xs font-medium text-ink-soft">
              To
              <input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} className={inputCls + " mt-1"} />
            </label>
          </div>

          {error && <p className="text-sm text-danger">{error}</p>}
          {notice && <p className="text-sm text-success">{notice}</p>}
          {aiResult && (
            <div className="text-sm text-ink bg-paper border border-line rounded-md px-3 py-2 space-y-1">
              <p>AI agent approved {aiResult.approved} waiting timesheet{aiResult.approved === 1 ? "" : "s"}.</p>
              {aiResult.held.map((h) => (
                <p key={h.timesheet_id} className="text-xs text-ink-soft">
                  Left for you: {h.employee} (week of {formatShortDate(h.week_start_date)}) — {h.reasons.join("; ")}
                </p>
              ))}
            </div>
          )}

          <button
            type="submit"
            disabled={!canSave}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover disabled:opacity-50"
          >
            {busy ? "Saving…" : "Save delegation"}
          </button>
        </form>
      </Panel>

      <Panel title="Delegations I've given">
        <DelegationTable
          rows={given}
          empty="You haven't delegated your approvals."
          who={(d) => (d.mode === "ai" ? "AI agent" : `${d.delegate_name} (${d.delegate_email})`)}
          detail={(d) => (d.mode === "ai" ? rulesSummary(d.ai_rules) : "")}
          onRevoke={handleRevoke}
        />
      </Panel>

      {received.length > 0 && (
        <Panel title="Delegated to me">
          <DelegationTable rows={received} empty="" who={(d) => d.manager_name} whoLabel="From" />
        </Panel>
      )}
    </div>
  );
}

function DelegationTable({
  rows,
  empty,
  who,
  detail,
  whoLabel = "Delegate",
  onRevoke,
}: {
  rows: DelegationOut[] | null;
  empty: string;
  who: (d: DelegationOut) => string;
  detail?: (d: DelegationOut) => string;
  whoLabel?: string;
  onRevoke?: (d: DelegationOut) => void;
}) {
  if (!rows) return <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="border-b border-line bg-paper">
            {[whoLabel, "Period", "Status", ""].map((h, i) => (
              <th key={i} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => (
            <tr key={d.id} className="border-b border-line last:border-0">
              <td className="px-5 py-3.5 text-sm text-ink font-medium">
                {who(d)}
                {detail && detail(d) && <span className="block text-xs font-normal text-ink-soft mt-0.5">{detail(d)}</span>}
              </td>
              <td className="px-5 py-3.5 text-sm text-ink-soft">{period(d)}</td>
              <td className="px-5 py-3.5">
                <span className={`inline-block px-2 py-0.5 rounded text-xs font-medium capitalize ${STATUS_STYLE[d.status]}`}>{d.status}</span>
              </td>
              <td className="px-5 py-3.5 text-right">
                {onRevoke && (d.status === "active" || d.status === "upcoming") && (
                  <button onClick={() => onRevoke(d)} className="text-xs font-medium text-danger hover:underline">
                    Revoke
                  </button>
                )}
              </td>
            </tr>
          ))}
          {rows.length === 0 && (
            <tr>
              <td colSpan={4} className="px-5 py-10 text-center text-sm text-ink-soft">{empty}</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
