import { useEffect, useState } from "react";
import LeaveRequestsPanel from "./LeaveRequestsPanel";
import { StatusBadge, Avatar, SearchInput, FilterTabs, Panel } from "../lib/ui";
import { type ApprovalInfo } from "../lib/approvalApi";
import { ApiError, reportsApi, timesheetsApi, type TeamSummary, type TimesheetOut } from "../lib/api";
import { formatWeekRange, formatShortDate, toISODate } from "../lib/dates";
import { timesheetStatusLabel, formatHours } from "../lib/format";

const TS_FILTERS = ["All", "Pending", "Approved"];
const TS_STATUS: Record<string, string> = { Pending: "submitted", Approved: "approved" };

interface ManagerDashboardProps {
  managerId: string;
  onReview: (timesheetId: string) => void;
  /** Opens the manager's own timesheet page. */
  onOpenMyTimesheet?: (weekStart: string) => void;
}

const FILTERS = ["All", "Pending", "Overdue", "Approved", "Rejected"];
const PAGE_SIZE = 10;

export default function ManagerDashboard({ onReview, onOpenMyTimesheet }: ManagerDashboardProps) {
  const [filter, setFilter] = useState("Pending");
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [timesheets, setTimesheets] = useState<TimesheetOut[] | null>(null);
  const [summary, setSummary] = useState<TeamSummary | null>(null);
  const [mine, setMine] = useState<TimesheetOut[]>([]);
  const [mineFilter, setMineFilter] = useState("All");
  const mineShown = mine.filter((t) => mineFilter === "All" || t.status === TS_STATUS[mineFilter]).slice(0, 5);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [reopeningId, setReopeningId] = useState<string | null>(null);

  function reload() {
    return Promise.all([timesheetsApi.listTeam(), reportsApi.teamSummary(), timesheetsApi.listMine()])
      .then(([ts, s, own]) => {
        setTimesheets(ts);
        setSummary(s);
        setMine([...own].sort((a, b) => (a.week_start_date < b.week_start_date ? 1 : -1)));
      })
      .catch(() => setError("Couldn't load your team's timesheets."));
  }

  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleReopen(ts: TimesheetOut) {
    if (!confirm(`Reopen ${ts.user_name}'s approved timesheet? It goes back to them as a draft to edit and resubmit.`)) return;
    setReopeningId(ts.id);
    setActionError(null);
    try {
      await timesheetsApi.reopen(ts.id);
      await reload();
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "Couldn't reopen that timesheet.");
    } finally {
      setReopeningId(null);
    }
  }

  if (error) {
    return <div className="max-w-5xl mx-auto text-sm text-danger">{error}</div>;
  }
  if (!timesheets || !summary) {
    return <div className="max-w-5xl mx-auto text-sm text-ink-soft">Loading…</div>;
  }

  // Overdue = a draft the employee never submitted, for a week that has already ended.
  const today = toISODate(new Date());
  const isOverdue = (t: TimesheetOut) => t.status === "draft" && t.week_end_date < today;
  const overdueCount = timesheets.filter(isOverdue).length;

  const filtered = timesheets.filter((t) => {
    const label = timesheetStatusLabel(t.status);
    // "All" hides drafts (not submitted yet); overdue drafts stay reachable under the Overdue tab.
    const matchesFilter = filter === "All" ? t.status !== "draft" : (filter === "Overdue" ? isOverdue(t) : label === filter);
    const matchesSearch = (t.user_name ?? "").toLowerCase().includes(search.toLowerCase());
    return matchesFilter && matchesSearch;
  });

  // Pagination: 10 per page, only shown when there is more than one page.
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);
  const pageStart = (currentPage - 1) * PAGE_SIZE;
  const pageRows = filtered.slice(pageStart, pageStart + PAGE_SIZE);

  const summaryCards = [
    { label: "Pending Approval", value: String(summary.pending), accent: "warning" },
    { label: "Approved This Week", value: String(summary.approved), accent: "success" },
    { label: "Rejected", value: String(summary.rejected), accent: "danger" },
    { label: "Team Hours", value: formatHours(summary.team_hours), unit: "hrs", accent: "brass" },
  ];

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <p className="text-sm text-ink-soft">Review and approve your team's timesheets.</p>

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
                      : card.accent === "danger"
                        ? "text-danger"
                        : "text-ink"
              }`}
            >
              {card.value}
              {card.unit && <span className="text-sm font-sans font-medium text-ink-soft ml-1">{card.unit}</span>}
            </p>
          </div>
        ))}
      </div>

      <Panel
        title="Approval Queue"
        right={
          <div className="flex flex-wrap items-center gap-3">
            <SearchInput value={search} onChange={(v) => { setSearch(v); setPage(1); }} placeholder="Search employee..." className="w-56" />
            <FilterTabs options={FILTERS} value={filter} onChange={(v) => { setFilter(v); setPage(1); }} counts={{ Overdue: overdueCount }} />
          </div>
        }
      >
        {actionError && <div className="px-5 py-3 text-sm text-danger bg-danger-bg border-b border-line">{actionError}</div>}
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-line bg-paper">
                {["Employee", "Week", "Total Hours", "Submitted", "Status", "Action"].map((h) => (
                  <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {pageRows.map((ts) => {
                const label = isOverdue(ts) ? "Overdue" : timesheetStatusLabel(ts.status);
                return (
                  <tr key={ts.id} className="border-b border-line last:border-0 hover:bg-paper transition-colors">
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-3">
                        <Avatar name={ts.user_name ?? "?"} size={30} />
                        <div>
                          <span className="text-sm font-medium text-ink">{ts.user_name}</span>
                          {ts.delegated_for && <p className="text-[11px] text-ink-soft">On behalf of {ts.delegated_for}</p>}
                        </div>
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-sm text-ink-soft">
                      {formatWeekRange(ts.week_start_date, ts.week_end_date)}
                    </td>
                    <td className="px-5 py-3.5 text-sm font-semibold text-ink font-mono tabular-nums">
                      {formatHours(ts.total_hours)}h
                    </td>
                    <td className="px-5 py-3.5 text-sm text-ink-soft font-mono tabular-nums">
                      {ts.submitted_at ? formatShortDate(ts.submitted_at) : "—"}
                    </td>
                    <td className="px-5 py-3.5">
                      <StatusBadge status={label} />
                      {(ts as TimesheetOut & ApprovalInfo).awaiting && ts.status === "submitted" && (
                        <p className="text-[11px] text-ink-soft mt-1 max-w-[220px]">Waiting: {(ts as TimesheetOut & ApprovalInfo).awaiting}</p>
                      )}
                    </td>
                    <td className="px-5 py-3.5 whitespace-nowrap">
                      <button
                        onClick={() => onReview(ts.id)}
                        className={`px-3 h-7 rounded-md text-xs font-semibold transition-colors ${
                          label === "Pending" && (ts as TimesheetOut & ApprovalInfo).can_review !== false
                            ? "bg-primary text-primary-foreground hover:bg-primary-hover"
                            : "border border-line text-ink-soft hover:bg-surface"
                        }`}
                      >
                        {label === "Pending" && (ts as TimesheetOut & ApprovalInfo).can_review !== false ? "Review" : "View"}
                      </button>
                      {ts.can_reopen && (
                        <button
                          onClick={() => handleReopen(ts)}
                          disabled={reopeningId === ts.id}
                          className="ml-2 px-3 h-7 rounded-md border border-line text-xs font-semibold text-ink hover:bg-paper transition-colors disabled:opacity-50"
                        >
                          {reopeningId === ts.id ? "Reopening…" : "Reopen"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-5 py-12 text-center">
                    <p className="text-sm text-ink-soft">
                      {filter === "Overdue" ? "No overdue timesheets — everyone is up to date." : "No timesheets match your filter."}
                    </p>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {filtered.length > PAGE_SIZE && (
          <div className="flex items-center justify-between gap-3 px-5 py-3 border-t border-line">
            <span className="text-xs text-ink-soft">
              Showing {pageStart + 1}–{Math.min(pageStart + PAGE_SIZE, filtered.length)} of {filtered.length}
            </span>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setPage(currentPage - 1)}
                disabled={currentPage === 1}
                className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-paper disabled:opacity-40"
              >
                Previous
              </button>
              {Array.from({ length: pageCount }, (_, i) => i + 1).map((n) => (
                <button
                  key={n}
                  onClick={() => setPage(n)}
                  aria-current={n === currentPage ? "page" : undefined}
                  className={`h-8 min-w-8 px-2 rounded-md text-xs font-medium ${
                    n === currentPage ? "bg-primary text-primary-foreground" : "border border-line text-ink-soft hover:bg-paper"
                  }`}
                >
                  {n}
                </button>
              ))}
              <button
                onClick={() => setPage(currentPage + 1)}
                disabled={currentPage === pageCount}
                className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-paper disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </Panel>

      <LeaveRequestsPanel />

      <Panel title="My Recent Timesheets" right={<FilterTabs options={TS_FILTERS} value={mineFilter} onChange={setMineFilter} />}>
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
              {mineShown.map((ts) => (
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
                      onClick={() => onOpenMyTimesheet?.(ts.week_start_date)}
                      className="text-xs font-medium text-primary hover:underline"
                    >
                      {ts.status === "draft" ? "Edit" : "View"}
                    </button>
                  </td>
                </tr>
              ))}
              {mineShown.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-5 py-12 text-center">
                    <p className="text-sm text-ink-soft">{mineFilter === "All" ? "No timesheets yet." : `No ${mineFilter.toLowerCase()} timesheets.`}</p>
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
