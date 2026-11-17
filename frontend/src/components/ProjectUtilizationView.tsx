// Utilization per project: effort submitted (submitted + approved timesheets) against capacity, where capacity is
// 8h per working day of each assignment minus approved leave. Used as its own page (left menu, managers / admins /
// superuser) and inside the Reports tabs.
import { useEffect, useMemo, useState } from "react";
import { ApiError, projectUtilizationApi, type ProjectUtilization } from "../lib/api";
import { formatShortDate } from "../lib/dates";
import { Panel } from "../lib/ui";
import { ChartCard, ColumnChart, DonutChart, HBarChart, LineChart, SERIES, type Datum } from "./charts";

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const RANGES = [
  { weeks: 4, label: "Last 4 weeks" },
  { weeks: 8, label: "Last 8 weeks" },
  { weeks: 12, label: "Last 12 weeks" },
  { weeks: 26, label: "Last 26 weeks" },
];
// How far forward the period runs. Hours logged on later dates (e.g. next week's overtime, already submitted) only show
// once the period reaches them; the working days in between then count as capacity too.
const THROUGH = [
  { id: "today", label: "Through today" },
  { id: "month", label: "Through end of month" },
  { id: "4w", label: "Through next 4 weeks" },
];
const pct = (part: number, whole: number) => (whole > 0 ? Math.round((part / whole) * 1000) / 10 : 0);
const tone = (u: number) => (u > 100 ? "text-danger" : u >= 80 ? "text-success" : u >= 50 ? "text-warning" : "text-ink-soft");

