// Bill codes for a project, each with this project's own bill rate. Used on
// the New Project form and in the project's Edit dialog (superuser), and as a
// read-only list for a regular manager. A bill code can belong to only one
// project, so the picker offers only active codes not yet on any project
// (plus the ones already on this project when editing) — the server enforces
// the same rule.
import { useEffect, useState } from "react";
import { XIcon } from "../lib/ui";
import { billCodesApi, rolesApi, type BillCodeOut, type RoleOut } from "../lib/api";
import { formatCurrency } from "../lib/format";
import { useOrgCurrency } from "../lib/useOrgCurrency";

export interface BillCodeRow {
  bill_code_id: string;
  code: string;
  description: string | null;
  bill_type?: "billable" | "non_billable";
  /** Project position (role) this code is mapped to ("" = none). Assignments in that role pick up this code + rate. */
  role_id: string;
  /** Kept as text while typing; validated by billRowsValid / converted on save. */
  rate: string;
  /** Overtime on/off for this line. When on, overtime hours bill at `overtime_percent` % of the rate. */
  overtime_enabled: boolean;
  /** Kept as text while typing (e.g. "150" = 1.5x the base rate). */
  overtime_percent: string;
}

export const DEFAULT_OVERTIME_PERCENT = "150";

function pctOk(enabled: boolean, pct: string) {
  return !enabled || (pct.trim() !== "" && Number.isFinite(Number(pct)) && Number(pct) >= 0 && Number(pct) <= 1000);
}

function otRate(rate: string, pct: string, currency: string): string | null {
  const r = Number(rate), p = Number(pct);
  return rate.trim() !== "" && pct.trim() !== "" && Number.isFinite(r) && Number.isFinite(p) ? formatCurrency(Math.round(r * p) / 100, currency) : null;
}

export function billRowsValid(rows: BillCodeRow[]): boolean {
  return rows.every((r) => r.rate.trim() !== "" && Number.isFinite(Number(r.rate)) && Number(r.rate) >= 0 && pctOk(r.overtime_enabled, r.overtime_percent));
}

export function billRowsPayload(rows: BillCodeRow[]) {
  return rows.map((r) => ({ bill_code_id: r.bill_code_id, bill_rate: Number(r.rate), role_id: r.role_id || null, overtime_enabled: r.overtime_enabled, overtime_percent: r.overtime_enabled ? Number(r.overtime_percent) : null }));
}

