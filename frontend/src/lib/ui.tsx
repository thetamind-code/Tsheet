// Shared, reusable UI primitives. Centralizing these keeps status colors,
// avatar styling, and iconography consistent everywhere they're used.

import { createContext, useContext, type ReactNode } from "react";

const STATUS_STYLES: Record<string, string> = {
  Draft: "bg-[var(--color-ink-faint)]/15 text-ink-soft",
  Submitted: "bg-info-bg text-info",
  Pending: "bg-warning-bg text-warning",
  "Pending Approval": "bg-warning-bg text-warning",
  Approved: "bg-success-bg text-success",
  Rejected: "bg-danger-bg text-danger",
  Active: "bg-success-bg text-success",
  Completed: "bg-info-bg text-info",
  Archived: "bg-[var(--color-ink-faint)]/15 text-ink-soft",
  Expired: "bg-danger-bg text-danger",
  Overdue: "bg-danger-bg text-danger",
};

export function StatusBadge({ status }: { status: string }) {
  const style = STATUS_STYLES[status] ?? STATUS_STYLES.Draft;
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm text-xs font-semibold ${style}`}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-current opacity-70" />
      {status}
    </span>
  );
}

const AVATAR_PALETTE = ["#23345A", "#A9762F", "#2E6F4E", "#2A5C86", "#A6382A", "#5B6579"];

function hashString(s: string) {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return h;
}

export function initials(name: string) {
  return name
    .split(" ")
    .map((p) => p[0])
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

export function Avatar({ name, size = 32 }: { name: string; size?: number }) {
  const bg = AVATAR_PALETTE[hashString(name) % AVATAR_PALETTE.length];
  return (
    <div
      className="rounded-full flex items-center justify-center text-white font-semibold flex-shrink-0"
      style={{ width: size, height: size, background: bg, fontSize: size * 0.36 }}
    >
      {initials(name)}
    </div>
  );
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Search...",
  className = "",
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  className?: string;
}) {
  return (
    <div
      className={`flex items-center gap-2 bg-surface border border-line rounded-md px-3 h-9 ${className}`}
    >
      <SearchIcon />
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="flex-1 min-w-0 bg-transparent text-sm text-ink placeholder:text-ink-faint outline-none"
      />
    </div>
  );
}

export function Panel({
  title,
  subtitle,
  right,
  children,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  right?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`bg-surface border border-line rounded-lg overflow-hidden ${className}`}>
      {(title || right) && (
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 border-b border-line">
          <div>
            {title && <h3 className="text-sm font-semibold text-ink">{title}</h3>}
            {subtitle && <p className="text-xs text-ink-soft mt-0.5">{subtitle}</p>}
          </div>
          {right}
        </div>
      )}
      {children}
    </div>
  );
}

export function FilterTabs({
  options,
  value,
  onChange,
  counts,
}: {
  options: string[];
  value: string;
  onChange: (v: string) => void;
  /** Optional count bubble per option (shown when above 0). */
  counts?: Record<string, number>;
}) {
  return (
    <div className="flex gap-1 flex-wrap">
      {options.map((f) => (
        <button
          key={f}
          onClick={() => onChange(f)}
          className={`px-3 h-8 rounded-md text-xs font-medium transition-colors ${
            value === f
              ? "bg-primary text-primary-foreground"
              : "border border-line text-ink-soft hover:bg-paper hover:text-ink"
          }`}
        >
          {f}
          {!!counts?.[f] && (
            <span
              className={`ml-1.5 inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-full text-[10px] font-bold leading-none ${
                value === f ? "bg-white text-danger" : "bg-danger text-white"
              }`}
            >
              {counts[f]}
            </span>
          )}
        </button>
      ))}
    </div>
  );
}

/* ------------------------- Password policy ------------------------- */
// Mirrors (client-side, best-effort) the rules enforced for real by
// app/core/password_policy.py on the backend — this is just live feedback
// as the person types; the backend's response is still what decides
// whether a password is actually accepted (it also rejects a small
// deny-list of common passwords and trivial runs like "aaaaaaaaaa", which
// aren't worth replicating here).

export interface PasswordRuleCheck {
  label: string;
  met: boolean;
}

export function passwordRuleChecks(password: string): PasswordRuleCheck[] {
  return [
    { label: "At least 10 characters", met: password.length >= 10 },
    { label: "One uppercase letter", met: /[A-Z]/.test(password) },
    { label: "One lowercase letter", met: /[a-z]/.test(password) },
    { label: "One number", met: /[0-9]/.test(password) },
    { label: "One special character (e.g. ! @ # $)", met: /[!"#$%&'()*+,\-./:;<=>?@[\]^_`{|}~]/.test(password) },
  ];
}