export default function ProjectUtilizationView({ embedded = false }: { embedded?: boolean }) {
  const [projectId, setProjectId] = useState("");
  const [weeks, setWeeks] = useState(12);
  const [through, setThrough] = useState("today");
  const [data, setData] = useState<ProjectUtilization | null>(null);
  const [choices, setChoices] = useState<{ id: string; name: string }[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const today = new Date();
    const end = new Date(today);
    if (through === "month") end.setMonth(today.getMonth() + 1, 0);
    else if (through === "4w") end.setDate(today.getDate() + 28);
    const start = new Date(today);
    start.setDate(today.getDate() - weeks * 7 + 1);
    setData(null);
    projectUtilizationApi
      .get({ project_id: projectId || undefined, start_date: iso(start), end_date: iso(end) })
      .then((d) => {
        setData(d);
        setChoices(d.choices);
        setError(null);
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load utilization."));
  }, [projectId, weeks, through]);

  const d = useMemo(() => {
    if (!data) return null;
    const projects = data.projects;
    const byProject: Datum[] = projects.map((p) => ({ label: p.name, value: p.utilization })).sort((a, b) => b.value - a.value);
    const weekMap = new Map<string, { capacity: number; leave: number; logged: number; overtime: number }>();
    projects.forEach((p) =>
      p.weekly.forEach((w) => {
        const x = weekMap.get(w.week_start_date) ?? { capacity: 0, leave: 0, logged: 0, overtime: 0 };
        x.capacity += w.capacity; x.leave += w.leave; x.logged += w.logged; x.overtime += w.overtime ?? 0;
        weekMap.set(w.week_start_date, x);
      })
    );
    const weekly = [...weekMap.entries()].sort(([a], [b]) => (a < b ? -1 : 1)).map(([week, v]) => ({ week, ...v }));
    const personMap = new Map<string, { name: string; capacity: number; logged: number; overtime: number }>();
    projects.forEach((p) =>
      p.people.forEach((x) => {
        const v = personMap.get(x.user_id) ?? { name: x.name, capacity: 0, logged: 0, overtime: 0 };
        v.capacity += x.capacity; v.logged += x.logged; v.overtime += x.overtime ?? 0;
        personMap.set(x.user_id, v);
      })
    );
    const byPerson: Datum[] = [...personMap.values()]
      .filter((v) => v.capacity > 0)
      .map((v) => ({ label: v.name, value: pct(v.logged, v.capacity) }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 15);
    const overtimeByPerson: Datum[] = [...personMap.values()]
      .filter((v) => v.overtime > 0)
      .map((v) => ({ label: v.name, value: Math.round(v.overtime * 10) / 10 }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 15);
    const bands = [
      ["Under 50%", (v: number) => v < 50],
      ["50–79%", (v: number) => v >= 50 && v < 80],
      ["80–100%", (v: number) => v >= 80 && v <= 100],
      ["Over 100%", (v: number) => v > 100],
    ] as const;
    const personUtil = [...personMap.values()].filter((v) => v.capacity > 0).map((v) => pct(v.logged, v.capacity));
    const bandData: Datum[] = bands.map(([label, f]) => ({ label, value: personUtil.filter(f).length })).filter((b) => b.value > 0);
    return { projects, byProject, weekly, byPerson, bandData, overtimeByPerson };
  }, [data]);

  const t = data?.totals;
  const cards = t
    ? [
        { label: "Utilization", value: `${t.utilization}%`, accent: tone(t.utilization) },
        { label: "Capacity (net of leave)", value: `${t.capacity_hours}h` },
        { label: "Effort submitted", value: `${t.logged_hours}h` },
        { label: "Overtime", value: `${t.overtime_hours ?? 0}h` },
        { label: "Approved leave", value: `${t.leave_hours}h` },
      ]
    : [];

  return (
    <div className={embedded ? "space-y-5" : "max-w-6xl mx-auto space-y-5"}>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="text-sm text-ink-soft max-w-2xl">
          Submitted effort against capacity per project. Capacity is {data?.hours_per_day ?? 8}h per working day of each
          assignment, less approved leave; people on several projects have each day split between them. Draft and rejected
          timesheets are not counted.
        </p>
        <div className="flex gap-2">
          <select
            aria-label="Project"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink"
          >
            <option value="">All projects</option>
            {choices.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
          <select
            aria-label="Period"
            value={weeks}
            onChange={(e) => setWeeks(Number(e.target.value))}
            className="rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink"
          >
            {RANGES.map((r) => (
              <option key={r.weeks} value={r.weeks}>{r.label}</option>
            ))}
          </select>
          <select
            aria-label="Through"
            value={through}
            onChange={(e) => setThrough(e.target.value)}
            className="rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink"
          >
            {THROUGH.map((t) => (
              <option key={t.id} value={t.id}>{t.label}</option>
            ))}
          </select>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {!d && !error && <p className="text-sm text-ink-soft">Loading…</p>}

      {d && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            {cards.map((c) => (
              <div key={c.label} className="bg-surface border border-line rounded-lg p-5">
                <p className="text-xs font-medium text-ink-soft mb-1.5">{c.label}</p>
                <p className={`text-2xl font-semibold font-mono tabular-nums ${c.accent ?? "text-ink"}`}>{c.value}</p>
              </div>
            ))}
          </div>

          <div className="grid lg:grid-cols-2 gap-5">
            <ChartCard
              title="Weekly utilization"
              subtitle="Submitted effort ÷ capacity"
              columns={["Week of", "Capacity h", "Leave h", "Submitted h", "Utilization %"]}
              rows={d.weekly.map((w) => [w.week, Math.round(w.capacity * 10) / 10, w.leave, w.logged, pct(w.logged, w.capacity)])}
              empty={d.weekly.length === 0}
            >
              <LineChart
                labels={d.weekly.map((w) => formatShortDate(w.week))}
                unit="%"
                series={[{ name: "Utilization", color: SERIES[0], values: d.weekly.map((w) => pct(w.logged, w.capacity)) }]}
              />
            </ChartCard>
            <ChartCard
              title="Capacity, leave and effort"
              subtitle="Hours per week"
              columns={["Week of", "Capacity", "Submitted", "Leave"]}
              rows={d.weekly.map((w) => [w.week, Math.round(w.capacity * 10) / 10, w.logged, w.leave])}
              empty={d.weekly.length === 0}
            >
              <LineChart
                labels={d.weekly.map((w) => formatShortDate(w.week))}
                unit="h"
                series={[
                  { name: "Capacity", color: SERIES[2], values: d.weekly.map((w) => Math.round(w.capacity * 10) / 10) },
                  { name: "Submitted", color: SERIES[0], values: d.weekly.map((w) => w.logged) },
                  { name: "Leave", color: SERIES[1], values: d.weekly.map((w) => w.leave) },
                ]}
              />
            </ChartCard>
            <ChartCard
              title="Overtime hours"
              subtitle="Hours logged on overtime rows, per week"
              columns={["Week of", "Overtime h"]}
              rows={d.weekly.map((w) => [w.week, Math.round(w.overtime * 10) / 10])}
              empty={d.weekly.every((w) => w.overtime === 0)}
            >
              <ColumnChart data={d.weekly.map((w) => ({ label: formatShortDate(w.week), value: Math.round(w.overtime * 10) / 10 }))} unit="h" />
            </ChartCard>
            <ChartCard
              title="Overtime by person"
              subtitle="Hours, top 15"
              columns={["Person", "Overtime h"]}
              rows={d.overtimeByPerson.map((x) => [x.label, x.value])}
              empty={d.overtimeByPerson.length === 0}
            >
              <HBarChart data={d.overtimeByPerson} unit="h" />
            </ChartCard>
            {d.projects.length > 1 && (
              <ChartCard
                title="Utilization by project"
                columns={["Project", "Utilization %"]}
                rows={d.byProject.map((x) => [x.label, x.value])}
                empty={d.byProject.length === 0}
              >
                <HBarChart data={d.byProject} unit="%" />
              </ChartCard>
            )}
            <ChartCard
              title="Utilization by person"
              subtitle="Top 15"
              columns={["Person", "Utilization %"]}
              rows={d.byPerson.map((x) => [x.label, x.value])}
              empty={d.byPerson.length === 0}
            >
              <HBarChart data={d.byPerson} unit="%" />
            </ChartCard>
            <ChartCard
              title="People by utilization band"
              columns={["Band", "People"]}
              rows={d.bandData.map((x) => [x.label, x.value])}
              empty={d.bandData.length === 0}
            >
              <DonutChart data={d.bandData} centerLabel="people" />
            </ChartCard>
            {d.projects.length > 1 && (
              <ChartCard
                title="Submitted effort by project"
                subtitle="Hours"
                columns={["Project", "Hours"]}
                rows={d.projects.map((p) => [p.name, p.logged_hours])}
                empty={d.projects.every((p) => p.logged_hours === 0)}
              >
                <ColumnChart data={d.projects.map((p) => ({ label: p.name, value: p.logged_hours }))} unit="h" />
              </ChartCard>
            )}
          </div>

          <Panel title="Projects">
            {d.projects.length === 0 ? (
              <p className="p-5 text-sm text-ink-soft">No assignments or submitted effort in this period.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-ink-soft border-b border-line">
                      <th className="px-5 py-2.5 font-medium">Project</th>
                      <th className="px-3 py-2.5 font-medium text-right">Capacity</th>
                      <th className="px-3 py-2.5 font-medium text-right">Leave</th>
                      <th className="px-3 py-2.5 font-medium text-right">Submitted</th>
                      <th className="px-3 py-2.5 font-medium text-right">Approved</th>
                      <th className="px-3 py-2.5 font-medium text-right">Billable</th>
                      <th className="px-3 py-2.5 font-medium text-right">Overtime</th>
                      <th className="px-5 py-2.5 font-medium text-right">Utilization</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.projects.map((p) => (
                      <tr key={p.project_id} className="border-b border-line last:border-0">
                        <td className="px-5 py-2.5 text-ink font-medium">{p.name}</td>
                        {[p.capacity_hours, p.leave_hours, p.logged_hours, p.approved_hours, p.billable_hours, p.overtime_hours ?? 0].map((v, i) => (
                          <td key={i} className="px-3 py-2.5 text-right font-mono tabular-nums">{v}h</td>
                        ))}
                        <td className={`px-5 py-2.5 text-right font-mono tabular-nums font-semibold ${tone(p.utilization)}`}>{p.utilization}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          {projectId && d.projects[0] && (
            <Panel title={`${d.projects[0].name}: people`}>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-ink-soft border-b border-line">
                      <th className="px-5 py-2.5 font-medium">Person</th>
                      <th className="px-3 py-2.5 font-medium text-right">Capacity</th>
                      <th className="px-3 py-2.5 font-medium text-right">Leave</th>
                      <th className="px-3 py-2.5 font-medium text-right">Submitted</th>
                      <th className="px-3 py-2.5 font-medium text-right">Approved</th>
                      <th className="px-3 py-2.5 font-medium text-right">Overtime</th>
                      <th className="px-5 py-2.5 font-medium text-right">Utilization</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.projects[0].people.map((x) => (
                      <tr key={x.user_id} className="border-b border-line last:border-0">
                        <td className="px-5 py-2.5 text-ink">{x.name}</td>
                        {[x.capacity, x.leave, x.logged, x.approved, x.overtime ?? 0].map((v, i) => (
                          <td key={i} className="px-3 py-2.5 text-right font-mono tabular-nums">{v}h</td>
                        ))}
                        <td className={`px-5 py-2.5 text-right font-mono tabular-nums font-semibold ${tone(x.utilization)}`}>{x.utilization}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