export default function ProjectBillCodesEditor({
  rows,
  onChange,
  projectId,
  organizationId,
}: {
  rows: BillCodeRow[];
  onChange: (rows: BillCodeRow[]) => void;
  /** Set when editing an existing project so its own codes stay selectable. */
  projectId?: string;
  /** The project's organization - its Org Settings currency is used for the overtime amount. */
  organizationId?: string | null;
}) {
  const currency = useOrgCurrency(organizationId);
  const [available, setAvailable] = useState<BillCodeOut[] | null>(null);
  const [pick, setPick] = useState("");
  const [loadError, setLoadError] = useState(false);
  const [roles, setRoles] = useState<RoleOut[]>([]);

  useEffect(() => {
    rolesApi.list().then(setRoles).catch(() => {});
  }, []);

  useEffect(() => {
    billCodesApi
      .available(projectId)
      .then(setAvailable)
      .catch(() => setLoadError(true));
  }, [projectId]);

  const chosen = new Set(rows.map((r) => r.bill_code_id));
  const options = (available ?? []).filter((b) => !chosen.has(b.id));

  // The "add" line: bill code + position + rate are filled in together, then Add appends the row.
  const [pickRole, setPickRole] = useState("");
  const [pickRate, setPickRate] = useState("");
  const [pickOtOn, setPickOtOn] = useState(false);
  const [pickOtPct, setPickOtPct] = useState(DEFAULT_OVERTIME_PERCENT);
  const rateOk = pickRate.trim() !== "" && Number.isFinite(Number(pickRate)) && Number(pickRate) >= 0;
  const canAdd = !!pick && rateOk && pctOk(pickOtOn, pickOtPct);

  function add() {
    const bc = options.find((b) => b.id === pick);
    if (!bc || !rateOk) return;
    onChange([...rows, { bill_code_id: bc.id, code: bc.code, description: bc.description, bill_type: bc.bill_type, role_id: pickRole, rate: pickRate.trim(), overtime_enabled: pickOtOn, overtime_percent: pickOtPct.trim() }]);
    setPick("");
    setPickRole("");
    setPickRate("");
    setPickOtOn(false);
    setPickOtPct(DEFAULT_OVERTIME_PERCENT);
  }

  // One shared column layout so every line (and its Add / remove button) lines up; the button is always last.
  const LINE = "grid grid-cols-[minmax(0,1fr)_9.5rem_6.5rem_12rem_3.5rem] items-center gap-2";
  const selectCls = "w-full h-9 px-2 rounded-md border border-line text-sm text-ink bg-surface";
  const positionOptions = (taken: (id: string) => boolean) => (
    <>
      <option value="">No position</option>
      {roles.map((ro) => (
        <option key={ro.id} value={ro.id} disabled={taken(ro.id)}>
          {ro.name}
        </option>
      ))}
    </>
  );

  return (
    <div className="space-y-2 overflow-x-auto">
      <div className="min-w-[47rem] space-y-2">
        <div className={`${LINE} text-[11px] font-medium text-ink-faint`}>
          <span>Bill code</span>
          <span>Position</span>
          <span className="text-right pr-2">Rate</span>
          <span title="Turn overtime on for this bill code and set the overtime rate as a percentage of its base rate.">Overtime (% of rate)</span>
          <span />
        </div>

        {rows.length === 0 && <p className="text-xs text-ink-faint">No bill codes added yet — pick one below, set its position and rate, then press Add. Repeat for more.</p>}
        {rows.map((r) => (
          <div key={r.bill_code_id} className={LINE}>
            <div className="min-w-0">
              <p className="text-sm font-mono font-semibold text-ink truncate">
                {r.code}
                {r.bill_type === "non_billable" && (
                  <span className="ml-2 align-middle text-[10px] font-sans font-medium text-ink-soft border border-line rounded-sm px-1">Non-billable</span>
                )}
              </p>
              {r.description && <p className="text-[11px] text-ink-soft truncate">{r.description}</p>}
            </div>
            <select
              value={r.role_id}
              aria-label={`Position for ${r.code}`}
              onChange={(e) => onChange(rows.map((x) => (x.bill_code_id === r.bill_code_id ? { ...x, role_id: e.target.value } : x)))}
              className={selectCls}
            >
              {positionOptions((id) => rows.some((x) => x.role_id === id && x.bill_code_id !== r.bill_code_id))}
            </select>
            <input
              type="number"
              min="0"
              step="0.01"
              value={r.rate}
              aria-label={`Rate for ${r.code}`}
              onChange={(e) => onChange(rows.map((x) => (x.bill_code_id === r.bill_code_id ? { ...x, rate: e.target.value } : x)))}
              placeholder="0.00"
              className="w-full h-9 px-2 rounded-md border border-line text-sm text-ink bg-surface text-right"
            />
            <OvertimeCell
              label={r.code}
              enabled={r.overtime_enabled}
              pct={r.overtime_percent}
              rate={r.rate}
              currency={currency}
              onEnabled={(v) => onChange(rows.map((x) => (x.bill_code_id === r.bill_code_id ? { ...x, overtime_enabled: v, overtime_percent: v && !x.overtime_percent ? DEFAULT_OVERTIME_PERCENT : x.overtime_percent } : x)))}
              onPct={(v) => onChange(rows.map((x) => (x.bill_code_id === r.bill_code_id ? { ...x, overtime_percent: v } : x)))}
            />
            <button
              onClick={() => onChange(rows.filter((x) => x.bill_code_id !== r.bill_code_id))}
              className="justify-self-end h-9 w-9 inline-flex items-center justify-center rounded-md text-ink-faint hover:text-danger hover:bg-paper"
              aria-label={`Remove ${r.code}`}
            >
              <XIcon size={12} />
            </button>
          </div>
        ))}

        <div className={`${LINE} pt-1 border-t border-line`}>
          <select value={pick} onChange={(e) => setPick(e.target.value)} disabled={!available} aria-label="Bill code to add" className={`${selectCls} disabled:opacity-50`}>
            <option value="">
              {loadError
                ? "Couldn't load bill codes"
                : !available
                ? "Loading…"
                : options.length === 0
                ? "No unassigned active bill codes available"
                : "Select a bill code…"}
            </option>
            {options.map((b) => (
              <option key={b.id} value={b.id}>
                {b.code}
                {b.description ? ` — ${b.description}` : ""}
              </option>
            ))}
          </select>
          <select value={pickRole} onChange={(e) => setPickRole(e.target.value)} aria-label="Position for the new bill code" className={selectCls}>
            {positionOptions((id) => rows.some((x) => x.role_id === id))}
          </select>
          <input
            type="number"
            min="0"
            step="0.01"
            value={pickRate}
            onChange={(e) => setPickRate(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && add()}
            placeholder="Rate"
            aria-label="Rate for the new bill code"
            className="w-full h-9 px-2 rounded-md border border-line text-sm text-ink bg-surface text-right"
          />
          <OvertimeCell
            label="the new bill code"
            enabled={pickOtOn}
            pct={pickOtPct}
            rate={pickRate}
            currency={currency}
            onEnabled={setPickOtOn}
            onPct={setPickOtPct}
          />
          <button
            onClick={add}
            disabled={!canAdd}
            title={canAdd ? undefined : "Choose a bill code and enter its rate"}
            className="justify-self-end h-9 px-3 rounded-md border border-line text-xs font-medium text-ink hover:bg-paper disabled:opacity-40"
          >
            Add
          </button>
        </div>
        {!billRowsValid(rows) && <p className="text-[11px] text-danger">Enter a bill rate (0 or more) for each bill code.</p>}
      </div>
    </div>
  );
}

/** Overtime on/off switch + percentage box (+ the resulting overtime rate) for one bill code line. */
function OvertimeCell({ label, enabled, pct, rate, currency, onEnabled, onPct }: {
  label: string; currency: string; enabled: boolean; pct: string; rate: string; onEnabled: (v: boolean) => void; onPct: (v: string) => void;
}) {
  const computed = enabled ? otRate(rate, pct, currency) : null;
  return (
    <div className="flex items-center gap-2 h-9">
      <button
        type="button"
        role="switch"
        aria-checked={enabled}
        aria-label={`Overtime for ${label}`}
        onClick={() => onEnabled(!enabled)}
        className={`relative shrink-0 h-5 w-9 rounded-full transition-colors ${enabled ? "bg-primary" : "bg-line"}`}
      >
        <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${enabled ? "left-[1.1rem]" : "left-0.5"}`} />
      </button>
      <div className="relative w-16 shrink-0">
        <input
          type="number"
          min="0"
          max="1000"
          step="1"
          value={enabled ? pct : ""}
          disabled={!enabled}
          onChange={(e) => onPct(e.target.value)}
          aria-label={`Overtime percentage for ${label}`}
          placeholder="—"
          className="w-full h-9 pl-2 pr-5 rounded-md border border-line text-sm text-ink bg-surface text-right disabled:opacity-40"
        />
        <span className="absolute right-1.5 top-1/2 -translate-y-1/2 text-xs text-ink-faint pointer-events-none">%</span>
      </div>
      {computed && <span className="text-[11px] text-ink-soft font-mono tabular-nums truncate" title="Overtime rate">= {computed}</span>}
    </div>
  );
}

/** Read-only version, for a manager viewing a project's bill codes. */
export function ProjectBillCodesReadOnly({ items, organizationId }: { organizationId?: string | null; items: { code: string; description: string | null; bill_rate: number; is_active: boolean; bill_type?: "billable" | "non_billable"; role_name?: string | null }[] }) {
  const currency = useOrgCurrency(organizationId);
  if (items.length === 0) return <p className="text-sm text-ink-soft py-1">No bill codes on this project.</p>;
  return (
    <div className="space-y-1">
      {items.map((b) => (
        <div key={b.code} className="flex items-center gap-2 py-1">
          <span className="text-sm font-mono font-semibold text-ink">{b.code}</span>
          {b.description && <span className="text-xs text-ink-soft flex-1 min-w-0 truncate">{b.description}</span>}
          {b.role_name && <span className="text-[10px] text-primary border border-primary/30 rounded-sm px-1">{b.role_name}</span>}
          {b.bill_type === "non_billable" && <span className="text-[10px] text-ink-soft border border-line rounded-sm px-1">Non-billable</span>}
          {!b.is_active && <span className="text-[10px] text-ink-faint border border-line rounded-sm px-1">inactive</span>}
          <span className="ml-auto text-sm text-ink font-mono tabular-nums">{formatCurrency(b.bill_rate, currency)}</span>
        </div>
      ))}
    </div>
  );
}
