import RichText from "./RichText";
import { useEffect, useState } from "react";
import { Avatar, CheckIcon, XIcon, ChevronLeftIcon } from "../lib/ui";
import { ApiError, timesheetsApi, tokenStore, type TimesheetOut } from "../lib/api";
import { approvalApi, type ApprovalInfo } from "../lib/approvalApi";
import { DAY_LABELS, formatWeekRange, weekDatesFrom } from "../lib/dates";
import { formatHours } from "../lib/format";

interface ReviewTimesheetProps {
  timesheetId: string;
  onBack: () => void;
}

export default function ReviewTimesheet({ timesheetId, onBack }: ReviewTimesheetProps) {
  const [timesheet, setTimesheet] = useState<(TimesheetOut & ApprovalInfo) | null>(null);
  const [loading, setLoading] = useState(true);
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    timesheetsApi
      .get(timesheetId)
      .then(setTimesheet)
      .catch(() => setError("Couldn't load this timesheet."))
      .finally(() => setLoading(false));
  }, [timesheetId]);

  async function handleApprove() {
    setBusy(true);
    setError(null);
    try {
      const updated = await timesheetsApi.approve(timesheetId, comment || undefined);
      setTimesheet(updated);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't approve this timesheet.");
    } finally {
      setBusy(false);
    }
  }

  async function handleApproveProject(projectId: string) {
    setBusy(true);
    setError(null);
    try {
      await approvalApi.approveProject(timesheetId, projectId, comment || undefined);
      setTimesheet(await timesheetsApi.get(timesheetId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't approve this project.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReopen() {
    if (!confirm("Reopen this approved timesheet? It goes back to the employee as a draft to edit and resubmit.")) return;
    setBusy(true);
    setError(null);
    try {
      await timesheetsApi.reopen(timesheetId);
      onBack();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't reopen this timesheet.");
      setBusy(false);
    }
  }

  async function handleReject() {
    setBusy(true);
    setError(null);
    try {
      const updated = await timesheetsApi.reject(timesheetId, rejectReason);
      setTimesheet(updated);
      setShowRejectModal(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't reject this timesheet.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return <div className="max-w-5xl mx-auto text-sm text-ink-soft">Loading…</div>;
  }
  if (error && !timesheet) {
    return <div className="max-w-5xl mx-auto text-sm text-danger">{error}</div>;
  }
  if (!timesheet) return null;

  const weekDates = weekDatesFrom(timesheet.week_start_date);

  // Group entries by project for the grid.
  const rowsByProject = new Map<string, { project: string; task: string; hours: number[] }>();
  for (const e of timesheet.entries) {
    const di = weekDates.indexOf(e.entry_date);
    if (di === -1) continue;
    // One row per project and task, so hours on different tasks stay apart.
    const rowKey = `${e.project_id}|${e.task_id ?? `n:${e.task_name ?? ""}`}`;
    let row = rowsByProject.get(rowKey);
    if (!row) {
      row = { project: e.project_name ?? "Unknown project", task: e.task_name ?? "", hours: [0, 0, 0, 0, 0, 0, 0] };
      rowsByProject.set(rowKey, row);
    }
    row.hours[di] += e.hours;
    if (!row.task && e.task_name) row.task = e.task_name;
  }
  const rows = Array.from(rowsByProject.values()).map((r) => ({ ...r, total: r.hours.reduce((a, b) => a + b, 0) }));
  const dayTotals = DAY_LABELS.map((_, di) => rows.reduce((s, r) => s + r.hours[di], 0));

  if (timesheet.status === "approved") {
    return (
      <div className="max-w-lg mx-auto mt-16 text-center">
        <div className="w-16 h-16 rounded-full bg-success-bg flex items-center justify-center mx-auto mb-4">
          <div className="w-9 h-9 rounded-full bg-success flex items-center justify-center text-white">
            <CheckIcon size={18} />
          </div>
        </div>
        <h2 className="text-xl font-semibold text-ink mb-2">Timesheet approved</h2>
        <p className="text-sm text-ink-soft mb-6">The employee has been notified.</p>
        <div className="bg-surface border border-line rounded-lg px-6 py-4 text-left space-y-2 mb-8">
          <div className="flex justify-between text-sm">
            <span className="text-ink-soft">Employee</span>
            <span className="font-medium text-ink">{timesheet.user_name}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-ink-soft">Week</span>
            <span className="font-medium text-ink">{formatWeekRange(timesheet.week_start_date, timesheet.week_end_date)}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-ink-soft">Total hours</span>
            <span className="font-semibold text-brass font-mono tabular-nums">{formatHours(timesheet.total_hours)}h</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-ink-soft">Status</span>
            <span className="font-semibold text-success">Approved</span>
          </div>
          {timesheet.employee_comment && (
            <div className="pt-3 mt-1 border-t border-line">
              <p className="text-xs font-medium text-ink-soft mb-1">Employee comment</p>
              <RichText html={timesheet.employee_comment} className="text-sm text-ink" />
            </div>
          )}
        </div>
        {error && <p className="text-sm text-danger mb-3">{error}</p>}
        <div className="flex items-center justify-center gap-3">
          <button
            onClick={onBack}
            className="h-10 px-6 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors"
          >
            Return to Team Timesheets
          </button>
          {timesheet.can_reopen && (
            <button
              onClick={handleReopen}
              disabled={busy}
              className="h-10 px-5 rounded-md border border-line text-sm font-semibold text-ink hover:bg-paper transition-colors disabled:opacity-50"
            >
              Reopen timesheet
            </button>
          )}
        </div>
      </div>
    );
  }

  const isRejected = timesheet.status === "rejected";
  const isPending =
    timesheet.status === "submitted" ||
    // overdue: a draft for a week that has ended, with hours: the manager can still approve or reject it
    (timesheet.status === "draft" && timesheet.week_end_date < new Date().toISOString().slice(0, 10) && timesheet.total_hours > 0);
  const steps = timesheet.approval_steps ?? [];
  const routed = steps.length > 0; // goes through project approvers (levels), not just the reporting manager
  const canAct = !routed || timesheet.can_review === true;
  const meId = tokenStore.getUser()?.id;
  const myProjectSteps = steps.filter((st) => st.is_current && st.project_id && meId && st.approver_ids.includes(meId));
  const stepIndex = isRejected ? 1 : 2; // "Submitted" done; "Pending Approval" active for submitted, complete-ish for rejected

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <div className="flex items-center gap-3">
        <button onClick={onBack} className="flex items-center gap-2 text-sm text-ink-soft hover:text-ink transition-colors">
          <ChevronLeftIcon />
          Back
        </button>
        <span className="text-line-strong">/</span>
        <h2 className="text-base font-semibold text-ink">Review Timesheet</h2>
      </div>

      {error && (
        <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">{error}</div>
      )}

      <div className="bg-surface border border-line rounded-lg px-5 py-4 flex flex-wrap items-center gap-4">
        <Avatar name={timesheet.user_name ?? "?"} size={40} />
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold text-ink">{timesheet.user_name}</p>
          <p className="text-xs text-ink-soft">{formatWeekRange(timesheet.week_start_date, timesheet.week_end_date)}</p>
        </div>
        <div className="flex items-center gap-3">
          <span
            className={`inline-flex items-center px-2.5 py-1 rounded-sm text-xs font-semibold ${
              isRejected ? "bg-danger-bg text-danger" : "bg-warning-bg text-warning"
            }`}
          >
            {isRejected ? "Rejected" : "Pending Approval"}
          </span>
        </div>
      </div>

      {/* Workflow timeline */}
      <div className="bg-surface border border-line rounded-lg px-5 py-4">
        <div className="flex items-center gap-0">
          {["Draft", "Submitted", "Pending Approval", "Approved"].map((step, i, arr) => {
            const active = i <= stepIndex;
            return (
              <div key={step} className="flex items-center flex-1 min-w-0">
                <div className="flex flex-col items-center gap-1 min-w-0">
                  <div
                    className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold font-mono ${
                      active ? "bg-primary text-white" : "border-2 border-line text-ink-faint"
                    }`}
                  >
                    {i < stepIndex ? <CheckIcon size={10} /> : i + 1}
                  </div>
                  <span className={`text-[10px] font-medium truncate max-w-[70px] text-center ${active ? "text-primary" : "text-ink-faint"}`}>
                    {step}
                  </span>
                </div>
                {i < arr.length - 1 && <div className={`flex-1 h-0.5 mx-1 ${i < stepIndex ? "bg-primary" : "bg-line"}`} />}
              </div>
            );
          })}
        </div>
      </div>

      {/* Timesheet grid */}
      <div className="bg-surface border border-line rounded-lg overflow-hidden">
        <div className="px-5 py-3 border-b border-line">
          <h3 className="text-sm font-semibold text-ink">Timesheet Details</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[600px]">
            <thead>
              <tr className="border-b border-line bg-paper">
                <th className="text-left text-[11px] font-semibold text-ink-soft px-4 py-3 uppercase tracking-wide">Project</th>
                <th className="text-left text-[11px] font-semibold text-ink-soft px-3 py-3 uppercase tracking-wide">Task</th>
                {DAY_LABELS.map((d) => (
                  <th key={d} className="text-center text-[11px] font-semibold text-ink-soft px-2 py-3 uppercase tracking-wide">
                    {d}
                  </th>
                ))}
                <th className="text-center text-[11px] font-semibold text-ink-soft px-3 py-3 uppercase tracking-wide">Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i} className="border-b border-line hover:bg-paper/60 transition-colors">
                  <td className="px-4 py-3 text-sm font-medium text-ink">{row.project}</td>
                  <td className="px-3 py-3 text-sm text-ink-soft">{row.task}</td>
                  {row.hours.map((h, di) => (
                    <td key={di} className="px-2 py-3 text-center text-sm text-ink font-mono tabular-nums">
                      {h > 0 ? formatHours(h) : <span className="text-ink-faint">—</span>}
                    </td>
                  ))}
                  <td className="px-3 py-3 text-center text-sm font-semibold text-ink font-mono tabular-nums">{formatHours(row.total)}h</td>
                </tr>
              ))}
              <tr className="bg-paper border-t-2 border-line">
                <td className="px-4 py-3 text-xs font-bold text-ink-soft uppercase tracking-wide">Total</td>
                <td />
                {dayTotals.map((t, di) => (
                  <td key={di} className="px-2 py-3 text-center text-sm font-bold text-ink font-mono tabular-nums">
                    {t > 0 ? `${formatHours(t)}h` : <span className="text-ink-faint">—</span>}
                  </td>
                ))}
                <td className="px-3 py-3 text-center text-sm font-bold text-brass font-mono tabular-nums">{formatHours(timesheet.total_hours)}h</td>
              </tr>
            </tbody>
          </table>
        </div>
        {timesheet.employee_comment && (
          <div className="px-5 py-3 border-t border-line bg-paper">
            <p className="text-xs text-ink-soft font-medium">Employee comment:</p>
            <RichText html={timesheet.employee_comment} className="text-sm text-ink mt-1" />
          </div>
        )}
      </div>

      {routed && (
        <div className="bg-surface border border-line rounded-lg px-5 py-4 space-y-3">
          <h3 className="text-sm font-semibold text-ink">Approval progress</h3>
          {Array.from(new Set(steps.map((st) => st.project_id ?? "__mgr"))).map((key) => {
            const group = steps.filter((st) => (st.project_id ?? "__mgr") === key).sort((a, b) => a.level - b.level);
            return (
              <div key={key}>
                <p className="text-xs font-semibold text-ink mb-1.5">{group[0].project_id ? group[0].project_name : "Reporting manager"}</p>
                <ol className="space-y-1">
                  {group.map((st) => (
                    <li key={st.id} className="flex flex-wrap items-center gap-2 text-xs">
                      {st.project_id && <span className="text-ink-soft w-14">Level {st.level}</span>}
                      <span
                        className={`px-2 py-0.5 rounded-sm font-semibold ${
                          st.status === "approved"
                            ? "bg-success-bg text-success"
                            : st.status === "rejected"
                              ? "bg-danger-bg text-danger"
                              : st.status === "pending" && st.is_current
                                ? "bg-warning-bg text-warning"
                                : "bg-paper text-ink-soft"
                        }`}
                      >
                        {st.status === "pending" ? (st.is_current ? "Waiting" : "Later") : st.status === "cancelled" ? "Not reached" : st.status[0].toUpperCase() + st.status.slice(1)}
                      </span>
                      <span className="text-ink">{st.approvers.join(", ") || "—"}</span>
                      {st.status === "approved" && st.acted_by_name && <span className="text-ink-soft">· approved by {st.acted_by_name}</span>}
                      {st.status === "rejected" && st.acted_by_name && <span className="text-danger">· rejected by {st.acted_by_name}</span>}
                    </li>
                  ))}
                </ol>
              </div>
            );
          })}
        </div>
      )}

      {/* Manager review section */}
      {isPending && routed && !canAct && (
        <div className="px-4 py-3 rounded-md bg-warning-bg text-warning text-xs leading-relaxed">
          {timesheet.awaiting ? `Waiting for ${timesheet.awaiting}.` : "Nothing is waiting for you on this timesheet."}
        </div>
      )}
      {isPending && canAct && (
        <div className="bg-surface border border-line rounded-lg px-5 py-4 space-y-3">
          <h3 className="text-sm font-semibold text-ink">Manager Review</h3>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Add comments (optional)…"
            rows={3}
            className="w-full text-sm border border-line rounded-md px-3 py-2.5 text-ink placeholder:text-ink-faint focus:outline-none focus:border-primary transition-all resize-none bg-paper"
          />
          <div className="flex gap-3">
            <button
              onClick={handleApprove}
              disabled={busy}
              className="h-9 px-5 rounded-md bg-success text-white text-sm font-semibold hover:opacity-90 transition-opacity flex items-center gap-2 disabled:opacity-60"
            >
              <CheckIcon size={13} />
              {routed ? (myProjectSteps.length > 1 ? "Approve all mine" : "Approve") : "Approve Timesheet"}
            </button>
            {myProjectSteps.length > 1 &&
              myProjectSteps.map((st) => (
                <button
                  key={st.id}
                  onClick={() => handleApproveProject(st.project_id as string)}
                  disabled={busy}
                  className="h-9 px-4 rounded-md border border-success text-success text-sm font-semibold hover:bg-success-bg transition-colors disabled:opacity-60"
                >
                  Approve {st.project_name}
                </button>
              ))}
            <button
              onClick={() => setShowRejectModal(true)}
              disabled={busy}
              className="h-9 px-5 rounded-md border border-danger text-danger text-sm font-semibold hover:bg-danger-bg transition-colors flex items-center gap-2 disabled:opacity-60"
            >
              <XIcon size={13} />
              Reject Timesheet
            </button>
          </div>
        </div>
      )}

      {isRejected && timesheet.rejection_reason && (
        <div className="bg-surface border border-line rounded-lg px-5 py-4">
          <h3 className="text-sm font-semibold text-ink mb-2">Rejection reason</h3>
          <p className="text-sm text-ink-soft">{timesheet.rejection_reason}</p>
        </div>
      )}

      {showRejectModal && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-surface-raised rounded-lg shadow-2xl w-full max-w-sm">
            <div className="px-6 pt-6 pb-4">
              <h3 className="text-base font-semibold text-ink mb-1">Reject Timesheet</h3>
              <p className="text-xs text-ink-soft leading-relaxed mb-4">
                Explain what needs to be corrected so the employee can resubmit.
              </p>
              <textarea
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="e.g. Please correct Wednesday's hours for Project Alpha."
                rows={4}
                className="w-full text-sm border border-line rounded-md px-3 py-2.5 text-ink placeholder:text-ink-faint focus:outline-none focus:border-danger transition-all resize-none mb-4"
              />
              <div className="flex gap-3">
                <button
                  onClick={() => setShowRejectModal(false)}
                  className="flex-1 h-9 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors"
                >
                  Cancel
                </button>
                <button
                  onClick={handleReject}
                  disabled={!rejectReason.trim() || busy}
                  className="flex-1 h-9 rounded-md bg-danger text-white text-sm font-semibold hover:opacity-90 transition-opacity disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Reject Timesheet
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
