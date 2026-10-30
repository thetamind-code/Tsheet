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
  /** Project role this code is mapped to ("" = none). Assignments in that role pick up this code + rate. */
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

  function add() {
    const bc = options.find((b) => b.id === pick);
    if (!bc) return;
    onChange([...rows, { bill_code_id: bc.id, code: bc.code, description: bc.description, bill_type: bc.bill_type, role_id: "", rate: "" }]);
    setPick("");
  }

  return (
    <div className="space-y-2">
      {rows.length === 0 && <p className="text-xs text-ink-faint">No bill codes added.</p>}
      {rows.map((r) => (
        <div key={r.bill_code_id} className="flex flex-wrap items-center gap-2">
          <div className="flex-1 min-w-0">
            <p className="text-sm font-mono font-semibold text-ink truncate">
              {r.code}
              {r.bill_type === "non_billable" && (
                <span className="ml-2 align-middle text-[10px] font-sans font-medium text-ink-soft border border-line rounded-sm px-1">Non-billable</span>
              )}
            </p>
            {r.description && <p className="text-[11px] text-ink-soft truncate">{r.description}</p>}
          </div>
          <label className="flex items-center gap-1 text-[11px] text-ink-soft">
            Role
            <select
              value={r.role_id}
              onChange={(e) => onChange(rows.map((x) => (x.bill_code_id === r.bill_code_id ? { ...x, role_id: e.target.value } : x)))}
              className="w-36 h-8 px-1.5 rounded-md border border-line text-xs text-ink bg-surface"
            >
              <option value="">No role</option>
              {roles.map((ro) => (
                <option key={ro.id} value={ro.id} disabled={rows.some((x) => x.role_id === ro.id && x.bill_code_id !== r.bill_code_id)}>
                  {ro.name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1 text-[11px] text-ink-soft">
            Rate
            <input
              type="number"
              min="0"
              step="0.01"
              value={r.rate}
              onChange={(e) => onChange(rows.map((x) => (x.bill_code_id === r.bill_code_id ? { ...x, rate: e.target.value } : x)))}
              placeholder="0.00"
              className="w-24 h-8 px-2 rounded-md border border-line text-sm text-ink bg-surface text-right"
            />
          </label>
          <button
            onClick={() => onChange(rows.filter((x) => x.bill_code_id !== r.bill_code_id))}
            className="text-ink-faint hover:text-danger p-0.5"
            aria-label={`Remove ${r.code}`}
          >
            <XIcon size={12} />
          </button>
        </div>
      ))}

      <div className="flex items-center gap-2 pt-1">
        <select
          value={pick}
          onChange={(e) => setPick(e.target.value)}
          disabled={!available}
          className="flex-1 h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface disabled:opacity-50"
        >
          <option value="">
            {loadError
              ? "Couldn't load bill codes"
              : !available
              ? "Loading…"
              : options.length === 0
              ? "No unassigned active bill codes available"
              : "Select a bill code to add…"}
          </option>
          {options.map((b) => (
            <option key={b.id} value={b.id}>
              {b.code}
              {b.description ? ` — ${b.description}` : ""}
            </option>
          ))}
        </select>
        <button
          onClick={add}
          disabled={!pick}
          className="h-9 px-3 rounded-md border border-line text-xs font-medium text-ink hover:bg-paper disabled:opacity-40"
        >
          Add
        </button>
      </div>
      {!billRowsValid(rows) && <p className="text-[11px] text-danger">Enter a bill rate (0 or more) for each bill code.</p>}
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
