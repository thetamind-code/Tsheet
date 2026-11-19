// Invoices (manager / admin). Invoices are created from a Ready billing run (Billing -> Create invoice).
// This screen lists them and shows each one with all its invoice items, ready to print or export.
import { Fragment, useEffect, useState } from "react";
import { Panel } from "../lib/ui";
import { ApiError, invoicesApi, type InvoiceDetail, type InvoiceStatus, type InvoiceSummary } from "../lib/api";
import { formatCurrency } from "../lib/format";
import { formatShortDate, toISODate } from "../lib/dates";
import { saveBlob } from "../lib/exportReports";
import { useOrgCurrency } from "../lib/useOrgCurrency";

const btnPrimary = "h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover disabled:opacity-50";
const btnGhost = "h-9 px-4 rounded-md border border-line text-sm font-semibold text-ink hover:bg-paper disabled:opacity-50";
const STATUS_STYLE: Record<string, string> = {
  issued: "bg-primary-soft text-primary",
  paid: "bg-success-bg text-success",
  void: "bg-paper text-ink-soft",
  overdue: "bg-danger-bg text-danger",
};
const BURNT = "#7F5923"; // the app brass accent, matches the Excel export
const fullDate = (iso: string) => `${formatShortDate(iso)}, ${iso.slice(0, 4)}`;
const errMsg = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

export default function InvoicesPage({ initialInvoiceId }: { initialInvoiceId?: string | null }) {
  const [openId, setOpenId] = useState<string | null>(initialInvoiceId ?? null);
  if (openId) return <InvoiceView invoiceId={openId} onBack={() => setOpenId(null)} />;
  return <InvoiceList onOpen={setOpenId} />;
}

// -------------------------------------------------------------------- list ---

