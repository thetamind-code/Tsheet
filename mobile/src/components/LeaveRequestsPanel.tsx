import { useEffect, useState } from "react";
import { Avatar, FilterTabs, Panel } from "../lib/ui";
import { ApiError, leavesApi, type LeaveRequestOut } from "../lib/api";
import { LEAVE_TYPES } from "../lib/leaveUtils";

const FILTERS = ["Pending", "Approved", "Rejected", "All"];

function range(l: LeaveRequestOut) {
  const fmt = (d: string) => new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const part = l.day_part === "first" ? " (first half)" : l.day_part === "second" ? " (second half)" : "";
  return l.from_date === l.to_date ? fmt(l.from_date) + part : `${fmt(l.from_date)} – ${fmt(l.to_date)}`;
}

/** Leave requests for managers, org admins and the superuser to approve or reject. */
export default function LeaveRequestsPanel() {
  const [filter, setFilter] = useState("Pending");
  const [rows, setRows] = useState<LeaveRequestOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [note, setNote] = useState("");

  function load() {
    return leavesApi
      .requests()
      .then((r) => { setRows(r); setError(null); })
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load leave requests."));
  }
  useEffect(() => { void load(); }, []);

  async function decide(l: LeaveRequestOut, approve: boolean) {
    setBusy(l.id);
    setError(null);
    try {
      if (approve) await leavesApi.approve(l.id);
      else await leavesApi.reject(l.id, note.trim());
      setRejecting(null);
      setNote("");
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update the request.");
    } finally {
      setBusy(null);
    }
  }

  const all = rows ?? [];
  const shown = all.filter((l) => filter === "All" || l.status === filter.toLowerCase());
  const pending = all.filter((l) => l.status === "pending" && l.can_decide).length;

  return (
    <Panel
      title="Leave Requests"
      subtitle={pending ? `${pending} awaiting your decision` : undefined}
      right={<FilterTabs options={FILTERS} value={filter} onChange={setFilter} />}
    >
      {error && <p className="px-5 py-3 text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>}
      {rows !== null && shown.length === 0 && (
        <p className="px-5 py-6 text-sm text-ink-soft">No {filter === "All" ? "" : filter.toLowerCase() + " "}leave requests.</p>
      )}
      {shown.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="text-left text-xs text-ink-soft border-b border-line">
                <th className="px-5 py-2.5 font-medium">Employee</th>
                <th className="px-3 py-2.5 font-medium">Dates</th>
                <th className="px-3 py-2.5 font-medium">Type</th>
                <th className="px-3 py-2.5 font-medium text-right">Days</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-5 py-2.5 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((l) => (
                <tr key={l.id} className="border-b border-line last:border-0 align-top">
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-2.5">
                      <Avatar name={l.user_name} />
                      <div>
                        <p className="text-sm font-medium text-ink">{l.user_name}</p>
                        {l.organization_name && <p className="text-xs text-ink-soft">{l.organization_name}</p>}
                      </div>
                    </div>
                  </td>
                  <td className="px-3 py-3 text-sm text-ink">
                    {range(l)}
                    {l.reason && <p className="text-xs text-ink-soft mt-0.5">{l.reason}</p>}
                  </td>
                  <td className="px-3 py-3 text-sm text-ink">{LEAVE_TYPES[l.leave_type].label}</td>
                  <td className="px-3 py-3 text-sm font-mono tabular-nums text-right">{l.days}</td>
                  <td className="px-3 py-3 text-sm">
                    <span className={l.status === "approved" ? "text-success" : l.status === "rejected" ? "text-danger" : "text-warning"}>
                      {l.status[0].toUpperCase() + l.status.slice(1)}
                    </span>
                    {l.reviewed_by_name && l.status !== "pending" && (
                      <p className="text-xs text-ink-soft">by {l.reviewed_by_name}</p>
                    )}
                    {l.review_note && <p className="text-xs text-ink-soft">“{l.review_note}”</p>}
                  </td>
                  <td className="px-5 py-3 text-right">
                    {l.can_decide ? (
                      rejecting === l.id ? (
                        <div className="flex flex-col items-end gap-2">
                          <input
                            autoFocus
                            value={note}
                            onChange={(e) => setNote(e.target.value)}
                            maxLength={255}
                            placeholder="Reason (optional)"
                            className="w-48 rounded-md border border-line bg-surface px-2 py-1 text-sm"
                          />
                          <div className="flex gap-2">
                            <button className="text-sm text-ink-soft" onClick={() => { setRejecting(null); setNote(""); }}>Cancel</button>
                            <button disabled={busy === l.id} onClick={() => void decide(l, false)}
                              className="rounded-md bg-danger px-3 py-1 text-sm font-medium text-white disabled:opacity-50">Confirm reject</button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex justify-end gap-2">
                          <button disabled={busy === l.id} onClick={() => setRejecting(l.id)}
                            className="rounded-md border border-line px-3 py-1 text-sm text-danger hover:bg-surface-2 disabled:opacity-50">Reject</button>
                          <button disabled={busy === l.id} onClick={() => void decide(l, true)}
                            className="rounded-md bg-primary px-3 py-1 text-sm font-medium text-white disabled:opacity-50">Approve</button>
                        </div>
                      )
                    ) : (
                      <span className="text-xs text-ink-soft">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
