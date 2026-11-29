import { useEffect, useRef, useState } from "react";
import HomePage from "./components/HomePage";
import LoginScreen from "./components/LoginScreen";
import ForgotPasswordScreen from "./components/ForgotPasswordScreen";
import ResetPasswordScreen from "./components/ResetPasswordScreen";
import AppShell, { tourTargets } from "./components/AppShell";
import TourBuilderPage from "./components/TourBuilderPage";
import HomepageGalleryPage from "./components/HomepageGalleryPage";
import ProductSettingsPage from "./components/ProductSettingsPage";
import EmployeeDashboard from "./components/EmployeeDashboard";
import MyTimesheet from "./components/MyTimesheet";
import ProjectUtilizationView from "./components/ProjectUtilizationView";
import LeaveCalendarPage from "./components/leave-calendar/LeaveCalendarPage";
import ManagerDashboard from "./components/ManagerDashboard";
import AdminConsolePage from "./components/AdminConsolePage";
import ManagerConsolePage from "./components/ManagerConsolePage";
import ReviewTimesheet from "./components/ReviewTimesheet";
import ProjectsPage from "./components/ProjectsPage";
import InsightsReportsPage from "./components/InsightsReportsPage";
import ReportsPage from "./components/ReportsPage";
import SettingsPage from "./components/SettingsPage";
import PricingPage from "./components/PricingPage";
import BillCodesPage from "./components/BillCodesPage";
import NotificationSettingsPage from "./components/NotificationSettingsPage";
import FeatureManagementPanel from "./components/FeatureManagementPanel";
import { FeaturesProvider, pageFeature, type FeatureFlags } from "./lib/ui";
import AssignRolePage from "./components/AssignRolePage";
import UserSessionsPage from "./components/UserSessionsPage";
import { useIdleLogout } from "./lib/useIdleLogout";
import OrganizationsPage from "./components/OrganizationsPage";
import HierarchyPage from "./components/HierarchyPage";
import MyAssignmentsPage from "./components/MyAssignmentsPage";
import ProjectAssignmentPage from "./components/ProjectAssignmentPage";
import ApprovalDelegationPage from "./components/ApprovalDelegationPage";
import BillingPage from "./components/BillingPage";
import InvoicesPage from "./components/InvoicesPage";
import ConnectorsPage from "./components/ConnectorsPage";
import TasksPage from "./components/TasksPage";
import BudgetPage from "./components/BudgetPage";
import ActivationCodesPage from "./components/ActivationCodesPage";
import BrandingPage from "./components/BrandingPage";
import OrgSettingsPage from "./components/OrgSettingsPage";
import DocumentsPage from "./components/DocumentsPage";
import ProjectRolesPage from "./components/ProjectRolesPage";
import { SIGNED_OUT_EVENT, authApi, featuresApi, licensingApi, tokenStore, markTourPending, type User } from "./lib/api";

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
  | "team-assignments"
  | "approval-delegation"
  | "billing"
  | "invoices"
  | "connectors"
  | "tasks"
  | "budget"
  | "utilization"
  | "my-assignments"
  | "hierarchy"
  | "organizations"
  | "activation-codes"
  | "user-sessions"
  | "branding"
  | "holidays"
  | "documents"
  | "product-tour"
  | "homepage-gallery"
  | "product-settings";

/** Superuser (who can reach the four superuser-only pages — Pricing,
 * Assign Role, Project Assignment, Activation Codes) requires BOTH the
 * admin role AND the is_superuser flag; re-checked server-side on every
 * call these pages make. */
function isSuperuser(user: User): boolean {
  return user.role === "admin" && user.is_superuser;
}

/** Any admin-role account (the superuser included). Admins get the Admin
 * Console and Timesheet Setup; only the superuser also gets Product
 * Management (Buy License, Product and User Activation, Feature
 * Management). Both are re-checked server-side. */
function isAdmin(user: User): boolean {
  return user.role === "admin";
}

/** The UI has two visual modes; an "admin" account uses the manager view. */
function uiRole(user: User): "employee" | "manager" {
  return user.role === "employee" ? "employee" : "manager";
}