function InvoiceList({ onOpen }: { onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<InvoiceSummary[] | null>(null);
  const [filter, setFilter] = useState<InvoiceStatus | "">("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    invoicesApi.list().then(setRows).catch(() => setError("Couldn't load invoices."));
  }, []);

  const currency = useOrgCurrency();
  const allLive = (rows ?? []).filter((r) => r.status !== "void");
  const live = allLive.filter((r) => r.currency === currency);
  const outstanding = live.filter((r) => r.status === "issued");
  // The cards are in the currency set in Org Settings. Each invoice keeps the currency it was issued in, so only
  // invoices in that currency are added up (never mix currencies in one total); others are mentioned underneath.
  const sum = (list: InvoiceSummary[]) => list.reduce((s, r) => s + r.total, 0);
  const otherCurrency = allLive.length - live.length;
  const shown = (rows ?? []).filter((r) => !filter || r.status === filter);

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <p className="text-sm text-ink-soft">Invoices created from your billing runs. To create one, open a run in Billing, mark it ready and choose Create invoice.</p>
      {error && <p className="text-sm text-danger">{error}</p>}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Stat label="Outstanding" value={formatCurrency(sum(outstanding), currency)} note={`${outstanding.length} invoice${outstanding.length === 1 ? "" : "s"}`} />
        <Stat label="Overdue" value={formatCurrency(sum(outstanding.filter((r) => r.overdue)), currency)} note={`${outstanding.filter((r) => r.overdue).length} invoice${outstanding.filter((r) => r.overdue).length === 1 ? "" : "s"}`} tone="danger" />
        <Stat label="Paid" value={formatCurrency(sum(live.filter((r) => r.status === "paid")), currency)} note={`${live.filter((r) => r.status === "paid").length} invoice${live.filter((r) => r.status === "paid").length === 1 ? "" : "s"}`} tone="success" />
      </div>
      {otherCurrency > 0 && (
        <p className="-mt-3 text-xs text-ink-faint">
          {otherCurrency} invoice{otherCurrency === 1 ? " is" : "s are"} in another currency and not included in these totals.
        </p>
      )}

      <Panel
        title="Invoices"
        right={
          <div className="flex gap-1">
            {([["", "All"], ["issued", "Issued"], ["paid", "Paid"], ["void", "Void"]] as const).map(([v, label]) => (
              <button
                key={v} onClick={() => setFilter(v)}
                className={`h-7 px-2.5 rounded text-xs font-medium ${filter === v ? "bg-primary text-primary-foreground" : "text-ink-soft hover:bg-paper"}`}
              >
                {label}
              </button>
            ))}
          </div>
        }
      >
        {!rows ? (
          <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {["Invoice", "Customer", "Project", "Issued", "Due", "Status", "Total", ""].map((h, i) => (
                    <th key={i} className={`text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide ${i === 6 ? "text-right" : "text-left"}`}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => {
                  const state = r.overdue ? "overdue" : r.status;
                  return (
                    <tr key={r.id} className="border-b border-line last:border-0 text-sm">
                      <td className="px-5 py-3.5 font-medium text-ink font-mono">{r.invoice_number}</td>
                      <td className="px-5 py-3.5 text-ink">{r.bill_to_name}</td>
                      <td className="px-5 py-3.5 text-ink-soft">{r.project_code && <span className="block font-mono text-[11px] text-ink-faint">{r.project_code}</span>}{r.project_name}</td>
                      <td className="px-5 py-3.5 text-ink-soft whitespace-nowrap">{fullDate(r.issue_date)}</td>
                      <td className="px-5 py-3.5 text-ink-soft whitespace-nowrap">{fullDate(r.due_date)}</td>
                      <td className="px-5 py-3.5">
                        <span className={`inline-block px-2 py-0.5 rounded text-xs font-medium capitalize ${STATUS_STYLE[state]}`}>{state}</span>
                      </td>
                      <td className={`px-5 py-3.5 text-right font-mono tabular-nums ${r.status === "void" ? "text-ink-faint line-through" : "text-ink"}`}>{formatCurrency(r.total, r.currency)}</td>
                      <td className="px-5 py-3.5 text-right">
                        <button onClick={() => onOpen(r.id)} className="text-xs font-semibold text-primary hover:underline">Open</button>
                      </td>
                    </tr>
                  );
                })}
                {shown.length === 0 && (
                  <tr><td colSpan={8} className="px-5 py-10 text-center text-sm text-ink-soft">No invoices yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

function Stat({ label, value, note, tone }: { label: string; value: string; note: string; tone?: "danger" | "success" }) {
  return (
    <div className="bg-surface border border-line rounded-lg px-5 py-4">
      <p className="text-xs font-semibold text-ink-soft uppercase tracking-wide">{label}</p>
      <p className={`text-xl font-bold font-mono tabular-nums mt-1 ${tone === "danger" ? "text-danger" : tone === "success" ? "text-success" : "text-ink"}`}>{value}</p>
      <p className="text-xs text-ink-soft mt-0.5">{note}</p>
    </div>
  );
}

// ------------------------------------------------------------------ detail ---

function InvoiceView({ invoiceId, onBack }: { invoiceId: string; onBack: () => void }) {
  const [inv, setInv] = useState<InvoiceDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [paidDate, setPaidDate] = useState(toISODate(new Date()));
  const [showPay, setShowPay] = useState(false);

  useEffect(() => {
    invoicesApi.get(invoiceId).then(setInv).catch((e) => setError(errMsg(e, "Couldn't load this invoice.")));
  }, [invoiceId]);

  async function act(fn: () => Promise<InvoiceDetail>) {
    setBusy(true);
    setError(null);
    try {
      setInv(await fn());
      setShowPay(false);
    } catch (e) {
      setError(errMsg(e, "That didn't work."));
    } finally {
      setBusy(false);
    }
  }

  async function download(format: "csv" | "xlsx") {
    if (!inv) return;
    try {
      saveBlob(`${inv.invoice_number}.${format}`, await invoicesApi.exportFile(inv.id, format));
    } catch (e) {
      setError(errMsg(e, "Couldn't export."));
    }
  }

  if (!inv) {
    return (
      <div className="max-w-4xl mx-auto space-y-3">
        <button onClick={onBack} className="text-sm font-medium text-primary hover:underline">← Invoices</button>
        {error ? <p className="text-sm text-danger">{error}</p> : <p className="text-sm text-ink-soft">Loading…</p>}
      </div>
    );
  }

  const money = (n: number) => formatCurrency(n, inv.currency);
  const state = inv.overdue ? "overdue" : inv.status;
  const billedItems = inv.items.filter((i) => !i.kind.startsWith("inc_"));
  // Time & Material invoices are grouped: effort, expenses, adjustments (each with a subtotal).
  const sections = (inv.billing_model === "time_material"
    ? ([["effort", "Effort"], ["expense", "Expenses"], ["adjustment", "Discounts & adjustments"]] as const)
        .map(([k, title]) => ({ key: k, title, items: billedItems.filter((i) => i.kind === k) }))
        .filter((x) => x.items.length)
    : [{ key: "all", title: "", items: billedItems }]);
  let rowNo = 0;
  const includedItems = inv.items.filter((i) => i.kind.startsWith("inc_"));
  const includedTotal = includedItems.reduce((t, i) => t + i.amount, 0);
  const unitLabel = (u: string | null) => (u === "hrs" ? " h" : "");

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      {/* Only the invoice paper is printed. */}
      <style>{`@page { size: A4; margin: 0; } @media print { body * { visibility: hidden !important; } #invoice-print, #invoice-print * { visibility: visible !important; } #invoice-print { position: absolute; left: 0; top: 0; width: 100%; border: 0 !important; border-radius: 0 !important; padding: 12mm; box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; } }`}</style>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <button onClick={onBack} className="text-sm font-medium text-primary hover:underline">← Invoices</button>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => window.print()} className={btnGhost}>Print / Save as PDF</button>
          <button onClick={() => download("xlsx")} className={btnGhost}>Export Excel</button>
          <button onClick={() => download("csv")} className={btnGhost}>Export CSV</button>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      <div id="invoice-print" className="bg-surface border border-line rounded-lg overflow-hidden">
        <div className="px-8 py-7 flex flex-wrap items-start justify-between gap-4 border-b border-line">
          <div>
            <p className="text-lg font-bold text-ink">{inv.issuer_name ?? "Invoice"}</p>
            <p className="text-xs text-ink-soft mt-0.5">Project: {inv.project_code ? <span className="font-mono">{inv.project_code}</span> : null}{inv.project_code ? " · " : ""}{inv.project_name}</p>
            <p className="text-xs text-ink-soft">Billing period: {fullDate(inv.period_start)} – {fullDate(inv.period_end)}</p>
          </div>
          <div className="text-right">
            <p className="text-2xl font-bold tracking-wide" style={{ color: BURNT }}>INVOICE</p>
            <p className="font-mono text-sm text-ink">{inv.invoice_number}</p>
            <span className={`mt-1 inline-block px-2 py-0.5 rounded text-xs font-medium capitalize ${STATUS_STYLE[state]}`}>{state}</span>
          </div>
        </div>

        <div className="px-8 py-5 grid grid-cols-1 sm:grid-cols-2 gap-5 border-b border-line">
          <div>
            <p className="text-[11px] font-semibold text-ink-soft uppercase tracking-wide">Bill to</p>
            <p className="text-sm font-semibold text-ink mt-1">{inv.bill_to_name}</p>
            {inv.bill_to_address && <p className="text-sm text-ink-soft whitespace-pre-line">{inv.bill_to_address}</p>}
          </div>
          <dl className="text-sm grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 sm:justify-self-end">
            <dt className="text-ink-soft">Issue date</dt><dd className="text-right text-ink">{fullDate(inv.issue_date)}</dd>
            <dt className="text-ink-soft">Due date</dt><dd className="text-right text-ink">{fullDate(inv.due_date)}</dd>
            {inv.paid_at && (<><dt className="text-ink-soft">Paid on</dt><dd className="text-right text-success">{fullDate(inv.paid_at)}</dd></>)}
            <dt className="text-ink-soft">Currency</dt><dd className="text-right text-ink">{inv.currency}</dd>
          </dl>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-line" style={{ background: BURNT }}>
                {["#", "Description", "Qty", "Unit price", "Amount"].map((h, i) => (
                  <th key={h} className={`text-[11px] font-semibold text-white px-4 py-3 uppercase tracking-wide ${i >= 2 ? "text-right" : "text-left"} ${i === 0 ? "pl-8 w-10" : ""} ${i === 4 ? "pr-8" : ""}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sections.map((sec) => (
                <Fragment key={sec.key}>
                  {sec.title && (
                    <tr className="bg-paper border-b border-line">
                      <td colSpan={5} className="pl-8 pr-4 py-2 text-[11px] font-semibold text-ink-soft uppercase tracking-wide">{sec.title}</td>
                    </tr>
                  )}
                  {sec.items.map((it) => (
                    <tr key={it.id} className="border-b border-line text-sm">
                      <td className="pl-8 pr-4 py-3 text-ink-soft">{++rowNo}</td>
                      <td className="px-4 py-3 text-ink">{it.description}</td>
                      <td className="px-4 py-3 text-right font-mono tabular-nums text-ink whitespace-nowrap">{it.quantity}{unitLabel(it.unit)}</td>
                      <td className="px-4 py-3 text-right font-mono tabular-nums text-ink whitespace-nowrap">{money(it.unit_price)}</td>
                      <td className="pl-4 pr-8 py-3 text-right font-mono tabular-nums text-ink whitespace-nowrap">{money(it.amount)}</td>
                    </tr>
                  ))}
                  {sec.title && (
                    <tr className="border-b border-line text-sm font-semibold">
                      <td colSpan={4} className="pl-8 pr-4 py-2.5 text-right text-ink-soft">{sec.title} subtotal</td>
                      <td className="pl-4 pr-8 py-2.5 text-right font-mono tabular-nums text-ink whitespace-nowrap">{money(sec.items.reduce((t, i) => t + i.amount, 0))}</td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>

        <div className="px-8 py-5 flex justify-end">
          <div className="w-full sm:w-80 space-y-1.5 text-sm">
            <div className="flex justify-between"><span className="text-ink-soft">Subtotal</span><span className="font-mono tabular-nums text-ink">{money(inv.subtotal)}</span></div>
            <div className="flex justify-between"><span className="text-ink-soft">Tax ({inv.tax_pct}%)</span><span className="font-mono tabular-nums text-ink">{money(inv.tax_amount)}</span></div>
            <div className="flex justify-between items-baseline border-t border-line pt-2 mt-1">
              <span className="font-semibold text-ink">Total due</span>
              <span className="text-xl font-bold font-mono tabular-nums" style={{ color: BURNT }}>{money(inv.total)}</span>
            </div>
          </div>
        </div>

        {includedItems.length > 0 && (
          <div className="border-t border-line">
            <p className="px-8 pt-4 text-[11px] font-semibold text-ink-soft uppercase tracking-wide">Included in the fixed price (not billed separately)</p>
            <table className="w-full mt-2">
              <tbody>
                {includedItems.map((it) => (
                  <tr key={it.id} className="border-t border-line text-sm text-ink-soft">
                    <td className="pl-8 pr-4 py-2">{it.description}</td>
                    <td className="px-4 py-2 text-right font-mono tabular-nums whitespace-nowrap">{it.unit === "hrs" ? `${it.quantity} h × ${money(it.unit_price)}` : ""}</td>
                    <td className="pl-4 pr-8 py-2 text-right font-mono tabular-nums whitespace-nowrap">{money(it.amount)}</td>
                  </tr>
                ))}
                <tr className="border-t border-line text-sm font-semibold text-ink-soft">
                  <td className="pl-8 pr-4 py-2.5" colSpan={2}>Total included</td>
                  <td className="pl-4 pr-8 py-2.5 text-right font-mono tabular-nums whitespace-nowrap">{money(includedTotal)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}

        {inv.notes && (
          <div className="px-8 py-4 border-t border-line bg-paper">
            <p className="text-[11px] font-semibold text-ink-soft uppercase tracking-wide">Notes</p>
            <p className="text-sm text-ink whitespace-pre-line mt-1">{inv.notes}</p>
          </div>
        )}
      </div>

      {inv.status === "issued" && (
        <div className="flex flex-wrap items-center gap-3">
          {showPay ? (
            <>
              <label className="text-xs font-medium text-ink-soft">Paid on
                <input type="date" value={paidDate} onChange={(e) => setPaidDate(e.target.value)} className="ml-2 h-9 rounded-md border border-line bg-surface px-2.5 text-sm text-ink" />
              </label>
              <button onClick={() => act(() => invoicesApi.markPaid(inv.id, paidDate))} disabled={busy || !paidDate} className={btnPrimary}>Confirm payment</button>
              <button onClick={() => setShowPay(false)} className={btnGhost}>Cancel</button>
            </>
          ) : (
            <>
              <button onClick={() => setShowPay(true)} disabled={busy} className={btnPrimary}>Mark as paid</button>
              <button
                onClick={() => { if (confirm("Void this invoice? The billing run goes back to Ready so you can create a corrected invoice.")) act(() => invoicesApi.void(inv.id)); }}
                disabled={busy} className="h-9 px-4 rounded-md text-sm font-semibold text-danger hover:underline"
              >
                Void invoice
              </button>
            </>
          )}
        </div>
      )}
      {inv.status === "void" && <p className="text-sm text-ink-soft">This invoice was voided. Its billing run is back to Ready.</p>}
    </div>
  );
}
