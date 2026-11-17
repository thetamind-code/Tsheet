import { useEffect, useMemo, useRef, useState } from "react";
import { StatusBadge, PlusIcon, XIcon, CheckIcon, ChevronLeftIcon, ChevronRightIcon } from "../lib/ui";
import { ApiError, assignmentsApi, holidaysApi, leavesApi, type LeaveRequestOut, projectsApi, tasksApi, timesheetsApi, type AssignmentOut, type ProjectOut, type TaskOut, type TimesheetOut } from "../lib/api";
import { addWeeks, DAY_LABELS, formatWeekRange, startOfWeek, toISODate, weekDatesFrom } from "../lib/dates";
import { formatHours } from "../lib/format";
import VoiceInputButton from "./VoiceInputButton";
import RichTextEditor from "./RichTextEditor";
import RichText from "./RichText";
import { forSave } from "../lib/richText";

interface Row {
  projectId: string;
  projectName: string;
  /** The task hours are logged against (null = just the project). */
  taskId: string | null;
  /** The task's name; for an entry with no linked task this is the old free-text name. */
  task: string;
  /** Hours logged on the project's overtime bill code (a separate row so they bill at the overtime rate). */
  overtime: boolean;
  hours: string[]; // length 7, aligned with weekDates
}

// One row per project and task, so a project can carry several tasks in the same week.
const rowKey = (r: { projectId: string; taskId: string | null; task: string; overtime?: boolean }) =>
  `${r.projectId}|${r.taskId ?? `n:${r.task}`}|${r.overtime ? "ot" : "reg"}`;

function rowsFromTimesheet(ts: TimesheetOut | null, weekDates: string[]): Row[] {
  if (!ts) return [];
  const byKey = new Map<string, Row>();
  for (const e of ts.entries) {
    const dayIndex = weekDates.indexOf(e.entry_date);
    if (dayIndex === -1) continue;
    const key = `${e.project_id}|${e.task_id ?? `n:${e.task_name ?? ""}`}|${e.is_overtime ? "ot" : "reg"}`;
    let row = byKey.get(key);
    if (!row) {
      row = {
        projectId: e.project_id,
        projectName: e.project_name ?? "Unknown project",
        taskId: e.task_id ?? null,
        task: e.task_name ?? "",
        overtime: !!e.is_overtime,
        hours: ["", "", "", "", "", "", ""],
      };
      byKey.set(key, row);
    }
    row.hours[dayIndex] = String(e.hours);
  }
  return Array.from(byKey.values());
}

const CURRENT_WEEK_START = toISODate(startOfWeek());