/** Screens reachable before/instead of a signed-in session. "home" is the
 * public marketing page (see HomePage.tsx) and is the default — a visitor
 * lands there first and only reaches the Login screen via "Try for free"
 * or "Log in". */
type AuthView = "home" | "login" | "forgot-password" | "reset-password";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  // A refresh keeps you on the page in the URL (#/app/<page>).
  const [page, setPage] = useState<Page>(() => (/^#\/app\/([a-z0-9-]+)$/.exec(window.location.hash)?.[1] as Page | undefined) ?? "dashboard");
  const [reviewId, setReviewId] = useState<string | null>(null);
  const [invoiceId, setInvoiceId] = useState<string | null>(null);
  // Week to open on My Timesheet (set by "View" on a dashboard row; cleared when leaving the page).
  const [myWeek, setMyWeek] = useState<string | null>(null);
  useEffect(() => {
    if (page !== "timesheets") setMyWeek(null);
  }, [page]);
  const [oauthError, setOauthError] = useState<string | null>(null);
  const [authView, setAuthView] = useState<AuthView>("home");
  const [resetToken, setResetToken] = useState<string | null>(null);

  // Browser back / forward: the current screen lives in the URL hash (#/login, #/forgot-password, #/app/<page>), so
  // each navigation is a history entry. Hash URLs need no server-side routing. Until the first session check
  // finishes the URL is left alone (it may carry an OAuth / password-reset fragment).
  const historyReady = useRef(false);
  const hashFor = (signedIn: boolean) => (signedIn ? `#/app/${page}` : authView === "home" ? "#/" : `#/${authView}`);
  useEffect(() => {
    if (checkingSession) return;
    const target = hashFor(!!user);
    if (window.location.hash === target) { historyReady.current = true; return; }
    if (!historyReady.current) { historyReady.current = true; window.history.replaceState(null, "", target); }
    else window.history.pushState(null, "", target);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [checkingSession, !!user, page, authView]);
  useEffect(() => {
    function onPop() {
      const h = window.location.hash;
      const appMatch = /^#\/app\/([a-z0-9-]+)$/.exec(h);
      if (user) {
        if (appMatch) { setPage(appMatch[1] as Page); setReviewId(null); setInvoiceId(null); }
        else window.history.replaceState(null, "", hashFor(true)); // can't go "back" to the sign-in screens while signed in
      } else {
        const v = h.replace(/^#\/?/, "");
        if (v === "login" || v === "forgot-password" || v === "home" || v === "") setAuthView(v === "" ? "home" : (v as AuthView));
        else window.history.replaceState(null, "", hashFor(false));
      }
    }
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, page, authView]);

  // Signed-in session control: (1) when the server ends this browser's session (e.g. the superuser's "End session")
  // the next request fails and we land back on the sign-in screen; a light check every 15s makes that near-instant.
  // (2) the organization's idle timeout (Org Settings) signs people out after that long without activity.
  const [idleMinutes, setIdleMinutes] = useState<number | null>(null);
  useEffect(() => {
    function onSignedOut(e: Event) {
      setUser(null);
      setPage("dashboard");
      setReviewId(null);
      setIdleMinutes(null);
      setOauthError((e as CustomEvent<string>).detail || "Your session was ended. Please sign in again.");
      setAuthView("login");
    }
    window.addEventListener(SIGNED_OUT_EVENT, onSignedOut);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, onSignedOut);
  }, []);
  const signedInId = user?.id ?? null;
  useEffect(() => {
    if (!signedInId) return;
    let stop = false;
    const check = () => authApi.sessionPolicy().then((p) => { if (!stop) setIdleMinutes(p.idle_timeout_minutes); }).catch(() => {});
    check();
    const t = window.setInterval(check, 15_000);
    const onVisible = () => { if (document.visibilityState === "visible") check(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => { stop = true; window.clearInterval(t); document.removeEventListener("visibilitychange", onVisible); };
  }, [signedInId]);
  const idle = useIdleLogout(idleMinutes, !!signedInId, () => {
    const mins = idleMinutes;
    void handleLogout().then(() => setOauthError(`You were signed out after ${mins} minutes of inactivity.`));
  });
  // Org-level license status, fetched only for a superuser session. `null`
  // means "not known yet" (still loading, or not applicable) and is
  // treated the same as "inactive" everywhere it's checked below — the
  // nav should never briefly flash the full superuser menu before an
  // in-flight status check comes back false.
  const [licenseActive, setLicenseActive] = useState<boolean | null>(null);

  // On load: either (a) we just landed back from a Google/Microsoft OAuth
  // redirect, with tokens (or an error) in the URL fragment, (b) we just
  // landed from a "forgot password" email, with a reset_token in the URL
  // fragment, or (c) we have a previously-stored token to verify is still
  // valid.
  useEffect(() => {
    async function bootstrap() {
      const hash = window.location.hash;
      if (hash.includes("reset_token=")) {
        const params = new URLSearchParams(hash.replace(/^#/, ""));
        // Strip the fragment immediately, same reasoning as the OAuth
        // tokens below — a single-use reset token shouldn't linger in the
        // address bar or browser history.
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
        const token = params.get("reset_token");
        if (token) {
          setResetToken(token);
          setAuthView("reset-password");
          setCheckingSession(false);
          return;
        }
      }
      if (hash.includes("oauth_access_token=") || hash.includes("oauth_error=")) {
        const params = new URLSearchParams(hash.replace(/^#/, ""));
        // Strip the fragment immediately — it holds live credentials and
        // shouldn't linger in the address bar or browser history.
        window.history.replaceState(null, "", window.location.pathname + window.location.search);

        const access = params.get("oauth_access_token");
        const refresh = params.get("oauth_refresh_token");
        const err = params.get("oauth_error");

        if (access && refresh) {
          tokenStore.setTokens(access, refresh);
          try {
            const fresh = await authApi.me();
            tokenStore.setUser(fresh);
            markTourPending(); // Google / Microsoft sign-in counts as a fresh sign-in
            setUser(fresh);
          } catch {
            tokenStore.clear();
          }
          setCheckingSession(false);
          return;
        }
        if (err) {
          setOauthError(err);
          // Land straight on Login (not the marketing Home page) so the
          // error is actually visible to whoever just bounced back from
          // the OAuth provider.
          setAuthView("login");
        }
      }

      const stored = tokenStore.getUser();
      const hasToken = !!tokenStore.getAccess();
      if (!stored || !hasToken) {
        setCheckingSession(false);
        return;
      }
      setUser(stored);
      try {
        const fresh = await authApi.me();
        setUser(fresh);
        tokenStore.setUser(fresh);
      } catch {
        tokenStore.clear();
        setUser(null);
      } finally {
        setCheckingSession(false);
      }
    }
    bootstrap();
  }, []);

  // Which modules this user's organization has on (the plan's setting unless the superuser
  // overrode it for that organization). Until it loads - or if it can't - nothing is hidden;
  // the server refuses a switched-off module either way.
  const [features, setFeatures] = useState<FeatureFlags>(null);
  useEffect(() => {
    if (!user) {
      setFeatures(null);
      return;
    }
    let cancelled = false;
    featuresApi
      .mine()
      .then((f) => {
        if (!cancelled) setFeatures(f);
      })
      .catch(() => {
        if (!cancelled) setFeatures(null);
      });
    return () => {
      cancelled = true;
    };
  }, [user?.id]);

  // Only a superuser account's nav/routes are gated on this — a regular
  // manager or employee never needs the org's license status at all, and
  // isn't affected by whether an activation code has been registered yet.
  useEffect(() => {
    if (!user || !isAdmin(user)) {
      setLicenseActive(null);
      return;
    }
    let cancelled = false;
    licensingApi
      .getStatus()
      .then((status) => {
        if (!cancelled) setLicenseActive(status.active);
      })
      .catch(() => {
        if (!cancelled) setLicenseActive(false);
      });
    return () => {
      cancelled = true;
    };
  }, [user]);

  if (checkingSession) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-paper">
        <p className="text-sm text-ink-soft">Loading…</p>
      </div>
    );
  }

  if (!user) {
    if (authView === "reset-password" && resetToken) {
      return (
        <ResetPasswordScreen
          token={resetToken}
          onHome={() => { setResetToken(null); setAuthView("home"); }}
          onDone={() => {
            setResetToken(null);
            setAuthView("login");
          }}
        />
      );
    }
    if (authView === "forgot-password") {
      return <ForgotPasswordScreen onBackToLogin={() => setAuthView("login")} onHome={() => setAuthView("home")} />;
    }
    if (authView === "home") {
      return (
        <HomePage
          onTryForFree={() => setAuthView("login")}
          onLogin={() => setAuthView("login")}
        />
      );
    }
    return (
      <LoginScreen
        initialError={oauthError}
        onForgotPassword={() => setAuthView("forgot-password")}
        onHome={() => setAuthView("home")}
        onLogin={(loggedInUser) => {
          setOauthError(null);
          markTourPending(); // product tour runs once per fresh sign-in
          setUser(loggedInUser);
          setPage("dashboard");
        }}
      />
    );
  }

  const currentUser: User = user;
  const role = uiRole(currentUser);

  function handleReview(timesheetId: string) {
    setReviewId(timesheetId);
    setPage("approvals");
  }

  async function handleLogout() {
    await authApi.logout();
    setOauthError(null); // a manual sign-out shows no banner (an earlier "signed out" notice must not linger)
    setUser(null);
    setPage("dashboard");
    setReviewId(null);
    setAuthView("login");
  }

  // Until the org has an active license, a superuser's world is limited to
  // the Admin Console, Pricing, and Activation Codes — every other page
  // (including ones shared with real managers, like Projects/Reports/Team
  // Timesheets/Approvals) falls back to the Admin Console instead. Pricing
  // stays reachable in the locked state since it's how a superuser buys/
  // activates a license in the first place. The nav itself is filtered
  // the same way (see AppShell's `licenseActive` prop) so this is a
  // defense-in-depth guard, not the only thing stopping a superuser from
  // reaching a locked page.
  // The superuser is never locked out: they run the product (create organizations, issue and activate licenses),
  // so every menu and page is open to them whether or not a license is active. Plain admins stay locked.
  const effectiveLicenseActive = isSuperuser(currentUser) ? true : licenseActive;
  const superuserLocked = isAdmin(currentUser) && !isSuperuser(currentUser) && licenseActive !== true;
  // While locked, only the superuser keeps the Product Management pages (that's
  // how a license gets bought/activated); a plain admin waits on the Console.
  const lockedPageAllowed = (p: Page) =>
    p === "activation-codes" || p === "pricing" || (isSuperuser(currentUser) && (p === "organizations" || p === "user-sessions" || p === "feature-management" || p === "branding" || p === "holidays" || p === "product-tour" || p === "homepage-gallery" || p === "product-settings"));

  function renderPage() {
    // A page whose module is switched off for this organization (reached by a stale link, say).
    const gatedBy = pageFeature(page, isAdmin(currentUser));
    if (gatedBy && features && features[gatedBy] === false && !isSuperuser(currentUser)) {
      return (
        <div className="max-w-xl mx-auto mt-16 bg-surface border border-line rounded-lg p-8 text-center">
          <p className="text-base font-semibold text-ink">This feature isn't available for your organization</p>
          <p className="text-sm text-ink-soft mt-1.5">It is not part of your plan, or it has been switched off. Contact your administrator to have it enabled.</p>
          <button onClick={() => setPage("dashboard")} className="mt-5 h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold">
            Back to dashboard
          </button>
        </div>
      );
    }
    if (role === "manager") {
      // A superuser doesn't run a team, so their "Dashboard" isn't the
      // team-approvals view a regular manager gets — it's a control-center
      // overview with stats and quick links into every admin feature (the
      // four superuser-only pages, plus Projects/Reports/Team
      // Timesheets/Approvals). Team Timesheets stays its own nav item for
      // a superuser who wants that view directly.
      if (page === "dashboard" && isAdmin(currentUser)) {
        return (
          <AdminConsolePage
            userName={currentUser.full_name}
            onNavigate={(p) => setPage(p as Page)}
            licenseActive={effectiveLicenseActive}
            isSuperuser={isSuperuser(currentUser)}
          />
        );
      }
      if (superuserLocked && !lockedPageAllowed(page)) {
        return (
          <AdminConsolePage
            userName={currentUser.full_name}
            onNavigate={(p) => setPage(p as Page)}
            licenseActive={effectiveLicenseActive}
            isSuperuser={isSuperuser(currentUser)}
          />
        );
      }
      if (page === "dashboard") {
        return <ManagerConsolePage userName={currentUser.full_name} onNavigate={(p) => setPage(p as Page)} />;
      }
      if (page === "team-timesheets") {
        return <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      }
      if (page === "approvals") {
        if (reviewId !== null) {
          return (
            <ReviewTimesheet
              timesheetId={reviewId}
              onBack={() => {
                setReviewId(null);
                setPage("team-timesheets");
              }}
            />
          );
        }
        return <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      }
      if (page === "timesheets") return <MyTimesheet key={myWeek ?? "current"} initialWeekStart={myWeek} />;
      if (page === "leave-calendar") return <LeaveCalendarPage canViewTeam />;
      if (page === "team-assignments") return <ProjectAssignmentPage managerId={currentUser.id} />;
      if (page === "approval-delegation") return <ApprovalDelegationPage />;
      if (page === "billing") return <BillingPage onOpenInvoice={(id) => { setInvoiceId(id); setPage("invoices"); }} />;
      if (page === "tasks") return <TasksPage role="manager" isAdmin={isAdmin(currentUser)} currentUserId={currentUser.id} />;
      if (page === "budget") return <BudgetPage />;
      if (page === "utilization") return <ProjectUtilizationView />;
      if (page === "connectors") return isAdmin(currentUser) ? <ConnectorsPage isSuperuser={isSuperuser(currentUser)} /> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      if (page === "invoices") return <InvoicesPage key={invoiceId ?? "list"} initialInvoiceId={invoiceId} />;
      if (page === "projects") return <ProjectsPage role={role} isSuperuser={isAdmin(currentUser)} currentUserId={currentUser.id} />;
      if (page === "reports") return isAdmin(currentUser) ? <InsightsReportsPage /> : <ReportsPage role={role} />;
      if (page === "pricing") return isAdmin(currentUser) ? <PricingPage isAdmin={true} isSuperuser={isSuperuser(currentUser)} /> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      if (page === "documents" && isAdmin(currentUser)) return <DocumentsPage isSuperuser={isSuperuser(currentUser)} />;
      if (page === "holidays" && isAdmin(currentUser)) return <OrgSettingsPage isSuperuser={isSuperuser(currentUser)} />;
      if (page === "homepage-gallery" && isSuperuser(currentUser)) return <HomepageGalleryPage />;
      if (page === "product-settings" && isSuperuser(currentUser)) return <ProductSettingsPage />;
      if (page === "product-tour" && isSuperuser(currentUser)) return <TourBuilderPage targets={tourTargets()} onNavigate={(p) => setPage(p as Page)} />;
      if (page === "user-sessions" && isSuperuser(currentUser)) return <UserSessionsPage currentUserId={currentUser.id} />;
      if (page === "branding") return isSuperuser(currentUser) ? <BrandingPage /> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
    if (page === "feature-management") return isSuperuser(currentUser) ? <div className="max-w-5xl"><FeatureManagementPanel /></div> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      if (page === "organizations") return isAdmin(currentUser) ? <OrganizationsPage isSuperuser={isSuperuser(currentUser)} /> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      // An admin sees everyone; a manager sees only the people and projects under them.
      if (page === "hierarchy") return <HierarchyPage scoped={!isAdmin(currentUser)} />;
      if (page === "notification-settings" && isAdmin(currentUser)) return <NotificationSettingsPage />;
      if (page === "bill-codes") return <BillCodesPage isSuperuser={isSuperuser(currentUser)} isAdmin={isAdmin(currentUser)} userId={currentUser.id} />;
      if (page === "assign-role") return isAdmin(currentUser) ? <AssignRolePage canGrantAdmin={isSuperuser(currentUser)} /> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      if (page === "project-assignment") return isAdmin(currentUser) ? <ProjectAssignmentPage /> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      if (page === "project-roles") return <ProjectRolesPage isSuperuser={isSuperuser(currentUser)} />;
      if (page === "activation-codes") return isAdmin(currentUser) ? <ActivationCodesPage readOnly={!isSuperuser(currentUser)} /> : <ManagerDashboard onReview={handleReview} onOpenMyTimesheet={(week) => {
          setMyWeek(week);
          setPage("timesheets");
        }} managerId={currentUser.id} />;
      if (page === "settings") return <SettingsPage user={currentUser} onUserUpdate={setUser as (u: User) => void} />;
    }

    // Employee
    if (page === "dashboard") {
      return <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    }
    if (page === "timesheets") return <MyTimesheet key={myWeek ?? "current"} initialWeekStart={myWeek} />;
    if (page === "leave-calendar") return <LeaveCalendarPage />;
    if (page === "projects") return <ProjectsPage role={role} isSuperuser={isAdmin(currentUser)} currentUserId={currentUser.id} />;
    if (page === "my-assignments") return <MyAssignmentsPage />;
    if (page === "tasks") return <TasksPage role="employee" isAdmin={false} currentUserId={currentUser.id} />;
    if (page === "reports") return <ReportsPage role={role} />;
    if (page === "pricing") return isAdmin(currentUser) ? <PricingPage isAdmin={true} isSuperuser={isSuperuser(currentUser)} /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "branding") return isSuperuser(currentUser) ? <BrandingPage /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "feature-management") return isSuperuser(currentUser) ? <div className="max-w-5xl"><FeatureManagementPanel /></div> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "bill-codes") return isAdmin(currentUser) ? <BillCodesPage isSuperuser={isSuperuser(currentUser)} userId={currentUser.id} isAdmin /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "assign-role") return isAdmin(currentUser) ? <AssignRolePage canGrantAdmin={isSuperuser(currentUser)} /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "project-assignment") return isAdmin(currentUser) ? <ProjectAssignmentPage /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "project-roles") return isAdmin(currentUser) ? <ProjectRolesPage isSuperuser={isSuperuser(currentUser)} /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "activation-codes") return isAdmin(currentUser) ? <ActivationCodesPage readOnly={!isSuperuser(currentUser)} /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
    if (page === "settings") return <SettingsPage user={currentUser} onUserUpdate={setUser as (u: User) => void} />;

    return <EmployeeDashboard user={currentUser} onOpenTimesheet={(week) => { setMyWeek(week ?? null); setPage("timesheets"); }} />;
  }

  return (
    <FeaturesProvider flags={features}>
    <AppShell
      role={role}
      isSuperuser={isSuperuser(currentUser)}
      isAdmin={isAdmin(currentUser)}
      licenseActive={effectiveLicenseActive}
      userId={currentUser.id}
      userName={currentUser.full_name}
      currentPage={page}
      onNavigate={(p) => {
        setPage(p);
        if (p !== "approvals") setReviewId(null);
        if (p !== "invoices") setInvoiceId(null);
      }}
      onLogout={handleLogout}
    >
      {renderPage()}
    </AppShell>
    {idle.warnSeconds !== null && (
      <div className="fixed inset-0 z-[2000] flex items-center justify-center bg-black/40 p-4" role="alertdialog" aria-modal="true" aria-label="Signing out soon">
        <div className="w-full max-w-sm rounded-xl bg-surface p-6 shadow-xl">
          <h2 className="text-base font-semibold text-ink">Still there?</h2>
          <p className="mt-2 text-sm text-ink-soft">
            You'll be signed out in <span className="font-semibold tabular-nums">{idle.warnSeconds}s</span> because of inactivity.
          </p>
          <div className="mt-5 flex justify-end gap-2">
            <button onClick={() => void handleLogout()} className="px-4 h-9 rounded-md text-sm font-medium border border-line text-ink-soft hover:bg-paper">Sign out</button>
            <button autoFocus onClick={idle.stay} className="px-4 h-9 rounded-md text-sm font-medium bg-primary text-primary-foreground">Stay signed in</button>
          </div>
        </div>
      </div>
    )}
    </FeaturesProvider>
  );
}
