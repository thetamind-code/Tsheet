// Employee "Project Assignment" page — the projects the signed-in employee is
// assigned to, with who manages them and how many hours they've logged
// against the hours their assignment(s) cover (working days x 8h).
import { useEffect, useState } from "react";
import { Panel } from "../lib/ui";
import { assignmentsApi, type MyAssignedProject } from "../lib/api";
import { formatHours } from "../lib/format";

const th = "text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide";

export default function MyAssignmentsPage() {
  const [rows, setRows] = useState<MyAssignedProject[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    assignmentsApi.myProjects().then(setRows).catch(() => setError(true));
  }, []);

  return (
    <div className="max-w-5xl mx-auto">
      <Panel title="Project Assignment" subtitle="Projects you're assigned to. Assigned hours = working days in your assignment × 8h.">
        {error && <div className="px-5 py-8 text-center text-sm text-danger">Couldn't load your assignments.</div>}
        {!rows && !error && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
        {rows && rows.length === 0 && (
          <div className="px-5 py-8 text-center text-sm text-ink-soft">You haven't been assigned to any projects yet.</div>
        )}
        {rows && rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  <th className={th}>Project Name</th>
                  <th className={th}>Client</th>
                  <th className={th}>Manager</th>
                  <th className={th}>Status</th>
                  <th className={th + " text-right"}>Total Hours</th>
                  <th className={th + " text-right"}>Assigned Hours</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.project_id} className="border-b border-line last:border-0 text-sm text-ink">
                    <td className="px-5 py-3.5 font-medium">{r.project_name}</td>
                    <td className="px-5 py-3.5">{r.client_name ?? "—"}</td>
                    <td className="px-5 py-3.5">{r.manager_name ?? "Unassigned"}</td>
                    <td className="px-5 py-3.5 capitalize">{r.status}</td>
                    <td className="px-5 py-3.5 text-right font-mono tabular-nums">{formatHours(r.total_hours)}h</td>
                    <td className="px-5 py-3.5 text-right font-mono tabular-nums">{formatHours(r.assigned_hours)}h</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
