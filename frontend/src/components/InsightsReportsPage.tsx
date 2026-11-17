// AI powered Insights (admin / superuser). Two tabs:
//  - Reports: standard charts on projects, users, project assignments and
//    timesheet data.
//  - Advanced Insights: a natural-language chart builder (UI only for now).
import { useEffect, useMemo, useRef, useState } from "react";
import {
  assignmentsApi,
  orgReportsApi,
  projectsApi,
  roleLabel,
  usersApi,
  type AssignmentOut,
  type OrgOverview,
  type OrgUtilization,
  type ProjectOut,
  type User,
} from "../lib/api";
import { formatShortDate } from "../lib/dates";
import { exportFileName, saveBlob, type ExportSet } from "../lib/exportReports";
import AdvancedInsightsTab from "./AdvancedInsightsTab";
import ProjectUtilizationView from "./ProjectUtilizationView";
import { BRAND, ChartCard, ColumnChart, DonutChart, HBarChart, LineChart, SERIES, type Datum } from "./charts";

type Tab = "reports" | "insights";

/** Count items by a key, largest first. */
function countBy<T>(items: T[], key: (t: T) => string): Datum[] {
  const m = new Map<string, number>();
  items.forEach((i) => m.set(key(i), (m.get(key(i)) ?? 0) + 1));
  return Array.from(m, ([label, value]) => ({ label, value })).sort((a, b) => b.value - a.value);
}

const pct = (part: number, whole: number) => (whole > 0 ? Math.round((part / whole) * 100) : 0);
/** People grouped by how much of their capacity they logged. */
function bands(values: number[]): Datum[] {
  const defs: [string, (v: number) => boolean][] = [
    ["Under 50%", (v) => v < 50],
    ["50–79%", (v) => v >= 50 && v < 80],
    ["80–100%", (v) => v >= 80 && v <= 100],
    ["Over 100%", (v) => v > 100],
  ];
  return defs.map(([label, f]) => ({ label, value: values.filter(f).length })).filter((d) => d.value > 0);
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const tableOf = (d: Datum[]) => d.map((x) => [x.label, x.value]);

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-brass">{title}</h2>
      <div className="grid lg:grid-cols-2 gap-5">{children}</div>
    </section>
  );
}

