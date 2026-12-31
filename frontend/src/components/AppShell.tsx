import { useEffect, useState } from "react";
import {
  HomeIcon,
  ClockIcon,
  CalendarIcon,
  FolderIcon,
  ChartIcon,
  UsersIcon,
  CheckCircleIcon,
  LogoutIcon,
  BellIcon,
  MenuIcon,
  ShieldIcon,
  TagIcon,
  Avatar,
} from "../lib/ui";
import { Logo } from "../lib/branding";
import { notificationsApi, type NotificationOut } from "../lib/api";
import { formatDateTime } from "../lib/dates";
import { pageFeature, useFeatures } from "../lib/ui";
import ChatWidget from "./ChatWidget";
import { TourLauncher } from "./ProductTour";
import TourPicker from "./TourPicker";
import { TourReplayButton } from "./TourPreferenceSwitch";
import type { TourRole } from "../lib/api";

type Page =
  | "dashboard"
  | "timesheets"
  | "leave-calendar"
  | "projects"
  | "reports"
  | "settings"
  | "team-timesheets"
  | "approvals"
  | "pricing"
  | "feature-management"
  | "bill-codes"
  | "notification-settings"
  | "assign-role"
  | "project-assignment"
  | "project-roles"
  | "my-assignments"
  | "team-assignments"
  | "approval-delegation"
  | "billing"
  | "invoices"
  | "connectors"
  | "tasks"
  | "budget"
  | "utilization"
  | "hierarchy"
  | "organizations"
  | "activation-codes"
  | "user-sessions"
  | "branding"
  | "holidays"
  | "documents"
  | "product-tour"
  | "homepage-gallery"
  | "product-settings"
  | "trial-requests";

interface AppShellProps {
  role: "employee" | "manager";
  /** Gates the four superuser-only nav items — Pricing, Assign Role,
   * Project Assignment, and Activation Codes — and hides "My Timesheet"
   * for superuser accounts. Purely cosmetic: every route and API call it
   * leads to is re-checked server-side. */
  isSuperuser?: boolean;
  /** Any admin-role account (superuser included). Admins get the Admin Console
   * and Timesheet Setup; only a superuser also sees Product Management. */
  isAdmin?: boolean;
  /** Org-level license status, only meaningful when `isSuperuser` is true.
   * `false` or `null` (not known yet / not applicable) limits a
   * superuser's nav to just "Admin Console" and "Activation Codes" until
   * a valid activation code has been registered — see App.tsx, which
   * fetches this once per superuser session. Ignored for non-superuser
   * accounts. */
  licenseActive?: boolean | null;
  /** Signed-in user id (keys the chat widget's per-session history). */
  userId?: string;
  /** An employee named as a project approver: adds the Approvals menu item. */
  isApprover?: boolean;
  currentPage: Page;
  onNavigate: (page: Page) => void;
  onLogout: () => void;
  children: React.ReactNode;
  userName?: string;
}

const employeeNav = [
  { id: "dashboard", label: "Dashboard", icon: HomeIcon },
  { id: "timesheets", label: "My Timesheets", icon: ClockIcon },
  { id: "leave-calendar", label: "Leave Calendar", icon: CalendarIcon },
  { id: "tasks", label: "My Tasks", icon: CheckCircleIcon },
  { id: "projects", label: "Projects", icon: FolderIcon },
  { id: "my-assignments", label: "Project Assignment", icon: UsersIcon },
  { id: "reports", label: "Reports", icon: ChartIcon },
];

const managerNav = [
  { id: "dashboard", label: "Dashboard", icon: HomeIcon },
  { id: "timesheets", label: "My Timesheet", icon: ClockIcon },
  { id: "leave-calendar", label: "Leave Calendar", icon: CalendarIcon },
  { id: "approvals", label: "Approvals", icon: CheckCircleIcon },
  { id: "approval-delegation", label: "Approval Delegation", icon: ShieldIcon },
  { id: "projects", label: "Project Setup", icon: FolderIcon },
  { id: "tasks", label: "Tasks", icon: CheckCircleIcon },
  { id: "team-assignments", label: "Project Assignment", icon: UsersIcon },
  { id: "hierarchy", label: "User Hierarchy", icon: UsersIcon },
  { id: "budget", label: "Budget vs Actual", icon: ChartIcon },
  { id: "utilization", label: "Utilization", icon: ChartIcon },
  { id: "billing", label: "Billing", icon: TagIcon },
  { id: "invoices", label: "Invoices", icon: TagIcon },
  { id: "reports", label: "Reports", icon: ChartIcon },
  { id: "project-roles", label: "Project Position", icon: UsersIcon },
  { id: "bill-codes", label: "Project Bill Codes", icon: ClockIcon },
];

