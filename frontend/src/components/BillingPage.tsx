// Billing (manager / admin). Per project: choose Time & Material or Fixed Price,
// then create a billing run for a period. A run prices the approved timesheet
// effort at the project's rates, lets you add extra cost items (expenses with
// markup, discounts / adjustments), and is then marked Ready and exported
// (CSV / Excel) for invoicing.
import { useEffect, useRef, useState } from "react";
import { Panel } from "../lib/ui";
import {
  ApiError, billingApi, invoicesApi,
  type BillingLine, type BillingLineIn, type FixedFinancials, type BillingModel, type BillingProject, type BillingRunDetail, type BillingRunSummary,
} from "../lib/api";
import { formatCurrency } from "../lib/format";
import { formatShortDate, toISODate } from "../lib/dates";
import { saveBlob } from "../lib/exportReports";

const inputCls = "h-9 w-full rounded-md border border-line bg-surface px-2.5 text-sm text-ink disabled:opacity-50";
const btnPrimary = "h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover disabled:opacity-50";
const btnGhost = "h-9 px-4 rounded-md border border-line text-sm font-semibold text-ink hover:bg-paper disabled:opacity-50";
const MODEL_LABEL: Record<BillingModel, string> = { time_material: "Time & Material", fixed_price: "Fixed Price" };
const STATUS_STYLE: Record<string, string> = {
  draft: "bg-warning-bg text-warning",
  ready: "bg-primary-soft text-primary",
  invoiced: "bg-success-bg text-success",
};
const CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "AUD"];

function prevMonth() {
  const now = new Date();
  return {
    start: toISODate(new Date(now.getFullYear(), now.getMonth() - 1, 1)),
    end: toISODate(new Date(now.getFullYear(), now.getMonth(), 0)),
  };
}
const period = (a: string, b: string) => `${formatShortDate(a)} – ${formatShortDate(b)}, ${b.slice(0, 4)}`;
const errMsg = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

export default function BillingPage({ onOpenInvoice }: { onOpenInvoice: (invoiceId: string) => void }) {
  const [openRun, setOpenRun] = useState<string | null>(null);
  if (openRun) return <RunView runId={openRun} onBack={() => setOpenRun(null)} onOpenInvoice={onOpenInvoice} />;
  return <Overview onOpen={setOpenRun} />;
}

// ---------------------------------------------------------------- overview ---

