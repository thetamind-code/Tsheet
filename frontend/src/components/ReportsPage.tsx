import { useEffect, useState } from "react";
import ProjectUtilizationView from "./ProjectUtilizationView";
import { StatusBadge, Panel } from "../lib/ui";
import { reportsApi, type HoursByProject, type HoursByWeek, type TeamHoursByWeek } from "../lib/api";
import { formatShortDate } from "../lib/dates";
import { timesheetStatusLabel, formatHours } from "../lib/format";

const PALETTE = ["#23345A", "#A9762F", "#2A5C86", "#2E6F4E", "#A6382A", "#5B6579", "#C8CBC1"];

/** Normalized shape both the personal (per-timesheet-status) and team
 *  (many people's timesheets combined, so no single status applies) weekly
 *  reports are mapped into, so the chart/table below can stay one component. */
interface WeekRow {
  week_start_date: string;
  hours: number;
  approvedHours: number;
  status?: HoursByWeek["status"];
}

export default function ReportsPage({ role }: { role: "employee" | "manager" }) {
  const [byProject, setByProject] = useState<HoursByProject[] | null>(null);
  const [byWeek, setByWeek] = useState<WeekRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const projectPromise =
      role === "manager" ? reportsApi.teamHoursByProject() : reportsApi.myHoursByProject();
    const weekPromise: Promise<WeekRow[]> =
      role === "manager"
        ? reportsApi.teamHoursByWeek(8).then((weeks: TeamHoursByWeek[]) =>
            weeks.map((w) => ({ week_start_date: w.week_start_date, hours: w.hours, approvedHours: w.approved_hours }))
          )
        : reportsApi.myHoursByWeek(8).then((weeks) =>
            weeks.map((w) => ({
              week_start_date: w.week_start_date,
              hours: w.hours,
              approvedHours: w.status === "approved" ? w.hours : 0,
              status: w.status,
            }))
          );

    Promise.all([projectPromise, weekPromise])
      .then(([p, w]) => {
        setByProject(p);
        setByWeek(w);
      })
      .catch(() => setError(role === "manager" ? "Couldn't load your team's reports." : "Couldn't load your reports."));
  }, [role]);

  if (error) {
    return <div className="max-w-5xl mx-auto text-sm text-danger">{error}</div>;
  }
  if (!byProject || !byWeek) {
    return <div className="max-w-5xl mx-auto text-sm text-ink-soft">Loading…</div>;
  }

  const totalHours = byProject.reduce((s, p) => s + p.hours, 0);
  const projectData = byProject.map((p, i) => ({
    ...p,
    color: PALETTE[i % PALETTE.length],
    pct: totalHours > 0 ? Math.round((p.hours / totalHours) * 100) : 0,
  }));

  const weeksAsc = [...byWeek].sort((a, b) => (a.week_start_date < b.week_start_date ? -1 : 1));
  const maxWeekly = Math.max(1, ...weeksAsc.map((w) => w.hours));
  const approvedHours = byWeek.reduce((s, w) => s + w.approvedHours, 0);
  const utilization = totalHours > 0 ? Math.round((approvedHours / totalHours) * 100) : 0;

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <p className="text-sm text-ink-soft">
        {role === "manager" ? "Your team's logged hours and project breakdown" : "Your hours and project breakdown"}
      </p>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: "Total Hours (90d)", value: formatHours(totalHours), unit: "hrs" },
          { label: "Approved Hours", value: formatHours(approvedHours), unit: "hrs", accent: "brass" },
          { label: "Projects Logged", value: String(byProject.length) },
          { label: "Approved Share", value: String(utilization), unit: "%", accent: "success" },
        ].map((s) => (
          <div key={s.label} className="bg-surface border border-line rounded-lg p-5">
            <p className="text-xs font-medium text-ink-soft mb-1.5">{s.label}</p>
            <p className={`text-2xl font-semibold font-mono tabular-nums ${s.accent === "brass" ? "text-brass" : s.accent === "success" ? "text-success" : "text-ink"}`}>
              {s.value}
              {s.unit && <span className="text-sm font-sans font-medium text-ink-soft ml-1">{s.unit}</span>}
            </p>
          </div>
        ))}
      </div>

      <div className="grid lg:grid-cols-2 gap-5">
        <Panel title="Weekly Hours">
          <div className="p-5">
            {weeksAsc.length === 0 ? (
              <p className="text-sm text-ink-soft">No timesheet data yet.</p>
            ) : (
              <div className="flex items-end gap-3 h-40">
                {weeksAsc.map((w) => {
                  const barHeightPct = (w.hours / maxWeekly) * 100;
                  const approvedSharePct = w.hours > 0 ? (w.approvedHours / w.hours) * 100 : 0;
                  return (
                    <div key={w.week_start_date} className="flex-1 flex flex-col items-center gap-1">
                      <span className="text-[10px] font-medium text-ink-soft font-mono">{formatHours(w.hours)}</span>
                      <div className="w-full relative" style={{ height: "100px" }}>
                        <div
                          className="absolute bottom-0 left-0 right-0 rounded-t-sm transition-all overflow-hidden"
                          style={{ height: `${barHeightPct}%` }}
                        >
                          <div className="absolute inset-0" style={{ background: "var(--color-brass)" }} />
                          <div
                            className="absolute bottom-0 left-0 right-0"
                            style={{ height: `${approvedSharePct}%`, background: "var(--color-primary-soft)" }}
                          />
                        </div>
                      </div>
                      <span className="text-[10px] font-medium text-ink-soft">{formatShortDate(w.week_start_date)}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </Panel>

        <Panel title="Hours by Project">
          {projectData.length === 0 ? (
            <p className="p-5 text-sm text-ink-soft">No hours logged in the last 90 days.</p>
          ) : (
            <div className="p-5 flex items-center gap-6">
              <div className="relative flex-shrink-0" style={{ width: 120, height: 120 }}>
                <svg viewBox="0 0 36 36" className="w-full h-full -rotate-90">
                  {(() => {
                    let offset = 0;
                    return projectData.map((p) => {
                      const dash = p.pct;
                      const el = (
                        <circle
                          key={p.project_id}
                          cx="18"
                          cy="18"
                          r="15.9"
                          fill="none"
                          stroke={p.color}
                          strokeWidth="3"
                          strokeDasharray={`${dash} ${100 - dash}`}
                          strokeDashoffset={-offset}
                        />
                      );
                      offset += dash;
                      return el;
                    });
                  })()}
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-lg font-bold text-ink font-mono tabular-nums">{formatHours(totalHours)}h</span>
                  <span className="text-[10px] text-ink-soft">total</span>
                </div>
              </div>
              <div className="flex-1 space-y-2">
                {projectData.map((p) => (
                  <div key={p.project_id} className="flex items-center gap-2">
                    <div className="w-2.5 h-2.5 rounded-full flex-shrink-0" style={{ background: p.color }} />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between mb-0.5">
                        <span className="text-xs font-medium text-ink truncate">{p.project_name}</span>
                        <span className="text-xs text-ink-soft ml-1 font-mono">{p.pct}%</span>
                      </div>
                      <div className="w-full bg-paper rounded-full h-1">
                        <div className="h-1 rounded-full" style={{ width: `${p.pct}%`, background: p.color }} />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Panel>
      </div>

      <Panel title="Weekly Hours Breakdown">
        <table className="w-full">
          <thead>
            <tr className="border-b border-line bg-paper">
              {(role === "manager" ? ["Week", "Team Hours", "Approved Hours", "Approved %"] : ["Week", "Hours", "Status", "Utilization"]).map((h) => (
                <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {byWeek.map((w) => {
              const approvedPct = w.hours > 0 ? Math.round((w.approvedHours / w.hours) * 100) : 0;
              return (
                <tr key={w.week_start_date} className="border-b border-line last:border-0 hover:bg-paper transition-colors">
                  <td className="px-5 py-3.5 text-sm font-medium text-ink">Week of {formatShortDate(w.week_start_date)}</td>
                  <td className="px-5 py-3.5 text-sm font-semibold text-ink font-mono tabular-nums">{formatHours(w.hours)}h</td>
                  {role === "manager" ? (
                    <>
                      <td className="px-5 py-3.5 text-sm text-ink-soft font-mono tabular-nums">{formatHours(w.approvedHours)}h</td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2">
                          <div className="w-20 bg-paper rounded-full h-1.5">
                            <div className="h-1.5 rounded-full bg-primary" style={{ width: `${approvedPct}%` }} />
                          </div>
                          <span className="text-xs text-ink-soft font-mono tabular-nums">{approvedPct}%</span>
                        </div>
                      </td>
                    </>
                  ) : (
                    <>
                      <td className="px-5 py-3.5">
                        <StatusBadge status={timesheetStatusLabel(w.status ?? "draft")} />
                      </td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2">
                          <div className="w-20 bg-paper rounded-full h-1.5">
                            <div className="h-1.5 rounded-full bg-primary" style={{ width: `${Math.min(100, (w.hours / 40) * 100)}%` }} />
                          </div>
                          <span className="text-xs text-ink-soft font-mono tabular-nums">{Math.round((w.hours / 40) * 100)}%</span>
                        </div>
                      </td>
                    </>
                  )}
                </tr>
              );
            })}
            {byWeek.length === 0 && (
              <tr>
                <td colSpan={4} className="px-5 py-12 text-center">
                  <p className="text-sm text-ink-soft">No timesheet data yet.</p>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </Panel>

      {role === "manager" && (
        <section className="space-y-3 pt-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-brass">Project utilization</h2>
          <ProjectUtilizationView embedded />
        </section>
      )}
    </div>
  );
}