type NavEntry = { id: string; label: string; icon: React.ComponentType<{ size?: number; className?: string }> };
type NavGroup = { heading?: string; items: NavEntry[] };

// Superuser sidebar, in sections. Names here are the superuser-facing labels
// (regular managers/employees keep the standard ones above).
// A small gear for the Product Settings menu (the shared icon set has none).
function GearIcon({ size = 20, className }: { size?: number; className?: string }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z" />
    </svg>
  );
}

const SU = {
  console: { id: "dashboard", label: "Admin Console", icon: ShieldIcon },
  approvals: { id: "approvals", label: "Approvals", icon: CheckCircleIcon },
  insights: { id: "reports", label: "AI powered Insights", icon: ChartIcon },
  license: { id: "pricing", label: "Buy License", icon: TagIcon },
  activation: { id: "activation-codes", label: "Product and User Activation", icon: ShieldIcon },
  tour: { id: "product-tour", label: "Product Tour", icon: CheckCircleIcon },
  settings: { id: "product-settings", label: "Product Settings", icon: GearIcon },
  trials: { id: "trial-requests", label: "Trial Requests", icon: UsersIcon },
  gallery: { id: "homepage-gallery", label: "Home Page Gallery", icon: FolderIcon },
  sessions: { id: "user-sessions", label: "User Session Management", icon: ShieldIcon },
  features: { id: "feature-management", label: "Feature Management", icon: CheckCircleIcon },
  branding: { id: "branding", label: "Branding", icon: TagIcon },
  holidays: { id: "holidays", label: "Org Settings", icon: CalendarIcon },
  documents: { id: "documents", label: "AI powered Search", icon: FolderIcon },
  organizations: { id: "organizations", label: "Organizations", icon: UsersIcon },
  userRole: { id: "assign-role", label: "User & Access Setup", icon: UsersIcon },
  projectSetup: { id: "projects", label: "Project Setup", icon: FolderIcon },
  projectRoles: { id: "project-roles", label: "Project Position", icon: UsersIcon },
  billCodes: { id: "bill-codes", label: "Project Bill Codes", icon: ClockIcon },
  notifications: { id: "notification-settings", label: "Notifications", icon: BellIcon },
  billing: { id: "billing", label: "Billing", icon: TagIcon },
  invoices: { id: "invoices", label: "Invoices", icon: TagIcon },
  connectors: { id: "connectors", label: "Connectors", icon: TagIcon },
  tasks: { id: "tasks", label: "Tasks", icon: CheckCircleIcon },
  budget: { id: "budget", label: "Budget vs Actual", icon: ChartIcon },
  leaveCalendar: { id: "leave-calendar", label: "Leave Calendar", icon: CalendarIcon },
  utilization: { id: "utilization", label: "Utilization", icon: ChartIcon },
  hierarchy: { id: "hierarchy", label: "User Hierarchy", icon: UsersIcon },
  assignment: { id: "project-assignment", label: "Project Assignment", icon: FolderIcon },
} satisfies Record<string, NavEntry>;

// Locked state (no active license): only what is needed to buy/activate one.
const productManagement: NavGroup = { heading: "Product Management", items: [SU.organizations, SU.license, SU.activation, SU.trials, SU.features, SU.branding, SU.holidays] };

// Admin and superuser menus share one layout: People, Projects & work, Money,
// Insights, Org setup. The superuser swaps License & Seats for the product
// controls and gets Organizations / Feature Management / Branding.
const ADMIN_LICENSE: NavEntry = { id: "activation-codes", label: "License & Seats", icon: ShieldIcon };
const ADMIN_BUY: NavEntry = { id: "pricing", label: "Buy License", icon: TagIcon };