function Overview({ onOpen }: { onOpen: (id: string) => void }) {
  const [projects, setProjects] = useState<BillingProject[] | null>(null);
  const [runs, setRuns] = useState<BillingRunSummary[] | null>(null);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const defaults = prevMonth();
  const [newProject, setNewProject] = useState("");
  const [start, setStart] = useState(defaults.start);
  const [end, setEnd] = useState(defaults.end);
  const [busy, setBusy] = useState(false);

  function reload() {
    billingApi.projects().then(setProjects).catch(() => setError("Couldn't load projects."));
    billingApi.runs().then(setRuns).catch(() => setError("Couldn't load billing runs."));
  }
  useEffect(reload, []);
  // Draft totals follow the timesheets, so refresh the list too.
  useEffect(() => {
    const refresh = () => { if (!document.hidden) billingApi.runs().then(setRuns).catch(() => {}); };
    const timer = window.setInterval(refresh, 20000);
    window.addEventListener("focus", refresh);
    return () => { window.clearInterval(timer); window.removeEventListener("focus", refresh); };
  }, []);

  async function createRun(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const run = await billingApi.createRun({ project_id: newProject, period_start: start, period_end: end });
      onOpen(run.id);
    } catch (err) {
      setError(errMsg(err, "Couldn't create the billing run."));
    } finally {
      setBusy(false);
    }
  }

  const shown = (runs ?? []).filter((r) => !filter || r.project_id === filter);

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <p className="text-sm text-ink-soft">
        Price approved timesheet effort at your project rates, add extra costs, then export the billing for invoicing.
      </p>
      {error && <p className="text-sm text-danger">{error}</p>}

      <Panel title="New billing run">
        <form onSubmit={createRun} className="px-5 py-4 grid grid-cols-1 sm:grid-cols-4 gap-4 items-end">
          <label className="block text-xs font-medium text-ink-soft sm:col-span-2">
            Project
            <select value={newProject} onChange={(e) => setNewProject(e.target.value)} className={inputCls + " mt-1"}>
              <option value="">Select a project…</option>
              {(projects ?? []).map((p) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.project_name}{p.client_name ? ` — ${p.client_name}` : ""} ({MODEL_LABEL[p.billing_model]})
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs font-medium text-ink-soft">
            From
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className={inputCls + " mt-1"} />
          </label>
          <label className="block text-xs font-medium text-ink-soft">
            To
            <input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} className={inputCls + " mt-1"} />
          </label>
          <div className="sm:col-span-4">
            <button type="submit" disabled={!newProject || !start || !end || end < start || busy} className={btnPrimary}>
              {busy ? "Calculating…" : "Calculate billing"}
            </button>
          </div>
        </form>
      </Panel>

      <Panel
        title="Billing runs"
        right={
          <select value={filter} onChange={(e) => setFilter(e.target.value)} className="h-8 rounded-md border border-line bg-surface px-2 text-xs text-ink">
            <option value="">All projects</option>
            {(projects ?? []).map((p) => (
              <option key={p.project_id} value={p.project_id}>{p.project_name}</option>
            ))}
          </select>
        }
      >
        {!runs ? (
          <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {["Project", "Period", "Model", "Status", "Total", ""].map((h, i) => (
                    <th key={i} className={`text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide ${i === 4 ? "text-right" : "text-left"}`}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.id} className="border-b border-line last:border-0">
                    <td className="px-5 py-3.5 text-sm text-ink font-medium">
                      {r.project_name}
                      {r.client_name && <span className="block text-xs font-normal text-ink-soft">{r.client_name}</span>}
                    </td>
                    <td className="px-5 py-3.5 text-sm text-ink-soft">{period(r.period_start, r.period_end)}</td>
                    <td className="px-5 py-3.5 text-sm text-ink-soft">{MODEL_LABEL[r.billing_model]}</td>
                    <td className="px-5 py-3.5">
                      <span className={`inline-block px-2 py-0.5 rounded text-xs font-medium capitalize ${STATUS_STYLE[r.status]}`}>{r.status}</span>
                    </td>
                    <td className="px-5 py-3.5 text-sm text-right font-mono tabular-nums text-ink">{formatCurrency(r.total, r.currency)}</td>
                    <td className="px-5 py-3.5 text-right">
                      <button onClick={() => onOpen(r.id)} className="text-xs font-semibold text-primary hover:underline">Open</button>
                    </td>
                  </tr>
                ))}
                {shown.length === 0 && (
                  <tr><td colSpan={6} className="px-5 py-10 text-center text-sm text-ink-soft">No billing runs yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel title="Project billing setup" subtitle="Choose how each project is billed. Fixed Price projects have a contract value and a budgeted cost. Rates come from the project's bill codes.">
        {!projects ? (
          <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
        ) : (
          <div className="divide-y divide-line">
            {projects.map((p) => (
              <SetupRow key={p.project_id} project={p} onSaved={reload} />
            ))}
            {projects.length === 0 && <p className="px-5 py-8 text-center text-sm text-ink-soft">No projects.</p>}
          </div>
        )}
      </Panel>
    </div>
  );
}

function SetupRow({ project, onSaved }: { project: BillingProject; onSaved: () => void }) {
  const [model, setModel] = useState<BillingModel>(project.billing_model);
  const [price, setPrice] = useState(project.fixed_price == null ? "" : String(project.fixed_price));
  const [budget, setBudget] = useState(project.budgeted_cost == null ? "" : String(project.budgeted_cost));
  const [currency, setCurrency] = useState(project.currency);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const dirty = model !== project.billing_model || currency !== project.currency || (model === "fixed_price" && (Number(price) !== (project.fixed_price ?? 0) || (budget === "" ? null : Number(budget)) !== project.budgeted_cost));

  async function save() {
    setBusy(true);
    setMsg(null);
    try {
      await billingApi.saveProject(project.project_id, { billing_model: model, fixed_price: model === "fixed_price" ? Number(price) : null, budgeted_cost: model === "fixed_price" && budget !== "" ? Number(budget) : null, currency });
      setMsg({ ok: true, text: "Saved." });
      onSaved();
    } catch (err) {
      setMsg({ ok: false, text: errMsg(err, "Couldn't save.") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="px-5 py-3.5 grid grid-cols-1 lg:grid-cols-[minmax(0,1.3fr)_160px_140px_140px_90px_auto] gap-3 items-center">
      <div>
        <p className="text-sm font-medium text-ink">{project.project_name}</p>
        <p className="text-xs text-ink-soft">
          {project.client_name ?? "No client"} · billed so far {formatCurrency(project.billed_to_date, project.currency)}
        </p>
      </div>
      <select value={model} onChange={(e) => setModel(e.target.value as BillingModel)} className={inputCls} aria-label="Billing model">
        <option value="time_material">Time & Material</option>
        <option value="fixed_price">Fixed Price</option>
      </select>
      <input
        type="number" min={0} step="any" value={price} onChange={(e) => setPrice(e.target.value)}
        disabled={model !== "fixed_price"} placeholder={model === "fixed_price" ? "Contract value" : "—"} className={inputCls} aria-label="Contract value (fixed price)"
      />
      <input
        type="number" min={0} step="any" value={budget} onChange={(e) => setBudget(e.target.value)}
        disabled={model !== "fixed_price"} placeholder={model === "fixed_price" ? "Budgeted cost" : "—"} className={inputCls} aria-label="Budgeted cost"
      />
      <select value={currency} onChange={(e) => setCurrency(e.target.value)} className={inputCls} aria-label="Currency">
        {[...new Set([currency, ...CURRENCIES])].map((c) => <option key={c}>{c}</option>)}
      </select>
      <div className="flex items-center gap-3">
        <button onClick={save} disabled={!dirty || busy || (model === "fixed_price" && !(Number(price) > 0))} className={btnGhost}>
          {busy ? "Saving…" : "Save"}
        </button>
        {msg && <span className={`text-xs ${msg.ok ? "text-success" : "text-danger"}`}>{msg.text}</span>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- run view ---

function RunView({ runId, onBack, onOpenInvoice }: { runId: string; onBack: () => void; onOpenInvoice: (invoiceId: string) => void }) {
  const [run, setRun] = useState<BillingRunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showInvoiceForm, setShowInvoiceForm] = useState(false);
  const busyRef = useRef(false);

  useEffect(() => {
    billingApi.run(runId).then((r) => { setRun(r); }).catch((e) => setError(errMsg(e, "Couldn't load this billing run.")));
  }, [runId]);

  // A draft follows the timesheets: re-read it every 15 seconds and when the tab regains focus, so
  // effort and the project financials update by themselves after approvals or changed hours.
  const draftNow = run?.status === "draft";
  useEffect(() => {
    if (!draftNow) return;
    const refresh = () => {
      if (document.hidden || busyRef.current) return;
      billingApi.run(runId).then((r) => { if (!busyRef.current) setRun(r); }).catch(() => {});
    };
    const timer = window.setInterval(refresh, 15000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [draftNow, runId]);

  async function act(fn: () => Promise<BillingRunDetail | void>) {
    busyRef.current = true;
    setBusy(true);
    setError(null);
    try {
      const r = await fn();
      if (r) setRun(r);
    } catch (e) {
      setError(errMsg(e, "That didn't work."));
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  async function download(format: "csv" | "xlsx") {
    if (!run) return;
    try {
      saveBlob(`billing-${run.project_name.replace(/\s+/g, "_")}-${run.period_start}-${run.period_end}.${format}`, await billingApi.exportFile(run.id, format));
    } catch (e) {
      setError(errMsg(e, "Couldn't export."));
    }
  }

  if (!run) {
    return (
      <div className="max-w-5xl mx-auto space-y-3">
        <button onClick={onBack} className="text-sm font-medium text-primary hover:underline">← Billing</button>
        {error ? <p className="text-sm text-danger">{error}</p> : <p className="text-sm text-ink-soft">Loading…</p>}
      </div>
    );
  }

  const cur = run.currency;
  const money = (n: number) => formatCurrency(n, cur);
  const draft = run.status === "draft";
  const fixedModel = run.billing_model === "fixed_price";
  const effort = run.lines.filter((l) => l.kind === "effort");
  const fixedLines = run.lines.filter((l) => l.kind === "fixed");
  const extraLines = run.lines.filter((l) => l.kind === "expense" || l.kind === "adjustment");
  const extraSubtotal = run.totals.expenses + run.totals.adjustments;
  const totalCost = run.totals.effort_value + extraSubtotal;
  const w = run.warnings;

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <button onClick={onBack} className="text-sm font-medium text-primary hover:underline">← Billing</button>
          <h2 className="text-lg font-semibold text-ink mt-1">
            {run.project_name}
            <span className={`ml-3 align-middle inline-block px-2 py-0.5 rounded text-xs font-medium capitalize ${STATUS_STYLE[run.status]}`}>{run.status}</span>
          </h2>
          <p className="text-sm text-ink-soft">
            {run.client_name ? `${run.client_name} · ` : ""}{period(run.period_start, run.period_end)} · {MODEL_LABEL[run.billing_model]}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => download("csv")} className={btnGhost}>Export CSV</button>
          <button onClick={() => download("xlsx")} className={btnGhost}>Export Excel</button>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      {draft && (w.pending_hours > 0 || w.unrated_hours > 0 || w.non_billable_hours > 0) && (
        <div className="text-sm text-ink bg-paper border border-line rounded-md px-4 py-3 space-y-1">
          {w.pending_hours > 0 && <p><b>{w.pending_hours}h</b> in this period are submitted but not approved yet, so they are not included. Approve them, then Recalculate.</p>}
          {w.unrated_hours > 0 && <p><b>{w.unrated_hours}h</b> have no project assignment covering them, so there is no rate and they are not billed.</p>}
          {w.non_billable_hours > 0 && <p><b>{w.non_billable_hours}h</b> are on non-billable bill codes and are excluded.</p>}
        </div>
      )}

      <Panel
        title={fixedModel ? "Effort (for reference — this project is Fixed Price)" : "Timesheet effort"}
        subtitle="Approved hours x each person's project rate"
        right={draft ? <button onClick={() => act(() => billingApi.recalculate(run.id))} disabled={busy} className="text-xs font-semibold text-primary hover:underline">Recalculate</button> : undefined}
      >
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-line bg-paper">
                {["Employee", "Bill code", "Hours", "Rate", "Amount"].map((h, i) => (
                  <th key={h} className={`text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide ${i >= 2 ? "text-right" : "text-left"}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {effort.map((l) => (
                <tr key={l.id} className="border-b border-line last:border-0 text-sm">
                  <td className="px-5 py-3 text-ink font-medium">{l.user_name}</td>
                  <td className="px-5 py-3 text-ink-soft">
                    {l.is_overtime ? (
                      <>
                        {(l.bill_code ?? "").replace(/ \(OT\)$/, "")}
                        <span className="ml-2 align-middle text-[10px] font-semibold text-brass border border-brass/40 rounded-sm px-1">Overtime</span>
                      </>
                    ) : l.bill_code}
                  </td>
                  <td className="px-5 py-3 text-right font-mono tabular-nums">{l.hours}</td>
                  <td className="px-5 py-3 text-right font-mono tabular-nums">{money(l.rate ?? 0)}</td>
                  <td className={`px-5 py-3 text-right font-mono tabular-nums ${fixedModel ? "text-ink-soft" : "text-ink"}`}>{money(l.amount)}</td>
                </tr>
              ))}
              {effort.length === 0 && (
                <tr><td colSpan={5} className="px-5 py-8 text-center text-sm text-ink-soft">No approved billable hours in this period.</td></tr>
              )}
            </tbody>
            {effort.length > 0 && (
              <tfoot>
                <tr className="border-t border-line bg-paper text-sm font-semibold">
                  <td className="px-5 py-3 text-ink" colSpan={2}>Subtotal</td>
                  <td className="px-5 py-3 text-right font-mono tabular-nums">{Math.round(effort.reduce((s, l) => s + (l.hours ?? 0), 0) * 100) / 100}</td>
                  <td />
                  <td className={`px-5 py-3 text-right font-mono tabular-nums ${fixedModel ? "text-ink-soft" : "text-ink"}`}>{money(run.totals.effort_value)}</td>
                </tr>
                {(run.totals.overtime_hours ?? 0) > 0 && (
                  <tr className="bg-paper text-sm text-ink-soft">
                    <td className="px-5 pb-3" colSpan={2}>of which overtime</td>
                    <td className="px-5 pb-3 text-right font-mono tabular-nums">{run.totals.overtime_hours}</td>
                    <td />
                    <td className="px-5 pb-3 text-right font-mono tabular-nums">{money(run.totals.overtime_amount ?? 0)}</td>
                  </tr>
                )}
              </tfoot>
            )}
          </table>
        </div>
      </Panel>

      <LinesPanel
        title="Extra costs" subtitle={fixedModel ? "Costs covered by the fixed price (expenses, adjustments)" : "Expenses (with optional markup), discounts and adjustments"}
        lines={extraLines} subtotal={extraSubtotal} kinds={["expense", "adjustment"]} empty="No extra cost items."
        draft={draft} busy={busy} money={money}
        onSave={(id, payload) => act(() => billingApi.updateLine(run.id, id, payload))}
        onDelete={(id) => act(() => billingApi.deleteLine(run.id, id))}
        onAdd={(payload) => act(() => billingApi.addLine(run.id, payload))}
      />

      {fixedModel && (
        <LinesPanel
          title="Fixed price" subtitle="The agreed price billed on this run (e.g. instalments or milestones)"
          lines={fixedLines} subtotal={run.totals.fixed} kinds={["fixed"]} empty="No fixed price line."
          draft={draft} busy={busy} money={money}
          onSave={(id, payload) => act(() => billingApi.updateLine(run.id, id, payload))}
          onDelete={(id) => act(() => billingApi.deleteLine(run.id, id))}
          onAdd={(payload) => act(() => billingApi.addLine(run.id, payload))}
          footnote={run.fixed_price != null
            ? `Project fixed price ${money(run.fixed_price)} · billed on other runs ${money(run.fixed_billed_elsewhere)} · this run ${money(run.totals.fixed)} · remaining after this run ${money(run.fixed_price - run.fixed_billed_elsewhere - run.totals.fixed)}`
            : undefined}
        />
      )}

      {fixedModel && run.financials && <FinancialsPanel f={run.financials} money={money} />}

      <div className="bg-surface border border-line rounded-lg px-5 py-4 space-y-2">
        <p className="text-xs font-semibold text-ink-soft uppercase tracking-wide pb-1">{fixedModel ? "This run" : "Summary"}</p>
        {fixedModel ? (
          <>
            <TotalRow label="Subtotal — Effort cost (approved hours x rates)" value={money(run.totals.effort_value)} />
            <TotalRow label="Subtotal — Extra costs (expenses + adjustments)" value={money(extraSubtotal)} />
            <div className="flex justify-between text-sm font-semibold border-t border-line pt-2">
              <span className="text-ink">Actual cost of this run</span>
              <span className="font-mono tabular-nums text-ink">{money(totalCost)}</span>
            </div>
            <TotalRow label="Fixed price billed on this run" value={money(run.totals.fixed)} />
          </>
        ) : (
          <>
            <TotalRow label="Timesheet effort" value={money(run.totals.effort_billed)} />
            <TotalRow label="Expenses" value={money(run.totals.expenses)} />
            <TotalRow label="Adjustments" value={money(run.totals.adjustments)} />
          </>
        )}
        <div className="flex justify-between items-baseline border-t border-line pt-3 mt-1">
          <span className="text-sm font-semibold text-ink">Total to invoice</span>
          <span className="text-xl font-bold text-brass font-mono tabular-nums">{money(fixedModel ? run.totals.fixed : run.totals.total)}</span>
        </div>
        {fixedModel && <p className="text-xs text-ink-soft">Total to invoice = the fixed price billed on this run. Costs never add to it; they are tracked in the project financials above.</p>}
      </div>

      {draft && <NotesBox run={run} busy={busy} onSave={(notes) => act(() => billingApi.updateRun(run.id, { notes }))} />}
      {!draft && run.notes && <p className="text-sm text-ink-soft"><b className="text-ink">Notes:</b> {run.notes}</p>}

      <div className="flex flex-wrap items-center gap-3">
        {draft && (
          <>
            <button onClick={() => act(() => billingApi.setStatus(run.id, "ready"))} disabled={busy} className={btnPrimary}>Mark ready for invoicing</button>
            <button
              onClick={() => { if (confirm("Delete this draft billing run?")) act(async () => { await billingApi.deleteRun(run.id); onBack(); }); }}
              disabled={busy} className="h-9 px-4 rounded-md text-sm font-semibold text-danger hover:underline"
            >
              Delete draft
            </button>
          </>
        )}
        {run.status === "ready" && (
          <>
            <button onClick={() => setShowInvoiceForm(true)} disabled={busy || showInvoiceForm} className={btnPrimary}>Create invoice</button>
            <button onClick={() => act(() => billingApi.setStatus(run.id, "draft"))} disabled={busy} className={btnGhost}>Reopen for changes</button>
          </>
        )}
        {run.status === "invoiced" && (
          <>
            <p className="text-sm text-ink-soft">Invoiced{run.invoice_ref ? ` · ${run.invoice_ref}` : ""}. This run is locked.</p>
            {run.invoice_id && <button onClick={() => onOpenInvoice(run.invoice_id!)} className={btnGhost}>View invoice</button>}
          </>
        )}
      </div>
      {showInvoiceForm && run.status === "ready" && (
        <InvoiceForm run={run} onCancel={() => setShowInvoiceForm(false)} onCreated={onOpenInvoice} />
      )}
    </div>
  );
}

function FinancialsPanel({ f, money }: { f: FixedFinancials; money: (n: number) => string }) {
  const tone = (n: number | null) => (n == null ? "text-ink-soft" : n < 0 ? "text-danger" : "text-success");
  const rows: { metric: string; meaning: string; value: string; cls?: string }[] = [
    { metric: "Contract value", meaning: "Agreed revenue from the client", value: money(f.contract_value) },
    { metric: "Budgeted cost", meaning: "Planned expenditure for delivering the project", value: f.budgeted_cost == null ? "Not set" : money(f.budgeted_cost), cls: f.budgeted_cost == null ? "text-ink-soft" : "" },
    { metric: "Actual cost", meaning: `Total expenses incurred to date (effort ${money(f.actual_effort_cost)} + extra costs ${money(f.actual_extra_cost)})`, value: money(f.actual_cost) },
    { metric: "Cost variance", meaning: "Budgeted cost − Actual cost (negative = over budget)", value: f.cost_variance == null ? "—" : money(f.cost_variance), cls: tone(f.cost_variance) },
    { metric: "Project profit / loss", meaning: "Contract value − Actual cost", value: money(f.profit_loss), cls: tone(f.profit_loss) },
    { metric: "Profit margin %", meaning: "(Contract value − Actual cost) ÷ Contract value × 100", value: f.margin_pct == null ? "—" : `${f.margin_pct.toFixed(1)}%`, cls: tone(f.margin_pct) },
  ];
  return (
    <Panel title="Project financials" subtitle={`To date, through this run · billed so far ${money(f.billed_to_date)} of ${money(f.contract_value)}`}>
      <div className="overflow-x-auto">
        <table className="w-full">
          <tbody>
            {rows.map((r) => (
              <tr key={r.metric} className="border-b border-line last:border-0 text-sm">
                <td className="px-5 py-3 font-medium text-ink whitespace-nowrap">{r.metric}</td>
                <td className="px-5 py-3 text-ink-soft">{r.meaning}</td>
                <td className={`px-5 py-3 text-right font-mono tabular-nums font-semibold whitespace-nowrap ${r.cls ?? "text-ink"}`}>{r.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {f.budgeted_cost == null && <p className="px-5 py-3 text-xs text-ink-soft border-t border-line">Set a budgeted cost in Project billing setup to see the cost variance.</p>}
    </Panel>
  );
}

function InvoiceForm({ run, onCancel, onCreated }: { run: BillingRunDetail; onCancel: () => void; onCreated: (invoiceId: string) => void }) {
  const today = toISODate(new Date());
  const [billTo, setBillTo] = useState(run.client_name ?? run.project_name);
  const [address, setAddress] = useState("");
  const [issue, setIssue] = useState(today);
  const [due, setDue] = useState(toISODate(new Date(Date.now() + 30 * 86400000)));
  const [tax, setTax] = useState("0");
  const [notes, setNotes] = useState(run.notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const money = (n: number) => formatCurrency(n, run.currency);
  const subtotal = run.billing_model === "fixed_price" ? run.totals.fixed : run.totals.total;
  const taxAmount = Math.round(subtotal * (Number(tax) || 0)) / 100;
  const valid = billTo.trim() && issue && due && due >= issue && Number(tax) >= 0 && Number(tax) <= 100;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const inv = await invoicesApi.create({
        run_id: run.id, bill_to_name: billTo.trim(), bill_to_address: address.trim() || null,
        issue_date: issue, due_date: due, tax_pct: Number(tax) || 0, notes: notes.trim() || null,
      });
      onCreated(inv.id);
    } catch (err) {
      setError(errMsg(err, "Couldn't create the invoice."));
      setBusy(false);
    }
  }

  return (
    <Panel title="Create invoice" subtitle="The invoice items are a snapshot of this billing run.">
      <form onSubmit={submit} className="px-5 py-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
        <label className="block text-xs font-medium text-ink-soft">Bill to (customer name)
          <input value={billTo} onChange={(e) => setBillTo(e.target.value)} className={inputCls + " mt-1"} maxLength={200} />
        </label>
        <label className="block text-xs font-medium text-ink-soft">Tax % (e.g. GST)
          <input type="number" min={0} max={100} step="any" value={tax} onChange={(e) => setTax(e.target.value)} className={inputCls + " mt-1"} />
        </label>
        <label className="block text-xs font-medium text-ink-soft sm:col-span-2">Billing address (optional)
          <textarea value={address} onChange={(e) => setAddress(e.target.value)} rows={2} maxLength={1000} className="mt-1 w-full rounded-md border border-line bg-surface px-2.5 py-2 text-sm text-ink" />
        </label>
        <label className="block text-xs font-medium text-ink-soft">Issue date
          <input type="date" value={issue} onChange={(e) => setIssue(e.target.value)} className={inputCls + " mt-1"} />
        </label>
        <label className="block text-xs font-medium text-ink-soft">Due date
          <input type="date" value={due} min={issue} onChange={(e) => setDue(e.target.value)} className={inputCls + " mt-1"} />
        </label>
        <label className="block text-xs font-medium text-ink-soft sm:col-span-2">Notes / payment terms (optional)
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} maxLength={2000} className="mt-1 w-full rounded-md border border-line bg-surface px-2.5 py-2 text-sm text-ink" />
        </label>
        <div className="sm:col-span-2 text-sm text-ink-soft">
          Subtotal {money(subtotal)} + tax {money(taxAmount)} = <b className="text-ink">{money(subtotal + taxAmount)}</b>
        </div>
        {error && <p className="sm:col-span-2 text-sm text-danger">{error}</p>}
        <div className="sm:col-span-2 flex gap-2">
          <button type="submit" disabled={!valid || busy} className={btnPrimary}>{busy ? "Creating…" : "Create invoice"}</button>
          <button type="button" onClick={onCancel} className={btnGhost}>Cancel</button>
        </div>
      </form>
    </Panel>
  );
}

function TotalRow({ label, value, muted }: { label: string; value: string; muted?: boolean }) {
  return (
    <div className="flex justify-between text-sm">
      <span className="text-ink-soft">{label}</span>
      <span className={`font-mono tabular-nums ${muted ? "text-ink-soft" : "text-ink"}`}>{value}</span>
    </div>
  );
}

function NotesBox({ run, busy, onSave }: { run: BillingRunDetail; busy: boolean; onSave: (notes: string) => void }) {
  const [notes, setNotes] = useState(run.notes ?? "");
  return (
    <div>
      <label className="block text-xs font-semibold text-ink-soft uppercase tracking-wide mb-1" htmlFor="billing-notes">Notes for invoicing</label>
      <textarea
        id="billing-notes" value={notes} onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== (run.notes ?? "") && onSave(notes)}
        rows={2} disabled={busy} className="w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink" placeholder="Anything finance should know (PO number, payment terms…)"
      />
    </div>
  );
}

const KIND_LABEL: Record<string, string> = { fixed: "Fixed price", expense: "Expense", adjustment: "Adjustment" };

function ExtraRow({ line, editable, money, busy, onSave, onDelete }: {
  line: BillingLine; editable: boolean; money: (n: number) => string; busy: boolean;
  onSave: (p: BillingLineIn) => void; onDelete: () => void;
}) {
  const [editing, setEditing] = useState(false);
  if (editing) {
    return (
      <tr className="border-b border-line"><td className="px-5 py-3">
        <ExtraForm
          initial={line} kind={line.kind as "fixed" | "expense" | "adjustment"} busy={busy} submitLabel="Save"
          onSubmit={(p) => { onSave(p); setEditing(false); }} onCancel={() => setEditing(false)}
        />
      </td></tr>
    );
  }
  return (
    <tr className="border-b border-line last:border-0 text-sm">
      <td className="px-5 py-3">
        <span className="inline-block w-24 text-xs font-medium text-ink-soft">{KIND_LABEL[line.kind]}</span>
        <span className="text-ink">{line.description}</span>
        {line.kind === "expense" && (
          <span className="block ml-24 text-xs text-ink-soft">
            Cost {money(line.cost ?? 0)}{line.markup_pct ? ` + ${line.markup_pct}% markup` : ""}{line.line_date ? ` · ${formatShortDate(line.line_date)}` : ""}
          </span>
        )}
      </td>
      <td className="px-5 py-3 text-right font-mono tabular-nums text-ink whitespace-nowrap">{money(line.amount)}</td>
      <td className="px-5 py-3 text-right whitespace-nowrap">
        {editable && (
          <>
            <button onClick={() => setEditing(true)} className="text-xs font-semibold text-primary hover:underline mr-3">Edit</button>
            <button onClick={onDelete} disabled={busy} className="text-xs font-semibold text-danger hover:underline">Remove</button>
          </>
        )}
      </td>
    </tr>
  );
}

type ExtraKind = "expense" | "adjustment" | "fixed";
const ADD_LABEL: Record<ExtraKind, string> = { expense: "+ Expense", adjustment: "+ Discount / adjustment", fixed: "+ Fixed price line" };

function LinesPanel({ title, subtitle, lines, subtotal, kinds, empty, draft, busy, money, footnote, onSave, onDelete, onAdd }: {
  title: string; subtitle: string; lines: BillingLine[]; subtotal: number; kinds: ExtraKind[]; empty: string;
  draft: boolean; busy: boolean; money: (n: number) => string; footnote?: string;
  onSave: (id: string, p: BillingLineIn) => void; onDelete: (id: string) => void; onAdd: (p: BillingLineIn) => void;
}) {
  return (
    <Panel title={title} subtitle={subtitle}>
      <div className="overflow-x-auto">
        <table className="w-full">
          <tbody>
            {lines.map((l) => (
              <ExtraRow key={l.id} line={l} editable={draft} money={money} busy={busy}
                onSave={(payload) => onSave(l.id, payload)} onDelete={() => onDelete(l.id)} />
            ))}
            {lines.length === 0 && (
              <tr><td className="px-5 py-6 text-center text-sm text-ink-soft">{empty}</td></tr>
            )}
          </tbody>
          {lines.length > 0 && (
            <tfoot>
              <tr className="border-t border-line bg-paper text-sm font-semibold">
                <td className="px-5 py-3 text-ink">Subtotal</td>
                <td className="px-5 py-3 text-right font-mono tabular-nums text-ink whitespace-nowrap">{money(subtotal)}</td>
                <td />
              </tr>
            </tfoot>
          )}
        </table>
      </div>
      {draft && <AddExtra kinds={kinds} busy={busy} onAdd={onAdd} />}
      {footnote && <p className="px-5 py-3 text-xs text-ink-soft border-t border-line">{footnote}</p>}
    </Panel>
  );
}

function AddExtra({ kinds, busy, onAdd }: { kinds: ExtraKind[]; busy: boolean; onAdd: (p: BillingLineIn) => void }) {
  const [kind, setKind] = useState<ExtraKind | null>(null);
  if (!kind) {
    return (
      <div className="px-5 py-3 flex flex-wrap gap-2 border-t border-line">
        {kinds.map((k) => <button key={k} onClick={() => setKind(k)} className={btnGhost}>{ADD_LABEL[k]}</button>)}
      </div>
    );
  }
  return (
    <div className="px-5 py-3 border-t border-line">
      <ExtraForm kind={kind} busy={busy} submitLabel="Add" onSubmit={(p) => { onAdd(p); setKind(null); }} onCancel={() => setKind(null)} />
    </div>
  );
}

function ExtraForm({ kind, initial, busy, submitLabel, onSubmit, onCancel }: {
  kind: "fixed" | "expense" | "adjustment"; initial?: BillingLine; busy: boolean; submitLabel: string;
  onSubmit: (p: BillingLineIn) => void; onCancel: () => void;
}) {
  const [description, setDescription] = useState(initial?.description ?? "");
  const [date, setDate] = useState(initial?.line_date ?? "");
  const [cost, setCost] = useState(initial?.cost == null ? "" : String(initial.cost));
  const [markup, setMarkup] = useState(initial?.markup_pct ? String(initial.markup_pct) : "");
  const [amount, setAmount] = useState(initial && kind !== "expense" ? String(initial.amount) : "");
  const isExpense = kind === "expense";
  const preview = isExpense ? Number(cost || 0) * (1 + Number(markup || 0) / 100) : null;
  const valid = description.trim() && (isExpense ? cost !== "" && Number(cost) >= 0 : amount !== "" && !Number.isNaN(Number(amount)));

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(isExpense
          ? { kind, description: description.trim(), line_date: date || null, cost: Number(cost), markup_pct: Number(markup || 0) }
          : { kind, description: description.trim(), amount: Number(amount) });
      }}
      className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end"
    >
      <label className={`block text-xs font-medium text-ink-soft ${isExpense ? "sm:col-span-4" : "sm:col-span-8"}`}>
        {kind === "adjustment" ? "Description (e.g. Early-payment discount)" : kind === "fixed" ? "Description (e.g. Milestone 2)" : "Description (e.g. Travel, Licences)"}
        <input value={description} onChange={(e) => setDescription(e.target.value)} className={inputCls + " mt-1"} maxLength={500} />
      </label>
      {isExpense ? (
        <>
          <label className="block text-xs font-medium text-ink-soft sm:col-span-2">Date
            <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className={inputCls + " mt-1"} />
          </label>
          <label className="block text-xs font-medium text-ink-soft sm:col-span-2">Cost
            <input type="number" min={0} step="any" value={cost} onChange={(e) => setCost(e.target.value)} className={inputCls + " mt-1"} />
          </label>
          <label className="block text-xs font-medium text-ink-soft sm:col-span-2">Markup %
            <input type="number" min={0} step="any" value={markup} onChange={(e) => setMarkup(e.target.value)} className={inputCls + " mt-1"} placeholder="0" />
          </label>
        </>
      ) : (
        <label className="block text-xs font-medium text-ink-soft sm:col-span-2">
          {kind === "adjustment" ? "Amount (negative = discount)" : "Amount"}
          <input type="number" step="any" value={amount} onChange={(e) => setAmount(e.target.value)} className={inputCls + " mt-1"} />
        </label>
      )}
      <div className="sm:col-span-2 flex gap-2">
        <button type="submit" disabled={!valid || busy} className={btnPrimary}>{submitLabel}</button>
        <button type="button" onClick={onCancel} className={btnGhost}>Cancel</button>
      </div>
      {preview !== null && <p className="sm:col-span-12 text-xs text-ink-soft">Billed amount: {preview.toFixed(2)}</p>}
    </form>
  );
}
