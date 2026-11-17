import { useEffect, useState } from "react";
import { Panel, BellIcon, UsersIcon, FolderIcon, ChartIcon, CheckCircleIcon, ClockIcon, ChevronRightIcon, TagIcon, ShieldIcon, CalendarIcon } from "../lib/ui";
import { usersApi, projectsApi, organizationsApi, billCodesApi, type User, type ProjectOut } from "../lib/api";
import { pageFeature, useFeatures } from "../lib/ui";

// Cards mirror the sidebar: same sections, names and order. Superuser-only
// cards (product controls) and admin-only cards (License & Seats) are flagged.
type NavTarget =
  | "approvals" | "reports" | "hierarchy" | "organizations" | "assign-role" | "project-roles"
  | "projects" | "bill-codes" | "notification-settings" | "project-assignment" | "connectors"
  | "tasks" | "budget" | "leave-calendar" | "utilization" | "billing" | "invoices"
  | "documents" | "holidays" | "pricing" | "activation-codes" | "feature-management" | "branding";

interface AdminConsolePageProps {
  userName?: string;
  onNavigate: (page: NavTarget) => void;
  /** Org-level license status. While falsy (including `null`/unknown) every
   * card stays locked until a superuser has registered an activation code. */
  licenseActive?: boolean | null;
  /** Superusers are pointed at Product Management in the sidebar while locked. */
  isSuperuser?: boolean;
}

interface ConsoleCard {
  id: NavTarget;
  label: string;
  description: string;
  icon: typeof UsersIcon;
  only?: "superuser" | "admin";
}
interface ConsoleSection { title: string; subtitle: string; cards: ConsoleCard[] }

const SECTIONS: ConsoleSection[] = [
  {
    title: "People",
    subtitle: "Users, access and approvals.",
    cards: [
      { id: "assign-role", label: "User & Access Setup", description: "Create users, assign roles and access levels, and enable or disable accounts.", icon: UsersIcon },
      { id: "hierarchy", label: "User Hierarchy", description: "See the organization → manager → project → employee chain.", icon: UsersIcon },
      { id: "activation-codes", label: "License & Seats", description: "View your license and assign users to free seats.", icon: ShieldIcon, only: "admin" },
      { id: "approvals", label: "Approvals", description: "Review and approve pending timesheet submissions.", icon: CheckCircleIcon },
    ],
  },
  {
    title: "Project & Work",
    subtitle: "Projects, bill codes, positions, assignments and tasks.",
    cards: [
      { id: "projects", label: "Project Setup", description: "Create and manage every project in the org.", icon: FolderIcon },
      { id: "bill-codes", label: "Project Bill Codes", description: "Maintain bill codes (master data) used for project billing.", icon: ClockIcon },
      { id: "project-roles", label: "Project Position", description: "Define positions (project roles) and the access level each one carries.", icon: UsersIcon },
      { id: "project-assignment", label: "Project Assignment", description: "Assign users to projects by role and dates.", icon: FolderIcon },
      { id: "tasks", label: "Tasks", description: "Break projects into tasks and milestones with owners and due dates.", icon: CheckCircleIcon },
    ],
  },
  {
    title: "Financials",
    subtitle: "Billing, invoices, budgets and licenses.",
    cards: [
      { id: "billing", label: "Billing", description: "Review billable hours by project and period.", icon: TagIcon },
      { id: "invoices", label: "Invoices", description: "View and track invoices raised for project work.", icon: TagIcon },
      { id: "budget", label: "Budget vs Actual", description: "Compare each project's budget with the time logged and billed.", icon: ChartIcon },
      { id: "pricing", label: "Buy License", description: "Buy or renew a license and see the purchase history.", icon: TagIcon },
    ],
  },
  {
    title: "Insights",
    subtitle: "Reporting, utilization and search.",
    cards: [
      { id: "reports", label: "AI powered Insights", description: "Org-wide hours and utilization reporting.", icon: ChartIcon },
      { id: "utilization", label: "Utilization", description: "See how people's time is used across projects.", icon: ChartIcon },
      { id: "leave-calendar", label: "Leave Calendar", description: "See team leave and public holidays.", icon: CalendarIcon },
      { id: "documents", label: "AI powered Search", description: "Search the organization's documents.", icon: FolderIcon },
    ],
  },
  {
    title: "Org setup",
    subtitle: "Organization settings and integrations.",
    cards: [
      { id: "holidays", label: "Org Settings", description: "Country, currency and holidays for the organization.", icon: CalendarIcon },
      { id: "connectors", label: "Connectors", description: "Import projects and tasks from files and APIs.", icon: TagIcon },
      { id: "notification-settings", label: "Notifications", description: "Switch notifications on or off and set overdue timesheet and approval reminders.", icon: BellIcon },
      { id: "organizations", label: "Organizations", description: "Add and manage the organizations projects belong to.", icon: UsersIcon, only: "admin" },
    ],
  },
  {
    title: "Product Management",
    subtitle: "Organizations, licenses, features and branding.",
    cards: [
      { id: "organizations", label: "Organizations", description: "Add and manage organizations and their admins.", icon: UsersIcon, only: "superuser" },
      { id: "activation-codes", label: "Product and User Activation", description: "Issue and manage license codes, seats and renewals.", icon: ShieldIcon, only: "superuser" },
      { id: "feature-management", label: "Feature Management", description: "Switch modules on or off per organization.", icon: CheckCircleIcon, only: "superuser" },
      { id: "branding", label: "Branding", description: "Logo and look for the product.", icon: TagIcon, only: "superuser" },
    ],
  },
];

