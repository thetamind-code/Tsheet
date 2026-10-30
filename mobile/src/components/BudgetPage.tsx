// Budget vs actual (admin and project managers).
// A project can carry an hours budget, a money budget, or both. They are compared with what has been logged
// (approved + waiting for approval, valued at the bill rates) and what has been billed.
import { useEffect, useMemo, useState } from "react";
import { FilterTabs, Panel } from "../lib/ui";
import {
  ApiError, TASK_STATUS_LABEL, budgetApi,
  type BudgetHealth, type BudgetOut, type BudgetSummaryRow, type BudgetWeek, type TaskStatus,
} from "../lib/api";
import { formatCurrency, formatHours } from "../lib/format";

const btnPrimary = "h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover disabled:opacity-50";
const btnGhost = "h-9 px-4 rounded-md border border-line text-sm font-semibold text-ink hover:bg-paper disabled:opacity-50";
const input = "w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";
const label = "text-[11px] font-medium text-ink-soft";
const errMsg = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

// Health is never colour alone: each state has its own word and mark.
const HEALTH: Record<BudgetHealth, { text: string; mark: string; pill: string; bar: string }> = {
  over: { text: "Over budget", mark: "▲", pill: "bg-danger-bg text-danger", bar: "bg-danger" },
  warning: { text: "Near limit", mark: "!", pill: "bg-warning-bg text-warning", bar: "bg-warning" },
  on_track: { text: "On track", mark: "✓", pill: "bg-success-bg text-success", bar: "bg-success" },
  none: { text: "No budget", mark: "–", pill: "bg-paper text-ink-faint border border-line", bar: "bg-line-strong" },
};

function HealthPill({ health }: { health: BudgetHealth }) {
  const h = HEALTH[health];
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium whitespace-nowrap ${h.pill}`}>
      <span aria-hidden>{h.mark}</span>{h.text}
    </span>
  );
}

function Bar({ pct, health }: { pct: number | null; health: BudgetHealth }) {
  if (pct === null) return <span className="text-ink-faint text-xs">—</span>;
  return (
    <div className="min-w-[120px]">
      <p className="text-xs font-mono tabular-nums text-ink">{pct.toFixed(pct >= 100 ? 0 : 1)}%</p>
      <div className="mt-1 h-1.5 rounded-full bg-line overflow-hidden" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-full rounded-full ${HEALTH[pct > 100 ? "over" : health === "none" ? "on_track" : health].bar}`} style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
    </div>
  );
}

export default function BudgetPage() {
  const [projectId, setProjectId] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  if (projectId) return <BudgetDetail projectId={projectId} onBack={() => { setProjectId(null); setVersion((v) => v + 1); }} />;
  return <BudgetSummary key={version} onOpen={setProjectId} />;
}

// ----------------------------------------------------------------- summary ---

function BudgetSummary({ onOpen }: { onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<BudgetSummaryRow[] | null>(null);
  const [archived, setArchived] = useState(false);
  const [filter, setFilter] = useState("All");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRows(null);
    budgetApi.summary(archived).then(setRows).catch((e) => setError(errMsg(e, "Couldn't load the budgets.")));
  }, [archived]);

  const counts = useMemo(() => {
    const c = { All: 0, "Over budget": 0, "Near limit": 0, "On track": 0, "No budget": 0 };
    (rows ?? []).forEach((r) => { c.All++; c[HEALTH[r.health].text as keyof typeof c]++; });
    return c;
  }, [rows]);
  const shown = (rows ?? []).filter((r) => filter === "All" || HEALTH[r.health].text === filter);

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink-soft max-w-2xl">
          Compare each project's budget with the time logged and billed so far. Open a project to set its budget and see where the hours went.
        </p>
        <label className="flex items-center gap-2 text-xs text-ink-soft">
          <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Include archived projects
        </label>
      </div>
      {error && <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}

      <Panel
        title="Projects"
        right={<FilterTabs options={["All", "Over budget", "Near limit", "On track", "No budget"]} value={filter} onChange={setFilter} counts={{ "Over budget": counts["Over budget"] }} />}
      >
        {!rows ? (
          <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
        ) : shown.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-ink-soft">{rows.length === 0 ? "No projects yet." : "No projects in this group."}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {["Project", "Status", "Hours used", "Logged / budget", "Amount used", "Billed"].map((h) => (
                    <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.project_id} className="border-b border-line last:border-0 text-sm align-top hover:bg-paper/60 transition-colors">
                    <td className="px-5 py-3">
                      <button onClick={() => onOpen(r.project_id)} className="text-left font-medium text-primary hover:underline">{r.project_name}</button>
                      <p className="text-[11px] text-ink-faint">{[r.client_name, r.manager_name].filter(Boolean).join(" · ") || "—"}</p>
                    </td>
                    <td className="px-5 py-3"><HealthPill health={r.health} /></td>
                    <td className="px-5 py-3"><Bar pct={r.hours_used_pct} health={r.health} /></td>
                    <td className="px-5 py-3 text-xs font-mono tabular-nums text-ink">
                      {formatHours(r.logged_hours)}h{r.budget_hours ? ` / ${formatHours(r.budget_hours)}h` : ""}
                    </td>
                    <td className="px-5 py-3"><Bar pct={r.amount_used_pct} health={r.health} /></td>
                    <td className="px-5 py-3 text-xs font-mono tabular-nums text-ink">
                      {formatCurrency(r.billed_amount, r.currency)}{r.budget_amount ? ` / ${formatCurrency(r.budget_amount, r.currency)}` : ""}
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