/** Export every chart on the Reports tab — Excel, or a tidy CSV / JSON that Tableau and Power BI load directly. */
function ExportMenu({ sets }: { sets: ExportSet[] }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  async function run(kind: "xlsx" | "csv" | "json") {
    setOpen(false);
    setError(null);
    setBusy(true);
    try {
      if (kind === "xlsx") saveBlob(exportFileName("tsheet-reports", "xlsx"), await orgReportsApi.exportXlsx(sets));
      else saveBlob(exportFileName(`tsheet-reports-${kind}`, "zip"), await orgReportsApi.exportZip(kind, sets));
    } catch {
      setError("Couldn't create the export.");
    } finally {
      setBusy(false);
    }
  }

  const item = "w-full text-left px-3 py-2 hover:bg-paper transition-colors";
  return (
    <div className="flex items-center justify-end gap-3">
      {error && <span className="text-xs text-danger">{error}</span>}
      <div className="relative" ref={box}>
        <button
          onClick={() => setOpen((o) => !o)}
          disabled={busy}
          aria-haspopup="menu"
          aria-expanded={open}
          className="h-9 px-4 rounded-md border border-line bg-surface text-sm font-medium text-ink hover:bg-paper transition-colors disabled:opacity-60"
        >
          {busy ? "Preparing…" : "Export all charts ▾"}
        </button>
        {open && (
          <div role="menu" className="absolute right-0 mt-1 w-80 z-20 rounded-md border border-line bg-surface shadow-lg py-1 text-sm">
            <button role="menuitem" className={item} onClick={() => run("xlsx")}>
              <span className="block font-medium text-ink">Excel workbook (.xlsx)</span>
              <span className="block text-xs text-ink-soft">Formatted sheet and native chart per report, an Overview, and an “All data” sheet</span>
            </button>
            <button role="menuitem" className={item} onClick={() => run("csv")}>
              <span className="block font-medium text-ink">CSV tables for Tableau / Power BI (.zip)</span>
              <span className="block text-xs text-ink-soft">One CSV file per chart, plus an index</span>
            </button>
            <button role="menuitem" className={item} onClick={() => run("json")}>
              <span className="block font-medium text-ink">JSON tables for Power BI / Tableau (.zip)</span>
              <span className="block text-xs text-ink-soft">One JSON file per chart, plus an index</span>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function ReportsTab() {
  const [projects, setProjects] = useState<ProjectOut[] | null>(null);
  const [users, setUsers] = useState<User[] | null>(null);
  const [assignments, setAssignments] = useState<AssignmentOut[] | null>(null);
  const [overview, setOverview] = useState<OrgOverview | null>(null);
  const [util, setUtil] = useState<OrgUtilization | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    Promise.all([projectsApi.list(), usersApi.list(), assignmentsApi.list(), orgReportsApi.overview(12), orgReportsApi.utilization(12)])
      .then(([p, u, a, o, ut]) => {
        setUtil(ut);
        setProjects(p);
        setUsers(u);
        setAssignments(a);
        setOverview(o);
      })
      .catch(() => setError(true));
  }, []);

  const d = useMemo(() => {
    if (!projects || !users || !assignments || !overview || !util) return null;
    const nameOf = new Map(users.map((u) => [u.id, u.full_name]));
    const month = (iso: string) => iso.slice(0, 7);
    return {
      projectStatus: countBy(projects, (p) => cap(p.status)),
      projectsByOrg: countBy(projects, (p) => p.organization_name ?? "No organization"),
      projectHours: projects
        .map((p) => ({ label: p.name, value: p.total_hours }))
        .filter((x) => x.value > 0)
        .sort((a, b) => b.value - a.value)
        .slice(0, 10),
      usersByRole: countBy(users, (u) => roleLabel(u)),
      teamSize: countBy(
        users.filter((u) => u.role === "employee"),
        (u) => (u.manager_id ? nameOf.get(u.manager_id) ?? "Unknown manager" : "No manager")
      ),
      assignByProject: countBy(assignments, (a) => a.project_name),
      assignByRole: countBy(assignments, (a) => a.role_name),
      assignByMonth: countBy(assignments, (a) => month(a.start_date)).sort((a, b) => (a.label < b.label ? -1 : 1)),
      weekly: overview.hours_by_week,
      tsStatus: overview.timesheets_by_status.map((s) => ({ label: cap(s.status), value: s.count })),
      hoursByUser: overview.hours_by_user.map((u) => ({ label: u.name, value: u.hours })),
      utilWeekly: util.weekly,
      utilByPerson: util.by_person
        .map((p) => ({ label: p.name, value: pct(p.logged, p.capacity) }))
        .sort((a, b) => b.value - a.value)
        .slice(0, 15),
      utilBands: bands(util.by_person.map((p) => pct(p.logged, p.capacity))),
      utilByTeam: util.by_manager
        .map((m) => ({ label: `${m.name} (${m.people})`, value: pct(m.logged, m.capacity) }))
        .sort((a, b) => b.value - a.value),
    };
  }, [projects, users, assignments, overview, util]);

  if (error) return <p className="text-sm text-danger">Couldn't load the reports.</p>;
  if (!d) return <p className="text-sm text-ink-soft">Loading…</p>;

  const weekLabels = d.weekly.map((w) => formatShortDate(w.week_start_date));
  const cnt = ["Name", "Count"];

  // The data behind every chart below, in page order — used by the export.
  const set = (
    section: string,
    title: string,
    kind: ExportSet["kind"],
    columns: string[],
    rows: ExportSet["rows"],
    extra: { subtitle?: string; unit?: string } = {}
  ): ExportSet => ({ section, title, kind, columns, rows, ...extra });
  const exportSets: ExportSet[] = [
    set("Projects", "Projects by status", "donut", cnt, tableOf(d.projectStatus)),
    set("Projects", "Projects by organization", "hbar", cnt, tableOf(d.projectsByOrg)),
    set("Projects", "Logged hours by project", "hbar", ["Project", "Hours"], tableOf(d.projectHours), { subtitle: "All time, top 10", unit: "h" }),
    set("Users", "Users by role", "donut", cnt, tableOf(d.usersByRole)),
    set("Users", "Employees per manager", "hbar", ["Manager", "Employees"], tableOf(d.teamSize)),
    set("Project Assignments", "Assignments by project", "hbar", ["Project", "Assignments"], tableOf(d.assignByProject)),
    set("Project Assignments", "Assignments by project role", "hbar", ["Role", "Assignments"], tableOf(d.assignByRole)),
    set("Project Assignments", "Assignments starting per month", "column", ["Month", "Assignments"], tableOf(d.assignByMonth)),
    set("Timesheets", "Weekly hours", "line", ["Week of", "Logged", "Approved"], d.weekly.map((w) => [w.week_start_date, w.hours, w.approved_hours]), {
      subtitle: "Last 12 weeks, all users",
      unit: "h",
    }),
    set("Timesheets", "Timesheets by status", "donut", ["Status", "Timesheets"], tableOf(d.tsStatus)),
    set("Utilization", "Weekly utilization", "line", ["Week of", "Utilization %", "Billable %"], d.utilWeekly.map((w) => [w.week_start_date, pct(w.logged_hours, w.capacity_hours), pct(w.billable_hours, w.capacity_hours)]), {
      subtitle: "Logged hours vs 40h per employee per week",
      unit: "%",
    }),
    set("Utilization", "Utilization by employee", "hbar", ["Employee", "Utilization %"], tableOf(d.utilByPerson), { subtitle: "Last 12 weeks, top 15", unit: "%" }),
    set("Utilization", "Employees by utilization band", "donut", ["Band", "Employees"], tableOf(d.utilBands)),
    set("Utilization", "Utilization by team", "hbar", ["Manager (employees)", "Utilization %"], tableOf(d.utilByTeam), { subtitle: "Last 12 weeks", unit: "%" }),
    set("Timesheets", "Hours by person", "hbar", ["Person", "Hours"], tableOf(d.hoursByUser), { subtitle: "Last 12 weeks, top 10", unit: "h" }),
  ];

  return (
    <div className="space-y-8">
      <ExportMenu sets={exportSets} />
      <Section title="Projects">
        <ChartCard title="Projects by status" columns={cnt} rows={tableOf(d.projectStatus)} empty={d.projectStatus.length === 0}>
          <DonutChart data={d.projectStatus} centerLabel="projects" />
        </ChartCard>
        <ChartCard title="Projects by organization" columns={cnt} rows={tableOf(d.projectsByOrg)} empty={d.projectsByOrg.length === 0}>
          <HBarChart data={d.projectsByOrg} />
        </ChartCard>
        <ChartCard
          title="Logged hours by project"
          subtitle="All time, top 10"
          columns={["Project", "Hours"]}
          rows={tableOf(d.projectHours)}
          empty={d.projectHours.length === 0}
        >
          <HBarChart data={d.projectHours} unit="h" />
        </ChartCard>
      </Section>

      <Section title="Users">
        <ChartCard title="Users by role" columns={cnt} rows={tableOf(d.usersByRole)} empty={d.usersByRole.length === 0}>
          <DonutChart data={d.usersByRole} centerLabel="users" />
        </ChartCard>
        <ChartCard title="Employees per manager" columns={["Manager", "Employees"]} rows={tableOf(d.teamSize)} empty={d.teamSize.length === 0}>
          <HBarChart data={d.teamSize} />
        </ChartCard>
      </Section>

      <Section title="Project Assignments">
        <ChartCard title="Assignments by project" columns={["Project", "Assignments"]} rows={tableOf(d.assignByProject)} empty={d.assignByProject.length === 0}>
          <HBarChart data={d.assignByProject} />
        </ChartCard>
        <ChartCard title="Assignments by project role" columns={["Role", "Assignments"]} rows={tableOf(d.assignByRole)} empty={d.assignByRole.length === 0}>
          <HBarChart data={d.assignByRole} />
        </ChartCard>
        <ChartCard title="Assignments starting per month" columns={["Month", "Assignments"]} rows={tableOf(d.assignByMonth)} empty={d.assignByMonth.length === 0}>
          <ColumnChart data={d.assignByMonth} />
        </ChartCard>
      </Section>

      <Section title="Utilization">
        <ChartCard
          title="Weekly utilization"
          subtitle="Logged hours vs 40h per employee per week"
          columns={["Week of", "Utilization %", "Billable %"]}
          rows={d.utilWeekly.map((w) => [w.week_start_date, pct(w.logged_hours, w.capacity_hours), pct(w.billable_hours, w.capacity_hours)])}
          empty={d.utilWeekly.every((w) => w.capacity_hours === 0)}
        >
          <LineChart
            labels={d.utilWeekly.map((w) => formatShortDate(w.week_start_date))}
            unit="%"
            series={[
              { name: "Utilization", color: SERIES[0], values: d.utilWeekly.map((w) => pct(w.logged_hours, w.capacity_hours)) },
              { name: "Billable", color: SERIES[2], values: d.utilWeekly.map((w) => pct(w.billable_hours, w.capacity_hours)) },
            ]}
          />
        </ChartCard>
        <ChartCard
          title="Overtime hours per week"
          subtitle="Hours logged on overtime rows, all employees"
          columns={["Week of", "Overtime hours"]}
          rows={d.utilWeekly.map((w) => [w.week_start_date, w.overtime_hours ?? 0])}
          empty={d.utilWeekly.every((w) => (w.overtime_hours ?? 0) === 0)}
        >
          <LineChart
            labels={d.utilWeekly.map((w) => formatShortDate(w.week_start_date))}
            unit="h"
            series={[{ name: "Overtime", color: SERIES[1], values: d.utilWeekly.map((w) => w.overtime_hours ?? 0) }]}
          />
        </ChartCard>
        <ChartCard
          title="Employees by utilization band"
          subtitle="Last 12 weeks"
          columns={["Band", "Employees"]}
          rows={tableOf(d.utilBands)}
          empty={d.utilBands.length === 0}
        >
          <DonutChart data={d.utilBands} centerLabel="employees" />
        </ChartCard>
        <ChartCard
          title="Utilization by employee"
          subtitle="Last 12 weeks, top 15"
          columns={["Employee", "Utilization %"]}
          rows={tableOf(d.utilByPerson)}
          empty={d.utilByPerson.length === 0}
        >
          <HBarChart data={d.utilByPerson} unit="%" />
        </ChartCard>
        <ChartCard
          title="Utilization by team"
          subtitle="Last 12 weeks · manager (employees)"
          columns={["Manager (employees)", "Utilization %"]}
          rows={tableOf(d.utilByTeam)}
          empty={d.utilByTeam.length === 0}
        >
          <HBarChart data={d.utilByTeam} unit="%" />
        </ChartCard>
      </Section>

      <section className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-brass">Project utilization</h2>
        <ProjectUtilizationView embedded />
      </section>

      <Section title="Timesheets">
        <ChartCard
          title="Weekly hours"
          subtitle="Last 12 weeks, all users"
          columns={["Week of", "Logged", "Approved"]}
          rows={d.weekly.map((w) => [w.week_start_date, w.hours, w.approved_hours])}
          empty={d.weekly.length === 0}
        >
          <LineChart
            labels={weekLabels}
            unit="h"
            series={[
              { name: "Logged", color: SERIES[0], values: d.weekly.map((w) => w.hours) },
              { name: "Approved", color: SERIES[1], values: d.weekly.map((w) => w.approved_hours) },
            ]}
          />
        </ChartCard>
        <ChartCard title="Timesheets by status" columns={["Status", "Timesheets"]} rows={tableOf(d.tsStatus)} empty={d.tsStatus.length === 0}>
          <DonutChart data={d.tsStatus} centerLabel="timesheets" />
        </ChartCard>
        <ChartCard
          title="Hours by person"
          subtitle="Last 12 weeks, top 10"
          columns={["Person", "Hours"]}
          rows={tableOf(d.hoursByUser)}
          empty={d.hoursByUser.length === 0}
        >
          <HBarChart data={d.hoursByUser} unit="h" color={BRAND} />
        </ChartCard>
      </Section>
    </div>
  );
}

export default function InsightsReportsPage() {
  const [tab, setTab] = useState<Tab>("reports");
  const tabs: { id: Tab; label: string }[] = [
    { id: "reports", label: "Reports" },
    { id: "insights", label: "Advanced Insights" },
  ];
  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div className="flex gap-1 border-b border-line" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`px-4 py-2.5 text-sm font-medium -mb-px border-b-2 transition-colors ${
              tab === t.id ? "border-brass text-ink" : "border-transparent text-ink-soft hover:text-ink"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "reports" ? <ReportsTab /> : <AdvancedInsightsTab />}
    </div>
  );
}