export function passwordMeetsClientRules(password: string): boolean {
  return passwordRuleChecks(password).every((r) => r.met);
}

export function PasswordRulesChecklist({ password }: { password: string }) {
  const rules = passwordRuleChecks(password);
  return (
    <ul className="space-y-1 mt-2">
      {rules.map((rule) => (
        <li
          key={rule.label}
          className={`flex items-center gap-1.5 text-xs transition-colors ${
            rule.met ? "text-success" : "text-ink-faint"
          }`}
        >
          <span
            className={`flex items-center justify-center w-3.5 h-3.5 rounded-full flex-shrink-0 ${
              rule.met ? "bg-success-bg text-success" : "bg-[var(--color-ink-faint)]/15 text-ink-faint"
            }`}
          >
            {rule.met ? <CheckIcon size={9} /> : <span className="w-1 h-1 rounded-full bg-current" />}
          </span>
          {rule.label}
        </li>
      ))}
    </ul>
  );
}

/* ---------------------------- Icons ---------------------------- */

type IconProps = { size?: number; className?: string };

export function SearchIcon({ size = 14 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 14 14" fill="none" className="flex-shrink-0">
      <circle cx="6" cy="6" r="4.5" stroke="currentColor" className="text-ink-faint" strokeWidth="1.3" />
      <path d="M9.5 9.5l2.5 2.5" stroke="currentColor" className="text-ink-faint" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}
export function HomeIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <path d="M2 6.5L8 2l6 4.5V14a1 1 0 01-1 1H3a1 1 0 01-1-1V6.5z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
      <path d="M6 15v-5h4v5" stroke="currentColor" strokeWidth="1.3" />
    </svg>
  );
}
export function ClockIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.3" />
      <path d="M8 5v3.5l2 2" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}
export function FolderIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <path d="M2 4.5A1.5 1.5 0 013.5 3h3l1.5 2H13a1 1 0 011 1v6a1.5 1.5 0 01-1.5 1.5h-9A1.5 1.5 0 012 12V4.5z" stroke="currentColor" strokeWidth="1.3" />
    </svg>
  );
}
export function CalendarIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <rect x="2" y="3" width="12" height="11" rx="1.5" stroke="currentColor" strokeWidth="1.3" />
      <path d="M2 6.5h12M5.5 1.5v3M10.5 1.5v3" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}

export function ChartIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <path d="M3 12V8M7 12V5M11 12V3M15 12H1" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}
export function UsersIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <circle cx="6" cy="5" r="2.5" stroke="currentColor" strokeWidth="1.3" />
      <path d="M1 13c0-2.761 2.239-5 5-5s5 2.239 5 5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
      <circle cx="12" cy="5" r="2" stroke="currentColor" strokeWidth="1.2" />
      <path d="M14 13c0-1.657-.895-3-2-3" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
    </svg>
  );
}
export function CheckCircleIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.3" />
      <path d="M5 8l2 2 4-4" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
