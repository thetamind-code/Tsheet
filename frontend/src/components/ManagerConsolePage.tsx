import { useEffect, useState } from "react";
import { Panel, ClockIcon, CalendarIcon, CheckCircleIcon, ShieldIcon, FolderIcon, UsersIcon, ChartIcon, TagIcon, ChevronRightIcon } from "../lib/ui";
import { pageFeature, useFeatures } from "../lib/ui";
import { reportsApi, type TeamSummary } from "../lib/api";
import { formatHours } from "../lib/format";

type Target =
  | "timesheets" | "leave-calendar" | "approvals" | "approval-delegation" | "hierarchy"
  | "projects" | "tasks" | "team-assignments" | "project-roles" | "bill-codes" | "budget" | "utilization" | "billing" | "invoices" | "reports";

interface Card { id: Target; label: string; description: string; icon: typeof UsersIcon }
interface Section { title: string; subtitle: string; cards: Card[] }

// Same sections, names and order as the manager sidebar.
const SECTIONS: Section[] = [
  {
    title: "My time",
    subtitle: "Your own hours and leave.",
    cards: [
      { id: "timesheets", label: "My Timesheet", description: "Log your hours for the week and submit them for approval.", icon: ClockIcon },
      { id: "leave-calendar", label: "Leave Calendar", description: "See your team's leave and holidays, and request your own.", icon: CalendarIcon },
    ],
  },
  {
    title: "Team",
    subtitle: "Your people and their approvals.",
    cards: [
      { id: "approvals", label: "Approvals", description: "Review and approve pending timesheet submissions from your team.", icon: CheckCircleIcon },
      { id: "approval-delegation", label: "Approval Delegation", description: "Hand approvals to another manager while you are away.", icon: ShieldIcon },
      { id: "hierarchy", label: "User Hierarchy", description: "See the organization → manager → project → employee chain.", icon: UsersIcon },
    ],
  },
  {
    title: "Project & Work",
    subtitle: "Projects, bill codes, positions, assignments and tasks.",
    cards: [
      { id: "projects", label: "Project Setup", description: "View the projects you lead and their status.", icon: FolderIcon },
      { id: "bill-codes", label: "Project Bill Codes", description: "Create the bill codes for your projects. Only you can see the codes you create.", icon: ClockIcon },
      { id: "project-roles", label: "Project Position", description: "Define positions (project roles) and the access level each one carries, one by one or by bulk import.", icon: UsersIcon },
      { id: "team-assignments", label: "Project Assignment", description: "Assign your team to projects by role and dates.", icon: UsersIcon },
      { id: "tasks", label: "Tasks", description: "Break projects into tasks with owners and due dates, on a list, timeline or board.", icon: CheckCircleIcon },
    ],
  },
  {
    title: "Money & reports",
    subtitle: "Budgets, billing and reporting.",
    cards: [
      { id: "budget", label: "Budget vs Actual", description: "Compare each project's budget with the time logged and billed.", icon: ChartIcon },
      { id: "utilization", label: "Utilization", description: "See how your team's time is used across projects.", icon: ChartIcon },
      { id: "billing", label: "Billing", description: "Review billable hours by project and period.", icon: TagIcon },
      { id: "invoices", label: "Invoices", description: "View and track invoices raised for project work.", icon: TagIcon },
      { id: "reports", label: "Reports", description: "Hours by project, week and person for your team.", icon: ChartIcon },
    ],
  },
];

export default function ManagerConsolePage({ userName, onNavigate }: { userName?: string; onNavigate: (page: Target) => void }) {
  const [summary, setSummary] = useState<TeamSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const featureOn = useFeatures();

  useEffect(() => {
    reportsApi.teamSummary().then(setSummary).catch(() => setError("Couldn't load your team's numbers."));
  }, []);

  const stats = summary
    ? [
        { label: "Pending Approval", value: String(summary.pending), sub: "waiting for you", color: "text-warning" },
        { label: "Approved This Week", value: String(summary.approved), sub: "timesheets", color: "text-success" },
        { label: "Rejected", value: String(summary.rejected), sub: "sent back", color: "text-danger" },
        { label: "Team Hours", value: formatHours(summary.team_hours), sub: "hrs this week", color: "text-brass" },
      ]
    : [];

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-ink">Welcome{userName ? `, ${userName}` : ""}</h2>
        <p className="text-sm text-ink-soft mt-0.5">Everything you need to run your team's time, in one place.</p>
      </div>

      {error && <div className="text-sm text-danger">{error}</div>}

      {summary && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {stats.map((s) => (
            <div key={s.label} className="bg-surface border border-line rounded-lg p-5">
              <p className="text-xs font-medium text-ink-soft mb-1.5">{s.label}</p>
              <p className={`text-2xl font-semibold font-mono tabular-nums ${s.color}`}>{s.value}</p>
              <p className="text-[11px] text-ink-faint mt-1">{s.sub}</p>
            </div>
          ))}
        </div>
      )}

      {SECTIONS.map((section) => {
        const cards = section.cards.filter((c) => featureOn(pageFeature(c.id, false)));
        if (cards.length === 0) return null;
        return (
          <Panel key={section.title} title={section.title} subtitle={section.subtitle}>
            <div className="grid sm:grid-cols-2 gap-px bg-line">
              {cards.map(({ id, label, description, icon: Icon }) => (
                <button
                  key={id}
                  onClick={() => onNavigate(id)}
                  className="group flex items-start gap-3 bg-surface hover:bg-paper transition-colors p-5 text-left"
                >
                  <span className="flex items-center justify-center w-9 h-9 rounded-md bg-primary-soft text-primary flex-shrink-0">
                    <Icon size={17} />
                  </span>
                  <span className="flex-1 min-w-0">
                    <span className="flex items-center gap-1.5">
                      <span className="text-sm font-semibold text-ink">{label}</span>
                      <ChevronRightIcon size={14} />
                    </span>
                    <span className="block text-xs text-ink-soft mt-0.5 leading-relaxed">{description}</span>
                  </span>
                </button>
              ))}
              {/* odd card count leaves one cell empty: fill it white like the cards, not the divider grey */}
              {cards.length % 2 === 1 && <div aria-hidden className="hidden sm:block bg-surface" />}
            </div>
          </Panel>
        );
      })}
    </div>
  );
}
