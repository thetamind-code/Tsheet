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

export interface BillCodeRow {
  bill_code_id: string;
  code: string;
  description: string | null;
  bill_type?: "billable" | "non_billable";
  /** Project position (role) this code is mapped to ("" = none). Assignments in that role pick up this code + rate. */
  role_id: string;
  /** Kept as text while typing; validated by billRowsValid / converted on save. */
  rate: string;
}

export function billRowsValid(rows: BillCodeRow[]): boolean {
  return rows.every((r) => r.rate.trim() !== "" && Number.isFinite(Number(r.rate)) && Number(r.rate) >= 0);
}

export function billRowsPayload(rows: BillCodeRow[]) {
  return rows.map((r) => ({ bill_code_id: r.bill_code_id, bill_rate: Number(r.rate), role_id: r.role_id || null }));
}

export default function ProjectBillCodesEditor({
  rows,
  onChange,
  projectId,
}: {
  rows: BillCodeRow[];
  onChange: (rows: BillCodeRow[]) => void;
  /** Set when editing an existing project so its own codes stay selectable. */
  projectId?: string;
}) {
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
  const rateOk = pickRate.trim() !== "" && Number.isFinite(Number(pickRate)) && Number(pickRate) >= 0;
  const canAdd = !!pick && rateOk;

  function add() {
    const bc = options.find((b) => b.id === pick);
    if (!bc || !rateOk) return;
    onChange([...rows, { bill_code_id: bc.id, code: bc.code, description: bc.description, bill_type: bc.bill_type, role_id: pickRole, rate: pickRate.trim() }]);
    setPick("");
    setPickRole("");
    setPickRate("");
  }

  // One shared column layout so every line (and its Add / remove button) lines up; the button is always last.
  const LINE = "grid grid-cols-[minmax(0,1fr)_9.5rem_6.5rem_3.5rem] items-center gap-2";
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
      <div className="min-w-[34rem] space-y-2">
        <div className={`${LINE} text-[11px] font-medium text-ink-faint`}>
          <span>Bill code</span>
          <span>Position</span>
          <span className="text-right pr-2">Rate</span>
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

/** Read-only version, for a manager viewing a project's bill codes. */
export function ProjectBillCodesReadOnly({ items }: { items: { code: string; description: string | null; bill_rate: number; is_active: boolean; bill_type?: "billable" | "non_billable"; role_name?: string | null }[] }) {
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
          <span className="ml-auto text-sm text-ink font-mono tabular-nums">{formatCurrency(b.bill_rate)}</span>
        </div>
      ))}
    </div>
  );
}