function buildGroups(superuser: boolean): NavGroup[] {
  // Org setup (and, for the superuser, Product Management) sit right under the Admin Console.
  const groups: NavGroup[] = [
    { items: [SU.console] },
    { heading: "Org setup", items: [SU.holidays, SU.connectors, SU.notifications, ...(superuser ? [] : [SU.organizations])] },
  ];
  if (superuser) {
    groups.push({ heading: "Product Management", items: [SU.organizations, SU.activation, SU.trials, SU.sessions, SU.features, SU.branding, SU.settings, SU.gallery, SU.tour] });
  }
  groups.push(
    { heading: "People", items: superuser
        ? [SU.userRole, SU.hierarchy, SU.approvals]
        : [SU.userRole, SU.hierarchy, ADMIN_LICENSE, SU.approvals] },
    { heading: "Project & Work", items: [SU.projectSetup, SU.billCodes, SU.projectRoles, SU.assignment, SU.tasks] },
    { heading: "Financials", items: [SU.billing, SU.invoices, SU.budget, superuser ? SU.license : ADMIN_BUY] },
    { heading: "Insights", items: [SU.insights, SU.utilization, SU.leaveCalendar, SU.documents] },
  );
  return groups;
}
/** Sidebar items each role can point a tour step at (for the superuser's Product Tour builder). */
export function tourTargets(): Record<TourRole, { id: string; label: string }[]> {
  const flat = (groups: NavGroup[]) => {
    const seen = new Set<string>();
    return groups.flatMap((g) => g.items).filter((i) => !seen.has(i.id) && seen.add(i.id)).map(({ id, label }) => ({ id, label }));
  };
  return { admin: flat(adminGroups), manager: flat(managerGroups), employee: flat([{ items: employeeNav as NavEntry[] }]) };
}

const superuserGroups: NavGroup[] = buildGroups(true);
const adminGroups: NavGroup[] = buildGroups(false);

const managerGroups: NavGroup[] = [
  { heading: "My time", items: managerNav.slice(0, 3) },
  { heading: "Team", items: [managerNav[3], managerNav[4], managerNav[8]] },
  { heading: "Project & Work", items: [managerNav[5], managerNav[15], managerNav[14], managerNav[7], managerNav[6]] },
  { heading: "Money & reports", items: [managerNav[9], managerNav[10], managerNav[11], managerNav[12], managerNav[13]] },
];

// Until a license is active only these are reachable.
const superuserLockedGroups: NavGroup[] = [{ heading: "All", items: [SU.console] }, productManagement];
// A plain admin has no Product Management, so just the Console until the superuser activates.
const adminLockedGroups: NavGroup[] = [{ heading: "All", items: [SU.console, ADMIN_BUY, ADMIN_LICENSE] }];

// Page-header titles when a superuser is signed in.
const superuserTitle: Partial<Record<Page, string>> = {
  dashboard: "Admin Console",
  reports: "AI powered Insights",
  pricing: "Buy License",
  "activation-codes": "Product and User Activation",
  "assign-role": "User & Access Setup",
  projects: "Project Setup",
  "project-roles": "Project Position",
  "bill-codes": "Project Bill Codes",
};

const pageTitle: Record<Page, string> = {
  dashboard: "Dashboard",
  timesheets: "My Timesheet",
  projects: "Projects",
  reports: "Reports",
  settings: "Settings",
  "team-timesheets": "Team Timesheets",
  approvals: "Approvals",
  pricing: "Buy License",
  "feature-management": "Feature Management",
  "bill-codes": "Bill Codes",
  "notification-settings": "Notification Settings",
  "assign-role": "Assign Role",
  "project-assignment": "Project Assignment",
  "project-roles": "Project Position",
  "leave-calendar": "Leave Calendar",
  "my-assignments": "Project Assignment",
  "team-assignments": "Project Assignment",
  "approval-delegation": "Approval Delegation",
  billing: "Billing",
  invoices: "Invoices",
  connectors: "Connectors",
  tasks: "Tasks",
  budget: "Budget vs Actual",
  utilization: "Project Utilization",
  hierarchy: "User Hierarchy",
  organizations: "Organizations",
  "activation-codes": "License & Seats",
  "user-sessions": "User Session Management",
  branding: "Branding",
  holidays: "Org Settings",
  documents: "AI powered Search",
  "product-tour": "Product Tour",
  "homepage-gallery": "Home Page Gallery",
  "product-settings": "Product Settings",
  "trial-requests": "Trial Requests",
};