// ------------------------------------------------------------------ detail ---

function Tile({ title, value, sub, children }: { title: string; value: string; sub?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="bg-surface border border-line rounded-lg p-4">
      <p className="text-[11px] font-semibold text-ink-soft uppercase tracking-wide">{title}</p>
      <p className="mt-1 text-xl font-bold text-ink font-mono tabular-nums">{value}</p>
      {children}
      {sub && <p className="mt-1.5 text-[11px] text-ink-soft leading-relaxed">{sub}</p>}
    </div>
  );
}

function BudgetDetail({ projectId, onBack }: { projectId: string; onBack: () => void }) {
  const [data, setData] = useState<BudgetOut | null>(null);
  const [hours, setHours] = useState("");
  const [amount, setAmount] = useState("");
  const [alert, setAlert] = useState("80");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  function apply(b: BudgetOut) {
    setData(b);
    setHours(b.budget_hours ? String(b.budget_hours) : "");
    setAmount(b.budget_amount ? String(b.budget_amount) : "");
    setAlert(String(b.alert_pct));
  }
  useEffect(() => {
    budgetApi.get(projectId).then(apply).catch((e) => setError(errMsg(e, "Couldn't load this project's budget.")));
  }, [projectId]);

  async function save() {
    setError(null);
    setSaved(false);
    const h = hours.trim() === "" ? null : Number(hours);
    const a = amount.trim() === "" ? null : Number(amount);
    const pct = Number(alert);
    if ((h !== null && (isNaN(h) || h < 0)) || (a !== null && (isNaN(a) || a < 0))) return setError("Budgets must be numbers, zero or more.");
    if (isNaN(pct) || pct <= 0 || pct > 100) return setError("The alert level must be between 1 and 100.");
    setBusy(true);
    try {
      apply(await budgetApi.save(projectId, { budget_hours: h, budget_amount: a, alert_pct: pct }));
      setSaved(true);
    } catch (e) {
      setError(errMsg(e, "Couldn't save the budget."));
    } finally {
      setBusy(false);
    }
  }

  if (!data) {
    return (
      <div className="max-w-6xl mx-auto space-y-3">
        <button onClick={onBack} className="text-sm font-medium text-primary hover:underline">← Budget vs Actual</button>
        <p className="text-sm text-ink-soft">{error ?? "Loading…"}</p>
      </div>
    );
  }

  const cur = data.currency;
  const money = (n: number) => formatCurrency(n, cur);
  const overHours = data.remaining_hours !== null && data.remaining_hours < 0;
  const overAmount = data.remaining_amount !== null && data.remaining_amount < 0;

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <button onClick={onBack} className="text-sm font-medium text-primary hover:underline">← Budget vs Actual</button>
          <h2 className="mt-1 text-lg font-semibold text-ink">{data.project_name}</h2>
          <p className="text-xs text-ink-soft">
            {[data.client_name, data.manager_name && `Manager: ${data.manager_name}`, data.billing_model === "fixed_price" ? "Fixed price" : "Time and material"].filter(Boolean).join(" · ")}
          </p>
        </div>
        <HealthPill health={data.health} />
      </div>
      {error && <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}

      <div className="grid sm:grid-cols-3 gap-4">
        <Tile
          title="Hours logged"
          value={`${formatHours(data.logged_hours)}h${data.budget_hours ? ` / ${formatHours(data.budget_hours)}h` : ""}`}
          sub={
            <>
              {data.remaining_hours !== null && (
                <span className={overHours ? "text-danger font-semibold" : ""}>
                  {overHours ? `${formatHours(Math.abs(data.remaining_hours))}h over budget` : `${formatHours(data.remaining_hours)}h remaining`}
                  {" · "}
                </span>
              )}
              {formatHours(data.approved_hours)}h approved, {formatHours(data.pending_hours)}h awaiting approval
              {data.draft_hours > 0 && `, ${formatHours(data.draft_hours)}h in drafts (not counted)`}
            </>
          }
        >
          <div className="mt-2"><Bar pct={data.hours_used_pct} health={data.health} /></div>
        </Tile>
        <Tile
          title="Value of logged hours"
          value={`${money(data.logged_amount)}${data.budget_amount ? ` / ${money(data.budget_amount)}` : ""}`}
          sub={
            <>
              {data.remaining_amount !== null && (
                <span className={overAmount ? "text-danger font-semibold" : ""}>
                  {overAmount ? `${money(Math.abs(data.remaining_amount))} over budget` : `${money(data.remaining_amount)} remaining`}
                  {" · "}
                </span>
              )}
              Billable hours at their bill rates
            </>
          }
        >
          <div className="mt-2"><Bar pct={data.amount_used_pct} health={data.health} /></div>
        </Tile>
        <Tile
          title="Billed"
          value={`${money(data.billed_amount)}${data.budget_amount ? ` / ${money(data.budget_amount)}` : ""}`}
          sub={
            <>
              {formatHours(data.billed_hours)}h on billing runs that are ready or invoiced
              {data.contract_value !== null && ` · Contract value ${money(data.contract_value)}`}
            </>
          }
        >
          <div className="mt-2"><Bar pct={data.billed_pct} health={data.health} /></div>
        </Tile>
      </div>

      {(data.unrated_hours > 0 || data.non_billable_hours > 0) && (
        <div className="px-4 py-2.5 rounded-md bg-warning-bg text-warning text-xs leading-relaxed">
          {data.non_billable_hours > 0 && <p>{formatHours(data.non_billable_hours)}h are on non-billable bill codes: they count toward the hours budget but have no value.</p>}
          {data.unrated_hours > 0 && <p>{formatHours(data.unrated_hours)}h were logged on days no assignment covers, so they have no rate.</p>}
        </div>
      )}

      <Panel title="Budget" subtitle="Set an hours budget, a money budget, or both. Leave both empty to remove the budget.">
        <div className="p-5 grid sm:grid-cols-[1fr_1fr_1fr_auto] gap-3 items-end">
          <div>
            <label className={label} htmlFor="b-hours">Budget in hours</label>
            <input id="b-hours" value={hours} onChange={(e) => { setHours(e.target.value); setSaved(false); }} inputMode="decimal" className={`${input} mt-1`} placeholder="e.g. 800" />
          </div>
          <div>
            <label className={label} htmlFor="b-amount">Budget in money ({cur})</label>
            <input id="b-amount" value={amount} onChange={(e) => { setAmount(e.target.value); setSaved(false); }} inputMode="decimal" className={`${input} mt-1`} placeholder="e.g. 1000000" />
          </div>
          <div>
            <label className={label} htmlFor="b-alert">Warn me at (% used)</label>
            <input id="b-alert" value={alert} onChange={(e) => { setAlert(e.target.value); setSaved(false); }} inputMode="decimal" className={`${input} mt-1`} />
          </div>
          <div className="flex items-center gap-3">
            <button onClick={save} disabled={busy} className={btnPrimary}>{busy ? "Saving…" : "Save budget"}</button>
            {saved && <span className="text-xs text-success" role="status">Saved</span>}
          </div>
        </div>
      </Panel>

      <Panel title="Burn" subtitle="Cumulative hours logged each week, against the hours budget.">
        <div className="p-5">
          <BurnChart weeks={data.weeks} budget={data.budget_hours} />
        </div>
      </Panel>

      <Panel title="By task" subtitle="Hours logged on each task against its estimate.">
        {data.tasks.length === 0 ? (
          <p className="px-5 py-8 text-center text-sm text-ink-soft">No tasks on this project yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {["Task", "Owner", "Status", "Estimate", "Logged", "Used"].map((h) => (
                    <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.tasks.map((t, i) => (
                  <tr key={t.task_id ?? `none-${i}`} className="border-b border-line last:border-0 text-sm align-top">
                    <td className="px-5 py-3 text-ink">
                      {t.is_milestone && <span className="text-brass mr-1.5" aria-label="Milestone">◆</span>}
                      {t.name}
                    </td>
                    <td className="px-5 py-3 text-ink-soft">{t.owner_name ?? "—"}</td>
                    <td className="px-5 py-3 text-xs text-ink-soft">{t.status ? TASK_STATUS_LABEL[t.status as TaskStatus] ?? t.status : "—"}</td>
                    <td className="px-5 py-3 text-xs font-mono tabular-nums text-ink-soft">{t.estimated_hours ? `${formatHours(t.estimated_hours)}h` : "—"}</td>
                    <td className={`px-5 py-3 text-xs font-mono tabular-nums ${t.over_estimate ? "text-danger font-semibold" : "text-ink"}`}>
                      {t.is_milestone ? "—" : `${formatHours(t.logged_hours)}h`}
                    </td>
                    <td className="px-5 py-3">
                      {t.used_pct === null ? <span className="text-ink-faint text-xs">—</span> : <Bar pct={t.used_pct} health={t.over_estimate ? "over" : "on_track"} />}
                      {t.over_estimate && <p className="text-[10px] text-danger mt-0.5">Over estimate</p>}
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

// ------------------------------------------------------------------- chart ---

function BurnChart({ weeks, budget }: { weeks: BudgetWeek[]; budget: number | null }) {
  const [hover, setHover] = useState<number | null>(null);
  if (weeks.length === 0) {
    return <p className="text-sm text-ink-soft">No hours logged yet. The chart appears once time is logged on this project.</p>;
  }
  const W = 720, H = 220, L = 44, R = 70, T = 14, B = 30;
  const maxY = Math.max(budget ?? 0, ...weeks.map((w) => w.cumulative_hours)) * 1.1 || 1;
  const x = (i: number) => (weeks.length === 1 ? (L + (W - R)) / 2 : L + (i * (W - R - L)) / (weeks.length - 1));
  const y = (v: number) => T + (1 - v / maxY) * (H - T - B);
  const path = weeks.map((w, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(w.cumulative_hours).toFixed(1)}`).join(" ");
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * maxY);
  const labelEvery = Math.max(1, Math.ceil(weeks.length / 8));
  const short = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const last = weeks[weeks.length - 1];
  const over = budget !== null && last.cumulative_hours > budget;
  const hw = hover !== null ? weeks[hover] : null;

  return (
    <div>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
          aria-label={`Cumulative hours by week: ${formatHours(last.cumulative_hours)} logged${budget ? ` of ${formatHours(budget)} budgeted` : ""}.`}
          onMouseLeave={() => setHover(null)}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="stroke-line" strokeWidth={1} />
              <text x={L - 6} y={y(t) + 3} textAnchor="end" className="fill-ink-faint" fontSize={10}>{Math.round(t)}</text>
            </g>
          ))}
          {budget !== null && (
            <g>
              <line x1={L} x2={W - R} y1={y(budget)} y2={y(budget)} className="stroke-ink-soft" strokeWidth={1.5} strokeDasharray="5 4" />
              <text x={W - R + 6} y={y(budget) + 3} className="fill-ink-soft" fontSize={10}>Budget {formatHours(budget)}h</text>
            </g>
          )}
          <path d={path} fill="none" className={over ? "stroke-danger" : "stroke-primary"} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {weeks.map((w, i) => (
            <g key={w.week_start}>
              {i % labelEvery === 0 && <text x={x(i)} y={H - 10} textAnchor="middle" className="fill-ink-faint" fontSize={10}>{short(w.week_start)}</text>}
              <circle cx={x(i)} cy={y(w.cumulative_hours)} r={hover === i ? 4.5 : 3} className={`${over ? "fill-danger" : "fill-primary"} stroke-surface`} strokeWidth={2} />
              <rect x={x(i) - 14} y={T} width={28} height={H - T - B} fill="transparent" onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={0} aria-label={`Week of ${short(w.week_start)}: ${formatHours(w.cumulative_hours)} hours so far`} />
            </g>
          ))}
          <text x={x(weeks.length - 1) + 8} y={y(last.cumulative_hours) - 6} className={over ? "fill-danger" : "fill-ink"} fontSize={11} fontWeight={600}>
            {formatHours(last.cumulative_hours)}h
          </text>
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} className="stroke-line-strong" strokeWidth={1} />}
        </svg>
        {hw && (
          <div className="absolute top-1 left-1/2 -translate-x-1/2 pointer-events-none bg-sidebar text-sidebar-fg text-xs rounded-md px-3 py-2 shadow-lg">
            <p className="font-semibold">Week of {short(hw.week_start)}</p>
            <p>{formatHours(hw.hours)}h this week · {formatHours(hw.cumulative_hours)}h in total</p>
          </div>
        )}
      </div>
      <details className="mt-3">
        <summary className="text-xs font-medium text-primary cursor-pointer">Show as a table</summary>
        <table className="mt-2 w-full text-xs">
          <thead className="bg-paper text-ink-faint text-left">
            <tr><th className="px-3 py-2 font-medium">Week of</th><th className="px-3 py-2 font-medium">Hours</th><th className="px-3 py-2 font-medium">Cumulative</th></tr>
          </thead>
          <tbody className="divide-y divide-line">
            {weeks.map((w) => (
              <tr key={w.week_start}><td className="px-3 py-1.5 text-ink">{short(w.week_start)}</td><td className="px-3 py-1.5 font-mono tabular-nums">{formatHours(w.hours)}</td><td className="px-3 py-1.5 font-mono tabular-nums">{formatHours(w.cumulative_hours)}</td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