export default function MyTimesheet({ initialWeekStart }: { initialWeekStart?: string | null }) {
  const [weekStart, setWeekStart] = useState(initialWeekStart ?? CURRENT_WEEK_START);
  const weekDates = useMemo(() => weekDatesFrom(weekStart), [weekStart]);

  const [timesheetId, setTimesheetId] = useState<string | null>(null);
  const [status, setStatus] = useState<"draft" | "submitted" | "approved" | "rejected">("draft");
  const [rows, setRows] = useState<Row[]>([]);
  const [employeeComment, setEmployeeComment] = useState("");
  const [dictating, setDictating] = useState(false);
  const [rejectionReason, setRejectionReason] = useState<string | null>(null);
  const [allTimesheets, setAllTimesheets] = useState<TimesheetOut[] | null>(null);
  const [projects, setProjects] = useState<ProjectOut[]>([]);
  const [myAssignments, setMyAssignments] = useState<AssignmentOut[]>([]);
  // Per project: the overtime bill code available to me and the project's standard hours per day.
  const [projectOt, setProjectOt] = useState<Record<string, { enabled: boolean; percent: number | null; standard: number }>>({});
  useEffect(() => {
    assignmentsApi
      .myProjects()
      .then((list) => setProjectOt(Object.fromEntries(list.map((p) => [p.project_id, { enabled: !!p.overtime_enabled, percent: p.overtime_percent ?? null, standard: p.standard_hours ?? 8 }]))))
      .catch(() => {});
  }, []);
  const [openTasks, setOpenTasks] = useState<TaskOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [showAddProject, setShowAddProject] = useState(false);
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [apiError, setApiError] = useState<string | null>(null);
  // Organization holidays falling in the visible week (date -> name).
  const [holidayMap, setHolidayMap] = useState<Record<string, string>>({});

  // Approved leave in the visible week (date -> description); full days lock the cell.
  const [leaveMap, setLeaveMap] = useState<Record<string, { label: string; full: boolean }>>({});

  useEffect(() => {
    let cancelled = false;
    leavesApi
      .list(weekDates[0], weekDates[6])
      .then((res) => {
        if (cancelled) return;
        const m: Record<string, { label: string; full: boolean }> = {};
        (res as LeaveRequestOut[])
          .filter((l) => l.status === "approved")
          .forEach((l) => {
            weekDates.forEach((d) => {
              if (d >= l.from_date && d <= l.to_date) {
                const part = l.day_part === "full" ? "" : l.day_part === "first" ? " (first half)" : " (second half)";
                m[d] = { label: `${l.leave_type[0].toUpperCase()}${l.leave_type.slice(1)} leave${part}`, full: l.day_part === "full" };
              }
            });
          });
        setLeaveMap(m);
      })
      .catch(() => { if (!cancelled) setLeaveMap({}); });
    return () => { cancelled = true; };
  }, [weekDates]);

  useEffect(() => {
    let cancelled = false;
    holidaysApi
      .list(weekDates[0], weekDates[6])
      .then((res) => {
        if (cancelled) return;
        const m: Record<string, string> = {};
        res.holidays.forEach((h) => { m[h.date] = h.name; });
        setHolidayMap(m);
      })
      .catch(() => { if (!cancelled) setHolidayMap({}); });
    return () => { cancelled = true; };
  }, [weekDates]);

  // Empty (no-hours) rows per week, so adding a task row isn't lost on save/reload or week change.
  const pendingRows = useRef<Record<string, Row[]>>({});
  const rowsWeek = useRef<string | null>(null);
  useEffect(() => {
    if (rowsWeek.current) pendingRows.current[rowsWeek.current] = rows.filter((x) => x.hours.every((h) => h.trim() === ""));
  }, [rows]);

  function reload() {
    return Promise.all([timesheetsApi.listMine(), projectsApi.list({ mine: true }), assignmentsApi.mine(), tasksApi.mine().catch(() => [] as TaskOut[])])
      .then(([mine, myProjects, assigned, tasks]) => {
        setAllTimesheets(mine);
        setProjects(myProjects);
        setMyAssignments(assigned);
        // Only the tasks assigned to me can be picked on my timesheet.
        setOpenTasks(tasks.filter((t) => t.is_mine));
      })
      .catch(() => setApiError("Couldn't load your timesheet."))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Whenever the loaded timesheets or the selected week changes, sync the
  // editable form state to whatever exists (or doesn't) for that week.
  useEffect(() => {
    if (!allTimesheets) return;
    const current = allTimesheets.find((t) => t.week_start_date === weekStart) ?? null;
    setTimesheetId(current?.id ?? null);
    setStatus(current?.status ?? "draft");
    const loaded = rowsFromTimesheet(current, weekDatesFrom(weekStart));
    // Rows the user added (project/task) but hasn't entered hours on aren't saved
    // by the server — keep them so a task doesn't vanish until it's really removed.
    const loadedKeys = new Set(loaded.map(rowKey));
    const canEdit = !current || current.status === "draft" || current.status === "rejected";
    const extra = canEdit
      ? (pendingRows.current[weekStart] ?? []).filter((x) => !loadedKeys.has(rowKey(x)))
      : [];
    rowsWeek.current = weekStart;
    setRows([...loaded, ...extra]);
    setEmployeeComment(current?.employee_comment ?? "");
    setRejectionReason(current?.rejection_reason ?? null);
    setErrors({});
    setShowAddProject(false);
  }, [allTimesheets, weekStart]);

  // Time can only be logged on a project on days inside one of the user's
  // assignments to it (inclusive). The server enforces this too.
  function dayAllowed(projectId: string, isoDate: string) {
    return myAssignments.some((a) => a.project_id === projectId && a.start_date <= isoDate && isoDate <= a.end_date);
  }
  // The assignment that applies to this row this week (falls back to the first
  // one on the project) — supplies the Project Role and Bill Code columns.
  function rowAssignment(projectId: string) {
    const mine = myAssignments.filter((a) => a.project_id === projectId);
    return (
      mine.find((a) => a.start_date <= weekDates[6] && a.end_date >= weekDates[0]) ?? mine[0] ?? null
    );
  }
  function assignmentSummary(projectId: string) {
    const list = myAssignments.filter((a) => a.project_id === projectId);
    return list.map((a) => `${a.start_date} → ${a.end_date}`).join(", ");
  }

  const editable = status === "draft" || status === "rejected";
  const rowTotals = rows.map((r) => r.hours.reduce((sum, h) => sum + (parseFloat(h) || 0), 0));
  const dayTotals = DAY_LABELS.map((_, di) => rows.reduce((sum, r) => sum + (parseFloat(r.hours[di]) || 0), 0));
  const grandTotal = rowTotals.reduce((a, b) => a + b, 0);
  // Overtime = the hours logged on the Overtime rows, which can only be filled on designated holidays.
  const overtimeByDay = DAY_LABELS.map((_, di) =>
    Math.round(rows.reduce((sum, r) => sum + (r.overtime ? parseFloat(r.hours[di]) || 0 : 0), 0) * 100) / 100);
  const overtimeTotal = overtimeByDay.reduce((a, b) => a + b, 0);

  function updateHour(rowIndex: number, dayIndex: number, value: string) {
    setRows((prev) =>
      prev.map((r, i) => (i === rowIndex ? { ...r, hours: r.hours.map((h, di) => (di === dayIndex ? value : h)) } : r))
    );
    const num = parseFloat(value);
    const key = `${rowIndex}-${dayIndex}`;
    if (!isNaN(num) && (num > 24 || num < 0)) {
      setErrors((e) => ({ ...e, [key]: "0–24h" }));
    } else if (!isNaN(num) && num > 8) {
      setErrors((e) => ({ ...e, [key]: "Max 8h" }));
    } else {
      setErrors((e) => {
        const n = { ...e };
        delete n[key];
        return n;
      });
    }
  }

  function removeRow(rowIndex: number) {
    setRows((prev) => prev.filter((_, i) => i !== rowIndex));
  }

  function addProject(project: ProjectOut) {
    setRows((prev) => [...prev, { projectId: project.id, projectName: project.name, taskId: null, task: "", overtime: false, hours: ["", "", "", "", "", "", ""] }]);
    setShowAddProject(false);
  }

  // Another row for the same project, to log hours against a different task.
  function addTaskRow(rowIndex: number) {
    setRows((prev) => {
      const src = prev[rowIndex];
      const next = { projectId: src.projectId, projectName: src.projectName, taskId: null, task: "", overtime: src.overtime, hours: ["", "", "", "", "", "", ""] };
      return [...prev.slice(0, rowIndex + 1), next, ...prev.slice(rowIndex + 1)];
    });
  }

  // A row for the same project (and task) whose hours are logged on the project's overtime bill code.
  function addOvertimeRow(rowIndex: number) {
    setRows((prev) => {
      const src = prev[rowIndex];
      const next: Row = { projectId: src.projectId, projectName: src.projectName, taskId: src.taskId, task: src.task, overtime: true, hours: ["", "", "", "", "", "", ""] };
      let at = rowIndex;
      while (at + 1 < prev.length && prev[at + 1].projectId === src.projectId) at++; // after the project's other rows
      return [...prev.slice(0, at + 1), next, ...prev.slice(at + 1)];
    });
  }

  // Tasks my manager gave me that aren't on this week's timesheet yet.
  const assignedToAdd = openTasks.filter((t) => t.is_mine && !rows.some((r) => r.taskId === t.id));

  function addAssignedTask(t: TaskOut) {
    setRows((prev) => {
      // Fill an empty row of that project if there is one, else add a row beside the project's others.
      const blank = prev.findIndex((r) => r.projectId === t.project_id && !r.overtime && !r.taskId && !r.task && r.hours.every((h) => h === ""));
      if (blank >= 0) return prev.map((r, i) => (i === blank ? { ...r, taskId: t.id, task: t.name } : r));
      const row = { projectId: t.project_id, projectName: t.project_name ?? projects.find((p) => p.id === t.project_id)?.name ?? "", taskId: t.id, task: t.name, overtime: false, hours: ["", "", "", "", "", "", ""] };
      const last = prev.map((r) => r.projectId).lastIndexOf(t.project_id);
      return last >= 0 ? [...prev.slice(0, last + 1), row, ...prev.slice(last + 1)] : [...prev, row];
    });
  }

  function pickTask(rowIndex: number, taskId: string) {
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== rowIndex) return r;
        const t = openTasks.find((x) => x.id === taskId);
        return { ...r, taskId: t ? t.id : null, task: t ? t.name : "" };
      })
    );
  }

  function buildEntries() {
    const entries: { project_id: string; task_id?: string; task_name?: string; entry_date: string; hours: number; is_overtime?: boolean }[] = [];
    rows.forEach((row) => {
      row.hours.forEach((h, di) => {
        const num = parseFloat(h);
        if (!isNaN(num) && num > 0) {
          entries.push({
            project_id: row.projectId,
            ...(row.taskId ? { task_id: row.taskId } : { task_name: row.task || undefined }),
            entry_date: weekDates[di],
            hours: num,
            ...(row.overtime ? { is_overtime: true } : {}),
          });
        }
      });
    });
    return entries;
  }

  async function handleSaveDraft() {
    setSaving(true);
    setApiError(null);
    try {
      const saved = await timesheetsApi.saveDraft({
        week_start_date: weekStart,
        entries: buildEntries(),
        employee_comment: forSave(employeeComment),
      });
      setTimesheetId(saved.id);
      await reload();
      setToast("Draft saved");
      window.setTimeout(() => setToast(null), 2000);
    } catch (e) {
      setApiError(e instanceof ApiError ? e.message : "Couldn't save draft.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSubmit() {
    setSaving(true);
    setApiError(null);
    try {
      const saved = await timesheetsApi.saveDraft({
        week_start_date: weekStart,
        entries: buildEntries(),
        employee_comment: forSave(employeeComment),
      });
      const submitted = await timesheetsApi.submit(saved.id);
      setTimesheetId(submitted.id);
      setStatus(submitted.status);
      setShowSubmitModal(false);
      await reload();
      setToast(wasRejected ? "Timesheet resubmitted for approval" : "Timesheet submitted for approval");
      window.setTimeout(() => setToast(null), 2500);
    } catch (e) {
      setApiError(e instanceof ApiError ? e.message : "Couldn't submit timesheet.");
      setShowSubmitModal(false);
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return <div className="max-w-5xl mx-auto text-sm text-ink-soft">Loading…</div>;
  }

  const statusLabel = status.charAt(0).toUpperCase() + status.slice(1);
  // Archived/completed projects stay visible in existing rows (so past
  // logged time isn't hidden), but can't be picked to log NEW hours
  // against — the backend rejects it too (see timesheet_service.save_draft)
  // if it ever slips through here.
  // Only projects the user is assigned to during this week can be added.
  const availableProjects = projects.filter(
    (p) =>
      p.status === "active" &&
      !rows.some((r) => r.projectId === p.id) &&
      weekDates.some((d) => dayAllowed(p.id, d))
  );
  const wasRejected = status === "rejected";
  // Hours sitting on days outside the assignment (e.g. entered before it was
  // changed) must be cleared before saving/submitting.
  const hasOutOfRange = rows.some((r) => r.hours.some((h, di) => parseFloat(h) > 0 && !dayAllowed(r.projectId, weekDates[di])));
  const isCurrentWeek = weekStart === CURRENT_WEEK_START;
  // Two rows on the same project and task would overwrite each other once saved.
  const seenKeys = new Set<string>();
  const duplicateRows = new Set<number>();
  rows.forEach((r, i) => {
    const k = rowKey(r);
    if (seenKeys.has(k)) duplicateRows.add(i);
    seenKeys.add(k);
  });

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setWeekStart((w) => addWeeks(w, -1))}
              aria-label="Previous week"
              className="p-1 rounded-md text-ink-soft hover:bg-paper hover:text-ink transition-colors"
            >
              <ChevronLeftIcon size={15} />
            </button>
            <p className="text-sm text-ink-soft">{formatWeekRange(weekStart, weekDates[6])}</p>
            <button
              onClick={() => setWeekStart((w) => addWeeks(w, 1))}
              aria-label="Next week"
              className="p-1 rounded-md text-ink-soft hover:bg-paper hover:text-ink transition-colors"
            >
              <ChevronRightIcon size={15} />
            </button>
            {!isCurrentWeek && (
              <button
                onClick={() => setWeekStart(CURRENT_WEEK_START)}
                className="text-xs font-medium text-primary hover:underline ml-1"
              >
                This week
              </button>
            )}
          </div>
        </div>
        <StatusBadge status={statusLabel} />
      </div>

      {apiError && (
        <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">{apiError}</div>
      )}

      {hasOutOfRange && editable && (
        <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">
          Some hours fall outside your assignment dates (highlighted). Clear them to save or submit.
        </div>
      )}

      {duplicateRows.size > 0 && editable && (
        <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">
          Two rows use the same project and task (highlighted). Pick a different task, or remove one row.
        </div>
      )}

      {wasRejected && rejectionReason && (
        <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">
          <strong>Rejected:</strong> {rejectionReason} — make your changes and resubmit below.
        </div>
      )}

      {/* Ledger grid */}
      <div className="bg-surface border border-line rounded-lg overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px]">
            <thead>
              <tr className="border-b border-line bg-paper">
                <th className="text-left text-[11px] font-semibold text-ink-soft px-4 py-3 uppercase tracking-wide w-[22%]">
                  Project
                </th>
                <th className="text-left text-[11px] font-semibold text-ink-soft px-3 py-3 uppercase tracking-wide w-[14%]">
                  Project Role
                </th>
                <th className="text-left text-[11px] font-semibold text-ink-soft px-3 py-3 uppercase tracking-wide w-[12%]">
                  Bill Code
                </th>
                {DAY_LABELS.map((d, di) => {
                  const hol = holidayMap[weekDates[di]];
                  const dt = new Date(weekDates[di] + "T00:00:00");
                  return (
                    <th
                      key={d}
                      title={hol ? `Holiday: ${hol}` : undefined}
                      className={`text-center text-[11px] font-semibold px-1 py-2 uppercase tracking-wide ${
                        hol ? "bg-emerald-50 text-emerald-700" : "text-ink-soft"
                      }`}
                    >
                      <span className="block">{d}</span>
                      <span className="block text-[11px] font-mono font-normal normal-case tabular-nums">
                        {dt.getDate()} {dt.toLocaleString("en-US", { month: "short" })}
                      </span>
                    </th>
                  );
                })}
                <th className="text-center text-[11px] font-semibold text-ink-soft px-3 py-3 uppercase tracking-wide">Total</th>
                <th className="w-10" />
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri} className="border-b border-line hover:bg-paper/60 transition-colors">
                  <td className="px-4 py-2.5">
                    <p className="text-sm font-medium text-ink">
                      {row.projectName}
                      {row.overtime && <span className="ml-2 align-middle text-[10px] font-medium text-brass border border-brass/40 rounded-sm px-1">Overtime</span>}
                    </p>
                    <p className="text-[10px] text-ink-faint">Assigned {assignmentSummary(row.projectId) || "— none"}</p>
                    {(() => {
                      const choices = openTasks.filter((t) => t.project_id === row.projectId);
                      const current = row.taskId ? choices.find((t) => t.id === row.taskId) : null;
                      // Nothing to pick and nothing chosen: keep the row as it was.
                      if (!editable && !row.task) return null;
                      if (!editable) return <p className="text-[11px] text-ink-soft mt-1">Task: {row.task}</p>;
                      if (choices.length === 0 && !row.task) return null;
                      return (
                        <select
                          value={row.taskId ?? ""}
                          onChange={(e) => pickTask(ri, e.target.value)}
                          aria-label={`Task for ${row.projectName}`}
                          className={`mt-1 w-full max-w-[220px] h-7 px-1.5 rounded-sm border text-[11px] bg-surface ${
                            duplicateRows.has(ri) ? "border-danger text-danger" : "border-line text-ink-soft"
                          }`}
                        >
                          <option value="">{row.task && !row.taskId ? `${row.task} (not linked)` : "No task selected"}</option>
                          {row.taskId && !current && <option value={row.taskId}>{row.task}</option>}
                          {choices.map((t) => (
                            <option key={t.id} value={t.id}>{t.name}</option>
                          ))}
                        </select>
                      );
                    })()}
                  </td>
                  <td className="px-3 py-2.5 text-sm text-ink">{rowAssignment(row.projectId)?.role_name ?? "—"}</td>
                  <td className="px-3 py-2.5 text-sm font-mono font-semibold text-ink">
                    {rowAssignment(row.projectId)?.bill_code ?? "—"}
                    {row.overtime && <span className="ml-1 text-[10px] font-sans font-semibold text-brass border border-brass/40 rounded-sm px-1">OT</span>}
                  </td>
                  {row.hours.map((h, di) => {
                    const key = `${ri}-${di}`;
                    const allowed = dayAllowed(row.projectId, weekDates[di]);
                    const holiday = holidayMap[weekDates[di]];
                    const leave = leaveMap[weekDates[di]];
                    const leaveLocked = !!leave?.full;
                    // Regular rows are read-only on a holiday (holiday work goes on the OT row); OT rows work on any day.
                    const holidayLocked = !row.overtime && !!holiday;
                    const outOfRange = !allowed && !leaveLocked && h.trim() !== "" && parseFloat(h) > 0;
                    const hasError = !!errors[key] || outOfRange;
                    return (
                      <td key={di} title={leave ? `Approved ${leave.label}${leaveLocked ? " — hours can't be logged" : ""}` : holiday ? `Holiday: ${holiday}` : undefined} className={`px-1 py-2.5 text-center ${holiday ? "bg-emerald-50" : ""}`}>
                        <input
                          value={leaveLocked ? "0" : h}
                          onChange={(e) => updateHour(ri, di, e.target.value)}
                          disabled={!editable || leaveLocked || holidayLocked || (!allowed && !outOfRange)}
                          readOnly={leaveLocked || holidayLocked}
                          title={
                            leave
                              ? `Approved ${leave.label}${leaveLocked ? " — hours can't be logged" : ""}`
                              : holiday && !row.overtime
                              ? `Holiday: ${holiday} — log holiday work on the OT row`
                              : holiday
                              ? `Holiday: ${holiday}`
                              : row.overtime
                              ? "Overtime hours"
                              : allowed ? undefined : "Outside your assignment dates for this project"
                          }
                          className={`w-11 h-8 text-center text-sm font-mono tabular-nums rounded-sm border outline-none transition-colors ${
                            leaveLocked || (holidayLocked && h.trim() === "")
                              ? "border-line bg-line/40 text-ink-faint cursor-not-allowed"
                              : hasError
                              ? "border-danger text-danger bg-danger-bg"
                              : "border-line text-ink focus:border-primary bg-paper disabled:opacity-60 disabled:bg-line/40 disabled:cursor-not-allowed"
                          }`}
                        />
                      </td>
                    );
                  })}
                  <td className="px-3 py-2.5 text-center text-sm font-semibold text-ink font-mono tabular-nums">
                    {formatHours(rowTotals[ri])}h
                  </td>
                  <td className="px-2 py-2.5 text-center whitespace-nowrap">
                    {editable && !row.overtime && projectOt[row.projectId]?.enabled && (() => {
                      const hasOt = rows.some((x) => x.overtime && x.projectId === row.projectId && x.taskId === row.taskId && x.task === row.task);
                      const off = hasOt;
                      return (
                        <button
                          onClick={() => !off && addOvertimeRow(ri)}
                          aria-disabled={off}
                          className={`mr-1 h-6 px-2 text-[11px] font-bold rounded-md transition-colors ${
                            off ? "bg-brass/15 text-brass/60 cursor-not-allowed" : "bg-brass text-white hover:opacity-90 shadow-sm"
                          }`}
                          aria-label={`Add an overtime row for ${row.projectName}`}
                          title={hasOt ? "Overtime row already added for this task" : "Add an overtime row (any day, including weekends and holidays)"}
                        >
                          OT
                        </button>
                      );
                    })()}
                    {editable && openTasks.some((t) => t.project_id === row.projectId) && (
                      <button
                        onClick={() => addTaskRow(ri)}
                        className="text-ink-faint hover:text-primary transition-colors p-1"
                        aria-label={`Add another task row for ${row.projectName}`}
                        title="Log hours on another task of this project"
                      >
                        <PlusIcon size={13} />
                      </button>
                    )}
                    {editable && (
                      <button
                        onClick={() => removeRow(ri)}
                        className="text-ink-faint hover:text-danger transition-colors p-1"
                        aria-label="Remove row"
                      >
                        <XIcon size={13} />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={11} className="px-5 py-8 text-center text-sm text-ink-soft">
                    No projects added yet.
                  </td>
                </tr>
              )}
              <tr className="bg-paper border-t-2 border-line">
                <td className="px-4 py-3 text-xs font-bold text-ink-soft uppercase tracking-wide">Daily total</td>
                <td />
                <td />
                {dayTotals.map((t, di) => (
                  <td key={di} className="px-1 py-3 text-center text-sm font-bold text-ink font-mono tabular-nums">
                    {t > 0 ? `${formatHours(t)}h` : <span className="text-ink-faint">—</span>}
                  </td>
                ))}
                <td className="px-3 py-3 text-center text-lg font-bold text-brass font-mono tabular-nums">
                  {formatHours(grandTotal)}h
                </td>
                <td />
              </tr>
              <tr className="bg-paper">
                <td className="px-4 pb-3 text-xs font-bold text-ink-soft uppercase tracking-wide" title="Total of the hours logged on Overtime rows, per day">
                  Overtime
                </td>
                <td />
                <td />
                {overtimeByDay.map((t, di) => (
                  <td key={di} className={`px-1 pb-3 text-center text-sm font-mono tabular-nums ${t > 0 ? "font-bold text-brass" : "text-ink-faint"}`}>
                    {t > 0 ? `${formatHours(t)}h` : "—"}
                  </td>
                ))}
                <td className={`px-3 pb-3 text-center text-sm font-bold font-mono tabular-nums ${overtimeTotal > 0 ? "text-brass" : "text-ink-faint"}`}>
                  {overtimeTotal > 0 ? `${formatHours(overtimeTotal)}h` : "—"}
                </td>
                <td />
              </tr>
            </tbody>
          </table>
        </div>

        {editable && assignedToAdd.length > 0 && (
          <div className="px-4 py-3 border-t border-line bg-primary/5">
            <p className="text-xs font-semibold text-ink mb-2">Tasks assigned to you</p>
            <div className="flex flex-wrap gap-2">
              {assignedToAdd.map((t) => (
                <button
                  key={t.id} onClick={() => addAssignedTask(t)}
                  title={t.due_date ? `Due ${t.due_date.slice(0, 10)}` : undefined}
                  className="inline-flex items-center gap-1.5 px-2.5 h-7 rounded-md border border-line bg-surface text-xs text-ink hover:bg-paper transition-colors"
                >
                  <PlusIcon />
                  <span className="font-medium">{t.name}</span>
                  <span className="text-ink-faint">· {t.project_name}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {editable && (
          <div className="px-4 py-3 border-t border-line relative">
            {!showAddProject ? (
              <button
                onClick={() => setShowAddProject(true)}
                className="flex items-center gap-2 text-xs font-medium text-primary hover:underline"
              >
                <PlusIcon />
                Add project
              </button>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs text-ink-soft">Add:</span>
                {availableProjects.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => addProject(p)}
                    className="px-2.5 h-7 rounded-md border border-line text-xs text-ink hover:bg-paper transition-colors"
                  >
                    {p.name}
                  </button>
                ))}
                {availableProjects.length === 0 && (
                  <span className="text-xs text-ink-faint">No more projects available.</span>
                )}
                <button onClick={() => setShowAddProject(false)} className="text-xs text-ink-soft hover:text-ink ml-1">
                  Cancel
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Weekly summary */}
      <div className="bg-surface border border-line rounded-lg p-5 space-y-2">
        <div className="flex items-center justify-between">
          <label htmlFor="weekly-summary" className="text-xs font-semibold text-ink-soft uppercase tracking-wide">
            Weekly Summary
          </label>
          {editable && (
            <VoiceInputButton value={employeeComment} onChange={setEmployeeComment} onActiveChange={setDictating} asHtml />
          )}
        </div>
        {editable ? (
          <RichTextEditor
            id="weekly-summary"
            value={employeeComment}
            onChange={setEmployeeComment}
            readOnly={dictating}
            placeholder="Summarize what you worked on this week…"
          />
        ) : (
          <div id="weekly-summary" className="rounded-md border border-line bg-paper px-3 py-2 text-sm text-ink min-h-[40px]">
            {employeeComment ? <RichText html={employeeComment} /> : <span className="text-ink-faint">No summary.</span>}
          </div>
        )}
      </div>

      {/* Totals + actions strip */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-surface border border-line rounded-lg px-5 py-4">
        <div className="flex items-baseline gap-2">
          <span className="text-sm text-ink-soft">Week total</span>
          <span className="text-3xl font-bold font-mono tabular-nums text-brass">{formatHours(grandTotal)}</span>
          <span className="text-sm text-ink-soft">of 40 hours</span>
          {overtimeTotal > 0 && (
            <span className="ml-3 text-sm text-ink-soft">
              · Overtime <strong className="font-mono tabular-nums text-brass">{formatHours(overtimeTotal)}h</strong>
            </span>
          )}
        </div>
        <div className="flex gap-2">
          {editable && (
            <>
              <button
                onClick={handleSaveDraft}
                disabled={saving || duplicateRows.size > 0}
                className="h-9 px-4 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors disabled:opacity-60"
              >
                Save Draft
              </button>
              <button
                onClick={() => setShowSubmitModal(true)}
                disabled={Object.keys(errors).length > 0 || saving || grandTotal <= 0 || hasOutOfRange || duplicateRows.size > 0}
                className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {wasRejected ? "Resubmit for Approval" : "Submit for Approval"}
              </button>
            </>
          )}
          {!editable && (
            <span className="text-sm text-ink-soft">
              This timesheet is <strong className="text-ink">{status}</strong> and can no longer be edited.
            </span>
          )}
        </div>
      </div>

      {/* Submit confirmation modal */}
      {showSubmitModal && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-surface-raised rounded-lg shadow-2xl w-full max-w-sm p-6 animate-fade-in">
            <h3 className="text-base font-semibold text-ink mb-1">{wasRejected ? "Resubmit timesheet?" : "Submit timesheet?"}</h3>
            <p className="text-sm text-ink-soft leading-relaxed mb-5">
              You're submitting <strong className="text-brass font-mono">{formatHours(grandTotal)}h</strong> for{" "}
              {formatWeekRange(weekStart, weekDates[6])}. You won't be able to edit it once it's sent for approval.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => setShowSubmitModal(false)}
                className="flex-1 h-9 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleSubmit}
                disabled={saving}
                className="flex-1 h-9 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors flex items-center justify-center gap-2 disabled:opacity-60"
              >
                <CheckIcon size={13} />
                Submit
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-6 right-6 bg-sidebar text-sidebar-fg text-sm px-4 py-3 rounded-md shadow-lg animate-fade-in z-50">
          {toast}
        </div>
      )}
    </div>
  );
}