export default function AppShell({
  role,
  isSuperuser = false,
  isAdmin = false,
  licenseActive = null,
  isApprover = false,
  userId,
  currentPage,
  onNavigate,
  onLogout,
  children,
  userName,
}: AppShellProps) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [showNotifications, setShowNotifications] = useState(false);
  const [notifs, setNotifs] = useState<NotificationOut[]>([]);
  const baseNav = role === "manager" ? managerNav : employeeNav;
  // Superuser accounts get the four superuser-only pages appended, and
  // lose "My Timesheet" — a superuser manages the system, they don't log
  // hours of their own here. "Dashboard" is also relabeled: for a
  // superuser it isn't a team-approvals view (they don't run a team) —
  // it's the admin control-center (see AdminConsolePage), so the nav item
  // and icon reflect that instead of reusing the regular "Dashboard" home
  // icon a manager/employee sees.
  // Until the org has an active license (an activation code registered),
  // a superuser's nav is limited to just "Admin Console", "Pricing" and
  // "Activation Codes" — every other feature, including ones a real
  // manager also sees (Projects/Reports/Team Timesheets/Approvals), stays
  // hidden until a valid code activates them. Pricing has to be reachable
  // in the locked state too — it's how a superuser buys/activates a
  // license in the first place. `licenseActive` is `null` while the
  // status is still loading, and that's treated as "not yet active" so
  // the full menu never flashes on screen first.
  const navGroups: NavGroup[] = isSuperuser
    ? licenseActive
      ? superuserGroups
      : superuserLockedGroups
    : isAdmin
    ? licenseActive
      ? adminGroups
      : adminLockedGroups
    : role === "manager"
    ? managerGroups
    : [{ items: (isApprover ? [...employeeNav.slice(0, 3), { id: "approvals", label: "Approvals", icon: CheckCircleIcon }, ...employeeNav.slice(3)] : employeeNav) as NavEntry[] }];
  // Hide the menu items whose module is switched off for this organization.
  const featureOn = useFeatures();
  const visibleGroups = navGroups
    .map((g) => ({ ...g, items: g.items.filter((i) => featureOn(pageFeature(i.id, isAdmin))) }))
    .filter((g) => g.items.length > 0);
  const name = userName ?? (role === "manager" ? "Manager" : "Employee");
  const unreadCount = notifs.filter((n) => !n.is_read).length;

  useEffect(() => {
    notificationsApi
      .list()
      .then(setNotifs)
      .catch(() => setNotifs([]));
  }, []);

  function handleMarkAllRead() {
    notificationsApi
      .markAllRead()
      .then(() => setNotifs((prev) => prev.map((n) => ({ ...n, is_read: true }))))
      .catch(() => {});
  }

  return (
    <div className="flex h-screen bg-paper overflow-hidden">
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-black/40 z-20 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed lg:static inset-y-0 left-0 z-30 flex flex-col bg-sidebar text-sidebar-fg transition-transform duration-200 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        }`}
        style={{ width: "var(--sidebar-width)" }}
      >
        <div className="flex items-center gap-2.5 px-5 h-[60px] border-b border-sidebar-line flex-shrink-0">
          <Logo height={38} chip={false} />
          {isAdmin ? (
            <span className="ml-auto text-[10px] font-semibold bg-sidebar-active text-brass px-1.5 py-0.5 rounded-sm">
              {isSuperuser ? "SUPERUSER" : "ADMIN"}
            </span>
          ) : (
            role === "manager" && (
              <span className="ml-auto text-[10px] font-semibold bg-sidebar-active text-brass px-1.5 py-0.5 rounded-sm">
                MGR
              </span>
            )
          )}
        </div>

        <nav className="flex-1 px-3 py-4 space-y-0.5 overflow-y-auto">
          {visibleGroups.map((group, gi) => (
            <div key={group.heading ?? gi} className={gi > 0 ? "pt-4" : ""}>
              {group.heading && (
                <p className="px-3 pb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-brass border-b border-brass mb-1.5">
                  {group.heading}
                </p>
              )}
              <div className="space-y-0.5">
                {group.items.map(({ id, label, icon: Icon }) => {
                  const active = currentPage === id;
                  return (
                    <button
                      key={id}
                      data-tour={id}
                      onClick={() => {
                        onNavigate(id as Page);
                        setSidebarOpen(false);
                      }}
                      className={`relative w-full flex items-center gap-3 px-3 py-2.5 rounded-md text-[13.3px] font-medium text-left leading-tight transition-colors ${
                        active
                          ? "bg-sidebar-active text-sidebar-fg"
                          : "text-sidebar-fg-muted hover:bg-sidebar-active/60 hover:text-sidebar-fg"
                      }`}
                    >
                      {active && <span className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-brass" />}
                      <Icon size={16} className={`flex-shrink-0 ${active ? "text-brass" : ""}`} />
                      {label}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-sidebar-line p-3">
          <button
            onClick={() => {
              onNavigate("settings");
              setSidebarOpen(false);
            }}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-md hover:bg-sidebar-active/60 transition-colors"
          >
            <Avatar name={name} size={30} />
            <div className="flex-1 min-w-0 text-left">
              <p className="text-xs font-semibold text-sidebar-fg truncate">{name}</p>
              <p className="text-[11px] text-sidebar-fg-muted truncate capitalize">
                {isSuperuser ? "Superuser" : isAdmin ? "Admin" : role}
              </p>
            </div>
          </button>
          <button
            onClick={onLogout}
            className="w-full flex items-center gap-3 px-3 py-2 rounded-md text-sidebar-fg-muted hover:text-white hover:bg-danger/80 transition-colors text-xs font-medium mt-1"
          >
            <LogoutIcon />
            Sign out
          </button>
        </div>
      </aside>

      {/* Main content area */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <header className="flex items-center gap-4 bg-surface border-b border-line px-4 lg:px-6 h-[60px] flex-shrink-0">
          <button
            className="lg:hidden p-2 rounded-md hover:bg-paper text-ink-soft"
            onClick={() => setSidebarOpen(true)}
          >
            <MenuIcon />
          </button>
          <div className="flex-1 min-w-0">
            <h1 className="text-base font-semibold text-ink truncate">
              {(isAdmin && superuserTitle[currentPage]) || (role === "employee" && currentPage === "tasks" ? "My Tasks" : pageTitle[currentPage])}
            </h1>
            <p className="text-[11px] text-ink-soft hidden sm:block">
              {new Date().toLocaleDateString(undefined, { month: "long", year: "numeric" })}
            </p>
          </div>

          <TourReplayButton hidden={isSuperuser || !userId} />

          <div className="relative">
            <button
              onClick={() => setShowNotifications(!showNotifications)}
              className="relative p-2 rounded-md hover:bg-paper text-ink-soft transition-colors"
            >
              <BellIcon />
              {unreadCount > 0 && (
                <span className="absolute top-1 right-1 w-4 h-4 bg-danger text-white text-[9px] font-bold rounded-full flex items-center justify-center">
                  {unreadCount}
                </span>
              )}
            </button>
            {showNotifications && (
              <div className="absolute right-0 top-12 w-80 bg-surface-raised border border-line rounded-lg shadow-lg z-50 overflow-hidden animate-fade-in">
                <div className="flex items-center justify-between px-4 py-3 border-b border-line">
                  <span className="text-sm font-semibold text-ink">Notifications</span>
                  <button
                    onClick={handleMarkAllRead}
                    className="text-xs text-primary font-medium hover:underline"
                  >
                    Mark all read
                  </button>
                </div>
                {notifs.length === 0 && (
                  <div className="px-4 py-6 text-center">
                    <p className="text-xs text-ink-soft">You're all caught up.</p>
                  </div>
                )}
                {notifs.map((n) => (
                  <div
                    key={n.id}
                    className={`px-4 py-3 border-b border-line last:border-0 ${
                      !n.is_read ? "bg-primary-soft/50" : ""
                    }`}
                  >
                    <p className="text-xs text-ink leading-relaxed">{n.message}</p>
                    <p className="text-[11px] text-ink-soft mt-1">{formatDateTime(n.created_at)}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-4 lg:p-6">{children}</main>
      </div>
      {/* Product tour: starts after a fresh sign-in (see markTourPending in App.tsx). Not for the superuser, who builds it. */}
      {userId && !isSuperuser && <TourLauncher userId={userId} page={currentPage} go={(p) => onNavigate(p as Page)} />}
      {isSuperuser && <TourPicker currentPage={currentPage} onNavigate={(p) => onNavigate(p as Page)} />}
      {/* Document assistant: managers and admins only (admins once the license is active). */}
      {userId && (isAdmin ? licenseActive === true : role === "manager") && <ChatWidget userId={userId} isSuperuser={isSuperuser} />}
    </div>
  );
}