interface Stats {
  totalUsers: number;
  managers: number;
  employees: number;
  activeProjects: number;
  activeOrganizations: number;
  totalOrganizations: number;
  activeBillCodes: number;
  totalBillCodes: number;
}

export default function AdminConsolePage({ userName, onNavigate, licenseActive, isSuperuser = false }: AdminConsolePageProps) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const featureOn = useFeatures();
  const visibleSections = licenseActive
    ? SECTIONS.map((sec) => ({
        ...sec,
        cards: sec.cards.filter(
          (c) => (!c.only || (c.only === "superuser") === isSuperuser) && featureOn(pageFeature(c.id, true)),
        ),
      })).filter((sec) => sec.cards.length > 0)
    : [];

  useEffect(() => {
    if (!licenseActive) return;
    Promise.all([usersApi.list(), projectsApi.list({ status: "active" }), organizationsApi.list(), billCodesApi.list()])
      .then(([users, projects, orgs, codes]: [User[], ProjectOut[], Awaited<ReturnType<typeof organizationsApi.list>>, Awaited<ReturnType<typeof billCodesApi.list>>]) => {
        setStats({
          totalUsers: users.length,
          managers: users.filter((u) => u.role === "manager").length,
          employees: users.filter((u) => u.role === "employee").length,
          activeProjects: projects.length,
          activeOrganizations: orgs.filter((o) => o.is_active).length,
          totalOrganizations: orgs.length,
          activeBillCodes: codes.filter((c) => c.is_active).length,
          totalBillCodes: codes.length,
        });
      })
      .catch(() => setError("Couldn't load organization stats."));
  }, [licenseActive]);

  const statCards = stats
    ? [
        { label: "Total Users", value: String(stats.totalUsers), sub: `${stats.managers} managers · ${stats.employees} employees` },
        { label: "Active Projects", value: String(stats.activeProjects), sub: "currently in progress" },
        { label: "Organizations", value: String(stats.activeOrganizations), sub: `${stats.totalOrganizations} in total` },
        { label: "Bill Codes", value: String(stats.activeBillCodes), sub: `${stats.totalBillCodes} in total` },
      ]
    : [];

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-ink">Welcome{userName ? `, ${userName}` : ""}</h2>
        <p className="text-sm text-ink-soft mt-0.5">
          Everything you need to manage Tsheet for your organization, in one place.
        </p>
      </div>

      {error && <div className="text-sm text-danger">{error}</div>}

      {!licenseActive && (
        <div className="text-sm text-ink bg-primary-soft border border-line rounded-lg px-4 py-3">
          {isSuperuser
            ? "Your organization's license isn't active yet. Use Buy License or Product and User Activation in the sidebar to unlock the rest of Tsheet."
            : "Your organization's license isn't active yet. A Superuser needs to activate it before these features unlock."}
        </div>
      )}

      {stats && licenseActive && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {statCards.map((card) => (
            <div key={card.label} className="bg-surface border border-line rounded-lg p-5">
              <p className="text-xs font-medium text-ink-soft mb-1.5">{card.label}</p>
              <p className="text-2xl font-semibold font-mono tabular-nums text-ink">{card.value}</p>
              <p className="text-[11px] text-ink-faint mt-1">{card.sub}</p>
            </div>
          ))}
        </div>
      )}

      {visibleSections.map((section) => (
        <Panel key={section.title} title={section.title} subtitle={section.subtitle}>
          <div className="grid sm:grid-cols-2 gap-px bg-line">
            {section.cards.map(({ id, label, description, icon: Icon }) => (
              <button
                key={id + label}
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
            {section.cards.length % 2 === 1 && <div aria-hidden className="hidden sm:block bg-surface" />}
          </div>
        </Panel>
      ))}
    </div>
  );
}