export function TagIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <path d="M8.5 2H13a1 1 0 011 1v4.5a1 1 0 01-.29.71l-6 6a1 1 0 01-1.42 0l-4.5-4.5a1 1 0 010-1.42l6-6A1 1 0 018.5 2z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
      <circle cx="10.5" cy="5.5" r="1" fill="currentColor" />
    </svg>
  );
}
export function ShieldIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className={className}>
      <path d="M8 1.5l5.5 2v3.7c0 3.4-2.3 6.3-5.5 7.3-3.2-1-5.5-3.9-5.5-7.3V3.5L8 1.5z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
      <path d="M5.5 8l1.8 1.8L10.5 6.2" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
export function LogoutIcon({ size = 14 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 14 14" fill="none">
      <path d="M5 2H2a1 1 0 00-1 1v8a1 1 0 001 1h3M9 10l3-3-3-3M12 7H5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
export function BellIcon({ size = 18 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" fill="none">
      <path d="M9 2a5 5 0 00-5 5v3l-1.5 2.5h13L14 10V7a5 5 0 00-5-5z" stroke="currentColor" strokeWidth="1.3" />
      <path d="M7.5 14.5a1.5 1.5 0 003 0" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}
export function MenuIcon({ size = 18 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" fill="none">
      <path d="M2 4h14M2 9h14M2 14h14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}
export function PlusIcon({ size = 12 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 12 12" fill="none">
      <circle cx="6" cy="6" r="5.5" stroke="currentColor" />
      <path d="M6 3.5v5M3.5 6h5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}
export function CheckIcon({ size = 14 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 14 14" fill="none">
      <path d="M2 7l3.5 3.5L12 3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
export function XIcon({ size = 14 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 14 14" fill="none">
      <path d="M3 3l8 8M11 3l-8 8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}
export function ChevronLeftIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none">
      <path d="M10 3L5 8l5 5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}
export function ChevronRightIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none">
      <path d="M6 3l5 5-5 5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}
export function LockIcon({ size = 20, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" className={className}>
      <rect x="4.5" y="9" width="11" height="8" rx="1.5" stroke="currentColor" strokeWidth="1.4" />
      <path d="M6.5 9V6.5a3.5 3.5 0 017 0V9" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
      <circle cx="10" cy="13" r="1.2" fill="currentColor" />
    </svg>
  );
}
export function MailIcon({ size = 20, className = "" }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" className={className}>
      <rect x="2.5" y="4.5" width="15" height="11" rx="1.5" stroke="currentColor" strokeWidth="1.4" />
      <path d="M3 5.5l7 5.5 7-5.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}


// ---------------------------------------------------------------- Feature flags --
// Which modules the signed-in user's organization has switched on (the plan's setting unless the
// superuser overrode it for that organization). The server enforces every gate; this only hides
// what would be refused - menus, cards and buttons.


export type FeatureFlags = Record<string, boolean> | null;

const FeaturesContext = createContext<FeatureFlags>(null);

export function FeaturesProvider({ flags, children }: { flags: FeatureFlags; children: ReactNode }) {
  return <FeaturesContext.Provider value={flags}>{children}</FeaturesContext.Provider>;
}

/** A checker: `on("billing")`. Anything unknown, or flags not loaded yet, counts as on (never hide by guess). */
export function useFeatures(): (key: string | null | undefined) => boolean {
  const flags = useContext(FeaturesContext);
  return (key) => !key || !flags || flags[key] !== false;
}

export function useFeature(key: string): boolean {
  return useFeatures()(key);
}

/** The feature behind a page (null = always available). "reports" is two modules: the org-wide
 *  Advanced Insights for admins, the personal / team Reports for everyone else. */
export function pageFeature(page: string, adminView: boolean): string | null {
  switch (page) {
    case "tasks":
      return "tasks";
    case "approval-delegation":
      return "approval_delegation";
    case "hierarchy":
      return "user_hierarchy";
    case "budget":
      return "budget_vs_actual";
    case "billing":
      return "billing";
    case "invoices":
      return "invoices";
    case "connectors":
      return "connectors";
    case "reports":
      return adminView ? "advanced_insights" : "reports";
    default:
      return null;
  }
}
