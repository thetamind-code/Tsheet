import { useEffect, useState } from "react";
import { StatusBadge, Panel, FilterTabs } from "../lib/ui";
import { timesheetsApi, type TimesheetOut, type User } from "../lib/api";
import { DAY_LABELS, formatShortDate, formatWeekRange, startOfWeek, toISODate, weekDatesFrom } from "../lib/dates";
import { timesheetStatusLabel, formatHours } from "../lib/format";

const TS_FILTERS = ["All", "Pending", "Approved"];
const TS_STATUS: Record<string, string> = { Pending: "submitted", Approved: "approved" };

interface EmployeeDashboardProps {
  user: User;
  /** Opens My Timesheet - on the given week, or the current week when none is passed. */
  onOpenTimesheet: (weekStart?: string) => void;
}

export default function EmployeeDashboard({ user, onOpenTimesheet }: EmployeeDashboardProps) {
  const [timesheets, setTimesheets] = useState<TimesheetOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tsFilter, setTsFilter] = useState("All");

  useEffect(() => {
    timesheetsApi
      .listMine()
      .then(setTimesheets)
      .catch(() => setError("Couldn't load your timesheets."));
  }, []);

  if (error) {
    return <div className="max-w-5xl mx-auto text-sm text-danger">{error}</div>;
  }
  if (!timesheets) {
    return <div className="max-w-5xl mx-auto text-sm text-ink-soft">Loading…</div>;
  }

  const currentWeekStart = toISODate(startOfWeek());
  const currentTimesheet = timesheets.find((t) => t.week_start_date === currentWeekStart) ?? null;

  const hoursByDate = new Map<string, number>();
  for (const e of currentTimesheet?.entries ?? []) {
    hoursByDate.set(e.entry_date, (hoursByDate.get(e.entry_date) ?? 0) + e.hours);
  }
  const weekDates = weekDatesFrom(currentWeekStart);
  const weekDays = weekDates.map((date, i) => ({
    day: DAY_LABELS[i].toUpperCase(),
    date: date.slice(-2),
    hours: hoursByDate.get(date) ?? 0,
  }));
  const weekTotal = weekDays.reduce((s, d) => s + d.hours, 0);

  const now = new Date();
  const monthTotal = timesheets
    .filter((t) => {
      const [y, m] = t.week_start_date.split("-").map(Number);
      return y === now.getFullYear() && m === now.getMonth() + 1;
    })
    .reduce((s, t) => s + t.total_hours, 0);
  const pendingCount = timesheets.filter((t) => t.status === "submitted").length;
  const approvedCount = timesheets.filter((t) => t.status === "approved").length;

  const summaryCards = [
    { label: "Total This Month", value: formatHours(monthTotal), unit: "hrs" },
    { label: "This Week", value: formatHours(weekTotal), unit: "hrs", accent: "brass" },
    { label: "Pending Approval", value: String(pendingCount), accent: "warning" },
    { label: "Approved", value: String(approvedCount), accent: "success" },
  ];

  const recentTimesheets = [...timesheets]
    .filter((t) => tsFilter === "All" || t.status === TS_STATUS[tsFilter])
    .sort((a, b) => (a.week_start_date < b.week_start_date ? 1 : -1))
    .slice(0, 5);

  const firstName = user.full_name.split(" ")[0];

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-ink">Good morning, {firstName}</h2>
        <p className="text-sm text-ink-soft mt-0.5">Here's your timesheet overview.</p>
      </div>

      {/* Summary cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {summaryCards.map((card) => (
          <div key={card.label} className="bg-surface border border-line rounded-lg p-5">
            <p className="text-xs font-medium text-ink-soft mb-1.5">{card.label}</p>
            <p
              className={`text-2xl font-semibold font-mono tabular-nums ${
                card.accent === "brass"
                  ? "text-brass"
                  : card.accent === "warning"
                    ? "text-warning"
                    : card.accent === "success"
                      ? "text-success"
                      : "text-ink"
              }`}
            >
              {card.value}
              {card.unit && <span className="text-sm font-sans font-medium text-ink-soft ml-1">{card.unit}</span>}
            </p>
          </div>
        ))}
      </div>

      {/* Current timesheet — ledger hero moment */}
      <Panel
        title="Current Timesheet"
        subtitle={formatWeekRange(currentWeekStart, weekDates[6])}
        right={<StatusBadge status={currentTimesheet ? timesheetStatusLabel(currentTimesheet.status) : "Draft"} />}
      >
        <div className="px-5 py-4">
          <div className="grid grid-cols-7 gap-2">
            {weekDays.map(({ day, date, hours }) => (
              <div key={day} className="flex flex-col items-center gap-2">
                <div className="text-[10px] font-medium text-ink-soft">{day}</div>
                <div className="text-xs font-semibold text-ink font-mono">{date}</div>
                <div className="w-full bg-paper rounded-sm overflow-hidden" style={{ height: "48px" }}>
                  <div
                    className="w-full rounded-sm bg-primary transition-all"
                    style={{ height: `${(hours / 10) * 100}%`, marginTop: `${100 - (hours / 10) * 100}%` }}
                  />
                </div>
                <div className="text-[11px] font-semibold text-ink font-mono tabular-nums">{formatHours(hours)}h</div>
              </div>
            ))}
          </div>
          <div className="flex items-center justify-between mt-4 pt-4 border-t border-line">
            <span className="text-xs text-ink-soft">
              Total:{" "}
              <strong className="text-brass font-mono text-base tabular-nums">{formatHours(weekTotal)}</strong>
              {" "}hours
            </span>
            <div className="flex gap-2">
              <button
                onClick={() => onOpenTimesheet()}
                className="h-8 px-4 rounded-md bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary-hover transition-colors"
              >
                Open Timesheet
              </button>
            </div>
          </div>
        </div>
      </Panel>

      {/* Recent timesheets */}
      <Panel title="Recent Timesheets" right={<FilterTabs options={TS_FILTERS} value={tsFilter} onChange={setTsFilter} />}>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-line">
                {["Week", "Total Hours", "Submitted", "Status", "Action"].map((h) => (
                  <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {recentTimesheets.map((ts) => (
                <tr key={ts.id} className="border-b border-line last:border-0 hover:bg-paper transition-colors">
                  <td className="px-5 py-3.5 text-sm text-ink font-medium">
                    {formatWeekRange(ts.week_start_date, ts.week_end_date)}
                  </td>
                  <td className="px-5 py-3.5 text-sm text-ink font-mono tabular-nums">{formatHours(ts.total_hours)}h</td>
                  <td className="px-5 py-3.5 text-sm text-ink-soft font-mono tabular-nums">
                    {ts.submitted_at ? formatShortDate(ts.submitted_at) : "—"}
                  </td>
                  <td className="px-5 py-3.5">
                    <StatusBadge status={timesheetStatusLabel(ts.status)} />
                  </td>
                  <td className="px-5 py-3.5">
                    <button
                      onClick={() => onOpenTimesheet(ts.week_start_date)}
                      className="text-xs font-medium text-primary hover:underline"
                    >
                      {ts.status === "draft" ? "Edit" : "View"}
                    </button>
                  </td>
                </tr>
              ))}
              {recentTimesheets.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-5 py-12 text-center">
                    <p className="text-sm text-ink-soft">{tsFilter === "All" ? "No timesheets yet." : `No ${tsFilter.toLowerCase()} timesheets.`}</p>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
