// Fetch client for the TimeFlow FastAPI backend.
// Handles JWT storage, silent refresh-on-401, and typed request helpers for
// every endpoint the frontend uses. No external HTTP library — just fetch.

export const API_BASE = (import.meta as any).env?.VITE_API_URL || "http://localhost:8000/api/v1";

// ---------------------------------------------------------------- Types ---

export type Role = "employee" | "manager" | "admin";

/** What to show for an account's role. The superuser is stored as role "admin"
 *  plus the is_superuser flag, but is always labelled "Superuser" — never "Admin". */
export function roleLabel(user: { role: Role; is_superuser?: boolean }): string {
  if (user.role === "admin" && user.is_superuser) return "Superuser";
  return user.role.charAt(0).toUpperCase() + user.role.slice(1);
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  manager_id: string | null;
  is_superuser: boolean;
  is_active?: boolean; // false = disabled: can't sign in
  removed_at?: string | null; // set = removed from the organization (listed under "Removed users")
  archived_at?: string | null; // set = archived, queued for the data-purging job
  purge_status?: string | null; // "pending" until the purge job has handled the archived user
  role_id?: string | null; // custom role label, if any (see rolesApi)
  organization_id?: string | null; // the one organization an Admin is tied to (set by the superuser)
  auth_provider: "local" | "google" | "microsoft" | "apple";
  created_at: string;
  updated_at: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export type TimesheetStatus = "draft" | "submitted" | "approved" | "rejected";

export interface EntryOut {
  id: string;
  project_id: string;
  project_name?: string | null;
  task_id?: string | null;
  task_name?: string | null;
  entry_date: string;
  hours: number;
  /** Logged on the project's overtime bill code. */
  is_overtime?: boolean;
}

export interface EntryIn {
  project_id: string;
  /** A task of the project; the server then fills task_name from it. */
  task_id?: string | null;
  task_name?: string | null;
  entry_date: string;
  hours: number;
  is_overtime?: boolean;
}

export interface TimesheetOut {
  id: string;
  user_id: string;
  user_name?: string | null;
  week_start_date: string;
  week_end_date: string;
  status: TimesheetStatus;
  total_hours: number;
  submitted_at: string | null;
  reviewed_at: string | null;
  reviewed_by: string | null;
  rejection_reason: string | null;
  manager_comment: string | null;
  employee_comment: string | null;
  entries: EntryOut[];
  /** The viewer may reopen this approved timesheet (they sit above the employee's manager). */
  can_reopen?: boolean;
  /** Set when you only see this because that manager delegated their approvals to you. */
  delegated_for?: string | null;
  created_at: string;
  updated_at: string;
}

export interface TimesheetUpsert {
  week_start_date: string;
  entries: EntryIn[];
  employee_comment?: string | null;
}

export type ProjectStatus = "active" | "completed" | "archived";

export interface ProjectOut {
  id: string;
  /** PRJ-0001 style, auto-generated unless typed. */
  project_code: string | null;
  name: string;
  client_name: string | null;
  manager_id: string | null;
  manager_name: string | null;
  organization_id: string | null;
  organization_name: string | null;
  status: ProjectStatus;
  start_date: string | null;
  end_date: string | null;
  /** Billable hours per day for the project (e.g. 8 or 9). */
  bill_hours?: number;
  total_hours: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectMember {
  id: string;
  full_name: string;
  email: string;
  role: Role;
}

export interface NotificationOut {
  id: string;
  user_id: string;
  message: string;
  is_read: number | boolean;
  created_at: string;
}

export interface HoursByProject {
  project_id: string;
  project_name: string;
  hours: number;
}

export interface HoursByWeek {
  week_start_date: string;
  status: TimesheetStatus;
  hours: number;
}

export interface TeamSummary {
  pending: number;
  approved: number;
  rejected: number;
  team_hours: number;
}

export interface TeamHoursByWeek {
  week_start_date: string;
  hours: number;
  approved_hours: number;
}

// -------------------------------------------------------- Licensing API ---

export type BillingType = "individual_monthly" | "individual_yearly" | "enterprise_monthly" | "enterprise_yearly";

export interface PriceOut {
  billing_type: BillingType;
  price: number;
  currency: string;
  min_users: number | null;
  payment_url: string | null;
}

export interface FeatureOut {
  id: string;
  text: string;
  sort_order: number;
}

export interface PlanOut {
  id: string;
  key: string;
  name: string;
  sort_order: number;
  prices: PriceOut[];
  features: FeatureOut[];
}

export interface CheckoutOrderOut {
  order_id: string;
  amount: number; // paise
  currency: string;
  key_id: string;
  plan_name: string;
  billing_type: BillingType;
  seats: number;
}

export interface AssignedUserOut {
  user_id: string;
  full_name: string;
  email: string;
  assigned_at: string;
}

export interface ActivationCodeOut {
  id: string;
  code: string;
  plan_id: string;
  plan_name: string;
  total_seats: number;
  expires_at: string;
  is_expired: boolean;
  assigned_count: number;
  created_at: string;
  assigned_users: AssignedUserOut[];
  organization_id: string | null;
  organization_name: string | null;
  /** First day the license counts (a renewal starts the day after the current one ends). */
  starts_at: string | null;
  is_enabled: boolean;
  status: "active" | "scheduled" | "expired" | "deactivated";
  /** One-off message from the last action (e.g. "3 users will carry over"). */
  note: string | null;
}

export interface LicenseStatusOut {
  active: boolean;
}

export interface PaymentVerifiedOut {
  status: "paid";
  razorpay_order_id: string;
  razorpay_payment_id: string;
  plan_id: string;
  plan_name: string;
  billing_type: BillingType;
  seats: number;
  amount: number; // rupees, not paise — display-ready
  currency: string;
  paid_at: string;
  organization_id: string | null;
  organization_name: string | null;
}

/** One row of the purchase history (Buy License page). */
export interface PaymentRecordOut extends PaymentVerifiedOut {
  buyer_name: string | null;
}

// ----------------------------------------------------------- Token store ---

const ACCESS_KEY = "timeflow.access_token";
const REFRESH_KEY = "timeflow.refresh_token";
const USER_KEY = "timeflow.user";

export const tokenStore = {
  getAccess: () => localStorage.getItem(ACCESS_KEY),
  getRefresh: () => localStorage.getItem(REFRESH_KEY),
  getUser: (): User | null => {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  },
  set: (tokens: TokenPair) => {
    localStorage.setItem(ACCESS_KEY, tokens.access_token);
    localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
    localStorage.setItem(USER_KEY, JSON.stringify(tokens.user));
  },
  /** Used by the OAuth redirect flow, where the user profile isn't known
   *  yet — the caller fetches it separately via authApi.me() and calls
   *  setUser once it arrives. */
  setTokens: (access: string, refresh: string) => {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
  },
  setUser: (user: User) => {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear: () => {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(USER_KEY);
  },
};

// -------------------------------------------------------------- Errors ---

/** Always returns a human-readable string, even if the server sent a list of
 *  validation errors or an object (which used to show up as "[object Object]"). */
export function apiMessage(err: any, fallback: string): string {
  const m = err?.message;
  if (typeof m === "string") return m || fallback;
  if (Array.isArray(m)) {
    const parts: string[] = [];
    for (const e of m) {
      let msg = typeof e === "string" ? e : String(e?.msg ?? "Invalid value");
      msg = msg.replace(/^value error,\s*/i, "");
      const loc: string[] = Array.isArray(e?.loc) ? e.loc.filter((x: unknown) => typeof x === "string" && !["body", "query", "path"].includes(x as string)) : [];
      const field = loc.length ? loc[loc.length - 1].replace(/_/g, " ").replace(/^./, (c: string) => c.toUpperCase()) : "";
      const text = !field || msg.toLowerCase().startsWith(field.toLowerCase()) ? msg : `${field}: ${msg}`;
      if (!parts.includes(text)) parts.push(text);
    }
    return parts.join(" ") || fallback;
  }
  if (m && typeof m === "object") return typeof (m as any).message === "string" ? (m as any).message : fallback;
  return fallback;
}

export class ApiError extends Error {
  code: string;
  status: number;
  requestId?: string;

  constructor(message: string, code: string, status: number, requestId?: string) {
    super(message);
    this.code = code;
    this.status = status;
    this.requestId = requestId;
  }
}

// --------------------------------------------------------- Core request ---

/** Fired when the server ends this browser's session (refresh refused): the app returns to the sign-in screen. */
export const SIGNED_OUT_EVENT = "tsheet:signed-out";
function endLocalSession() {
  const hadSession = !!tokenStore.getAccess();
  tokenStore.clear();
  if (hadSession) window.dispatchEvent(new CustomEvent(SIGNED_OUT_EVENT, { detail: "Your session was ended. Please sign in again." }));
}

let refreshPromise: Promise<boolean> | null = null;

async function doRefresh(): Promise<boolean> {
  const refresh_token = tokenStore.getRefresh();
  if (!refresh_token) return false;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token }),
    });
    if (!res.ok) return false;
    const tokens: TokenPair = await res.json();
    tokenStore.set(tokens);
    return true;
  } catch {
    return false;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
  skipAuth?: boolean;
  /** Internal: prevents infinite refresh loops. */
  _retried?: boolean;
}

function buildUrl(path: string, query?: RequestOptions["query"]) {
  // The second argument is required whenever API_BASE is a relative path
  // (e.g. "/api/v1", the Docker setup's same-origin default) — new URL()
  // throws "Invalid URL" synchronously on a relative string with no base,
  // which happens BEFORE fetch() is ever called. That's why this failure
  // never showed up as a network request at all: no request, no status,
  // just a thrown TypeError caught by the generic "Couldn't sign in" message.
  // Passing window.location.origin as the base is always safe: when
  // API_BASE is already absolute (local dev's "http://localhost:8000/api/v1"
  // default), the base argument is simply ignored.
  const url = new URL(`${API_BASE}${path}`, window.location.origin);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
    }
  }
  return url.toString();
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, query, skipAuth, _retried } = options;
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = tokenStore.getAccess();
  if (token && !skipAuth) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(buildUrl(path, query), {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (res.status === 204) return undefined as T;

  if (res.status === 401 && !skipAuth && !_retried) {
    // Try a single silent refresh, then retry the original request once.
    if (!refreshPromise) refreshPromise = doRefresh().finally(() => (refreshPromise = null));
    const ok = await refreshPromise;
    if (ok) return request<T>(path, { ...options, _retried: true });
    endLocalSession();
  }

  const data = await res.json().catch(() => ({}));

  if (!res.ok) {
    const err = data?.error ?? {};
    throw new ApiError(apiMessage(err, res.statusText), err.code || "HTTP_ERROR", res.status, err.request_id);
  }

  return data as T;
}

// ----------------------------------------------------------- Branding API ---

export interface BrandingOut {
  logo_url: string | null;
  /** "Powered by" logo in the landing-page footer; null = none set. */
  company_logo_url?: string | null;
}

/** Multipart upload doesn't go through request() above — that helper always
 * sends Content-Type: application/json and JSON.stringifies the body. This
 * mirrors its auth-header/silent-refresh handling for the one endpoint that
 * needs a raw FormData body instead (letting fetch set its own multipart
 * boundary, which is why Content-Type is never set explicitly here). */
async function uploadFile<T>(path: string, form: FormData, _retried = false): Promise<T> {
  const headers: Record<string, string> = {};
  const token = tokenStore.getAccess();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(buildUrl(path), { method: "POST", headers, body: form });

  if (res.status === 401 && !_retried) {
    if (!refreshPromise) refreshPromise = doRefresh().finally(() => (refreshPromise = null));
    const ok = await refreshPromise;
    if (ok) return uploadFile<T>(path, form, true);
    endLocalSession();
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = data?.error ?? {};
    throw new ApiError(apiMessage(err, res.statusText), err.code || "HTTP_ERROR", res.status, err.request_id);
  }
  return data as T;
}

// ------------------------------------------------- Home page gallery API ---
export interface GalleryItem {
  id: string; position: number; label: string; alt: string; frame: "browser" | "phone";
  enabled: boolean; content_type: string; version: string;
  /** Relative to API_BASE; carries ?v= so a replaced file is never served from cache. */
  url: string;
}
export const homepageApi = {
  /** Public: what the landing page shows. Empty means "use the built-in placeholders". */
  publicList: () => request<GalleryItem[]>("/public/homepage-gallery", { skipAuth: true }),
  /** Superuser: everything, including switched-off images. */
  list: () => request<GalleryItem[]>("/homepage-gallery"),
  create: (file: File, meta: { label: string; alt: string; frame: "browser" | "phone"; enabled: boolean }) => {
    const form = new FormData();
    form.append("file", file);
    form.append("label", meta.label); form.append("alt", meta.alt); form.append("frame", meta.frame); form.append("enabled", String(meta.enabled));
    return uploadFile<GalleryItem>("/homepage-gallery", form);
  },
  update: (id: string, meta: { label: string; alt: string; frame: "browser" | "phone"; enabled: boolean }) =>
    request<GalleryItem>(`/homepage-gallery/${id}`, { method: "PUT", body: meta }),
  replaceFile: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<GalleryItem>(`/homepage-gallery/${id}/file`, form);
  },
  setOrder: (ids: string[]) => request<GalleryItem[]>("/homepage-gallery/order", { method: "PUT", body: { ids } }),
  remove: (id: string) => request<void>(`/homepage-gallery/${id}`, { method: "DELETE" }),
};

// -------------------------------------------------- Product Settings API ---
export interface ProductLink { label: string; href: string; enabled: boolean; new_tab: boolean }
export interface ProductSettings {
  contact_email: string; app_url: string; header_links: ProductLink[]; footer_links: ProductLink[];
  login_label: string; cta_label: string; web_tab_label: string; mobile_tab_label: string; gallery_title: string;
}
export interface ProductSettingsOut { settings: ProductSettings; logos: { header: string | null; footer: string | null } }
export const productSettingsApi = {
  /** Public: what the landing page uses (works before sign-in). */
  publicGet: () => request<ProductSettingsOut>("/public/product-settings", { skipAuth: true }),
  /** Superuser only - every change, including the contact email. */
  get: () => request<ProductSettingsOut>("/product-settings"),
  save: (s: ProductSettings) => request<ProductSettingsOut>("/product-settings", { method: "PUT", body: s }),
  uploadLogo: (slot: "header" | "footer", file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<ProductSettingsOut>(`/product-settings/logo/${slot}`, form);
  },
  removeLogo: (slot: "header" | "footer") => request<ProductSettingsOut>(`/product-settings/logo/${slot}`, { method: "DELETE" }),
};

export const brandingApi = {
  /** Public — no auth needed; called before sign-in too (login/forgot/reset
   *  screens all show the org's current logo). */
  get: () => request<BrandingOut>("/branding", { skipAuth: true, query: { t: Date.now() } }), // t: never serve a cached copy

  /** Superuser only (enforced server-side) — replaces the current logo. */
  uploadLogo: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<BrandingOut>("/branding/logo", form);
  },

  /** Superuser only — clears any custom logo, reverting to the bundled default. */
  resetLogo: () => request<BrandingOut>("/branding/logo", { method: "DELETE" }),

  /** Superuser only — the company logo shown as "Powered by" in the landing-page footer. */
  uploadCompanyLogo: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<BrandingOut>("/branding/company-logo", form);
  },
  resetCompanyLogo: () => request<BrandingOut>("/branding/company-logo", { method: "DELETE" }),
};

// ------------------------------------------------------------- Auth API ---

/**
 * Full-page-navigation URL to kick off a provider's OAuth flow — this must
 * be assigned to window.location.href (a real top-level browser navigation)
 * rather than fetched, since the user needs to see the provider's actual
 * consent screen. The backend redirects there and eventually redirects back
 * to this app with tokens in the URL fragment (see App.tsx's bootstrap
 * effect and the backend's oauth_success_redirect).
 */
export function oauthStartUrl(provider: "google" | "microsoft" | "apple"): string {
  return `${API_BASE}/auth/${provider}/login`;
}

export const authApi = {
  login: (email: string, password: string) =>
    request<TokenPair>("/auth/login", { method: "POST", body: { email, password }, skipAuth: true }),

  register: (email: string, password: string, full_name: string, role?: Role) =>
    request<TokenPair>("/auth/register", { method: "POST", body: { email, password, full_name, role }, skipAuth: true }),

  me: () => request<User>("/auth/me"),

  forgotPassword: (email: string) =>
    request<{ message: string }>("/auth/forgot-password", { method: "POST", body: { email }, skipAuth: true }),

  resetPassword: (token: string, new_password: string) =>
    request<{ message: string }>("/auth/reset-password", {
      method: "POST",
      body: { token, new_password },
      skipAuth: true,
    }),

  /** Idle timeout (minutes) the organization sets in Org Settings, null = none. Also tells the app early when this
   *  session was ended by the superuser (the 401 signs the browser out). */
  sessionPolicy: () => request<{ idle_timeout_minutes: number | null }>("/auth/session-policy"),

  logout: async () => {
    const refresh_token = tokenStore.getRefresh();
    if (refresh_token) {
      try {
        await request<void>("/auth/logout", { method: "POST", body: { refresh_token } });
      } catch {
        // Best-effort — clear local tokens regardless.
      }
    }
    tokenStore.clear();
  },
};

// ------------------------------------------------------------ Users API ---

export interface UserCreatedOut {
  user: User;
  temporary_password: string | null;
  /** Set only when a seat was requested. */
  license_assigned?: boolean | null;
  license_message?: string | null;
}

export interface UserImportRowResult {
  row: number;
  full_name: string | null;
  email: string | null;
  role: string | null;
  status: "created" | "failed";
  error: string | null;
  temporary_password: string | null;
  license_assigned?: boolean | null;
  license_message?: string | null;
}

export interface UserImportOut {
  created: number;
  failed: number;
  results: UserImportRowResult[];
}

/** Authenticated file download (a plain <a href> can't send the Bearer
 * token). Returns the file as a Blob, with the same single silent-refresh
 * retry as request(). */
async function downloadBlob(path: string, _retried = false): Promise<Blob> {
  const headers: Record<string, string> = {};
  const token = tokenStore.getAccess();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(buildUrl(path), { headers });
  if (res.status === 401 && !_retried) {
    if (!refreshPromise) refreshPromise = doRefresh().finally(() => (refreshPromise = null));
    const ok = await refreshPromise;
    if (ok) return downloadBlob(path, true);
    endLocalSession();
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const err = data?.error ?? {};
    throw new ApiError(apiMessage(err, res.statusText), err.code || "HTTP_ERROR", res.status, err.request_id);
  }
  return res.blob();
}

async function postForBlob(path: string, body: unknown, _retried = false): Promise<Blob> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = tokenStore.getAccess();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(buildUrl(path), { method: "POST", headers, body: JSON.stringify(body) });
  if (res.status === 401 && !_retried) {
    if (!refreshPromise) refreshPromise = doRefresh().finally(() => (refreshPromise = null));
    const ok = await refreshPromise;
    if (ok) return postForBlob(path, body, true);
    endLocalSession();
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const err = data?.error ?? {};
    throw new ApiError(apiMessage(err, res.statusText), err.code || "HTTP_ERROR", res.status, err.request_id);
  }
  return res.blob();
}

export const usersApi = {
  list: (role?: Role, opts?: { unassigned?: boolean; unassigned_project?: boolean; organization_id?: string; removed?: boolean }) =>
    request<User[]>("/users", {
      query: { role, unassigned: opts?.unassigned, unassigned_project: opts?.unassigned_project, organization_id: opts?.organization_id, removed: opts?.removed },
    }),
  // Remove from the organization (can't sign in, seat released), undo it, or archive a removed user for data purging.
  removeFromOrg: (userId: string) => request<User>(`/users/${userId}/remove`, { method: "POST" }),
  restore: (userId: string) => request<User>(`/users/${userId}/restore`, { method: "POST" }),
  archive: (userId: string) => request<User>(`/users/${userId}/archive`, { method: "POST" }),
  get: (userId: string) => request<User>(`/users/${userId}`),
  // Superuser only. `password` blank/omitted → the server generates a
  // temporary one and returns it once in `temporary_password`.
  create: (payload: { email: string; full_name: string; role: "employee" | "manager" | "admin"; manager_id?: string | null; organization_id?: string | null; password?: string; assign_license?: boolean }) =>
    request<UserCreatedOut>("/users", { method: "POST", body: payload }),
  importTemplate: (format: "xlsx" | "csv" = "xlsx") => downloadBlob(`/users/import-template?format=${format}`),
  importXlsx: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<UserImportOut>("/users/import", form);
  },
  // Admin edits another user's details (org admins: their own organization's people only).
  update: (userId: string, fields: { full_name?: string; email?: string }) =>
    request<User>(`/users/${userId}`, { method: "PATCH", body: fields }),
  // Enable / disable an account (superuser: anyone; org admin: people of their organization).
  setActive: (userId: string, isActive: boolean) =>
    request<User>(`/users/${userId}/active`, { method: "PATCH", body: { is_active: isActive } }),
  // Superuser only: what deleting an account would remove, then the permanent delete itself.
  deleteImpact: (userId: string) =>
    request<{ name: string; email: string; timesheets: number; approved_timesheets: number; leaves: number; assignments: number;
      direct_reports: number; projects_managed: number; tasks_owned: number }>(`/users/${userId}/delete-impact`),
  remove: (userId: string) => request<{ message: string }>(`/users/${userId}`, { method: "DELETE" }),
  // Superuser only: set a new password (leave it empty to generate a temporary one, returned once).
  resetPassword: (userId: string, newPassword?: string) =>
    request<{ message: string; temporary_password: string | null }>(`/users/${userId}/reset-password`, {
      method: "POST",
      body: { new_password: newPassword || null },
    }),
  updateMe: (fields: { full_name?: string }) => request<User>("/users/me", { method: "PATCH", body: fields }),
  assignManager: (userId: string, managerId: string | null) =>
    request<User>(`/users/${userId}/manager`, { method: "PATCH", body: { manager_id: managerId } }),
  // Superuser-only: tie an Admin to the one organization they manage (null clears it).
  assignOrganization: (userId: string, organizationId: string | null) =>
    request<User>(`/users/${userId}/organization`, { method: "PATCH", body: { organization_id: organizationId } }),
  updateRole: (userId: string, role: Role) =>
    request<User>(`/users/${userId}/role`, { method: "PATCH", body: { role } }),
  changePassword: (current_password: string, new_password: string) =>
    request<{ message: string }>("/users/me/change-password", {
      method: "POST",
      body: { current_password, new_password },
    }),
};

// --------------------------------------------------------- Projects API ---

export interface ProjectImportRowResult {
  row: number;
  name: string | null;
  status: "created" | "updated" | "failed" | "skipped";
  error: string | null;
  bill_codes_added: number;
  bill_codes_created: number;
  warnings: string[];
}

export interface ProjectImportOut {
  /** What was imported. A task import reuses this report shape. */
  target?: "projects" | "tasks";
  created: number;
  updated?: number;
  skipped: number;
  failed: number;
  bill_codes_added: number;
  bill_codes_created: number;
  warnings: string[];
  results: ProjectImportRowResult[];
}

export const projectsApi = {
  importTemplate: (format: "xlsx" | "csv" = "xlsx") => downloadBlob(`/projects/import-template?format=${format}`),
  importXlsx: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<ProjectImportOut>("/projects/import", form);
  },
  list: (params?: { status?: string; search?: string; mine?: boolean; history?: boolean }) =>
    request<ProjectOut[]>("/projects", { query: params }),
  get: (projectId: string) => request<ProjectOut>(`/projects/${projectId}`),
  /** The code a new project gets by default. */
  // The code the next project of that organization gets (PRJ-<org code>-0001); codes are always generated.
  nextCode: (organizationId?: string | null) =>
    request<{ project_code: string }>("/projects/next-code", { query: { organization_id: organizationId || undefined } }).then((r) => r.project_code),
  create: (payload: {
    name: string;
    project_code?: string; // blank = auto-generated
    client_name?: string;
    manager_id?: string;
    organization_id?: string; // superuser only
    status?: ProjectStatus;
    start_date?: string;
    end_date?: string;
    bill_hours?: number;
    member_ids?: string[];
    bill_codes?: { bill_code_id: string; bill_rate: number; role_id?: string | null }[]; // superuser only
  }) => request<ProjectOut>("/projects", { method: "POST", body: payload }),
  listBillCodes: (projectId: string) => request<ProjectBillCodeOut[]>(`/projects/${projectId}/bill-codes`),
  // Superuser only — replaces the project's whole bill-code set (and rates).
  setBillCodes: (projectId: string, bill_codes: { bill_code_id: string; bill_rate: number; role_id?: string | null }[]) =>
    request<ProjectBillCodeOut[]>(`/projects/${projectId}/bill-codes`, { method: "PUT", body: { bill_codes } }),
  update: (projectId: string, fields: Partial<ProjectOut>) =>
    request<ProjectOut>(`/projects/${projectId}`, { method: "PATCH", body: fields }),
  listMembers: (projectId: string) => request<ProjectMember[]>(`/projects/${projectId}/members`),
  addMember: (projectId: string, userId: string) =>
    request<void>(`/projects/${projectId}/members/${userId}`, { method: "POST" }),
  removeMember: (projectId: string, userId: string) =>
    request<void>(`/projects/${projectId}/members/${userId}`, { method: "DELETE" }),
};

// ------------------------------------------------------- Timesheets API ---

export const timesheetsApi = {
  listMine: () => request<TimesheetOut[]>("/timesheets/me"),
  saveDraft: (payload: TimesheetUpsert) =>
    request<TimesheetOut>("/timesheets/me/draft", { method: "PUT", body: payload }),
  listTeam: (params?: { status?: string; search?: string }) =>
    request<TimesheetOut[]>("/timesheets/team", { query: params }),
  get: (timesheetId: string) => request<TimesheetOut>(`/timesheets/${timesheetId}`),
  submit: (timesheetId: string) => request<TimesheetOut>(`/timesheets/${timesheetId}/submit`, { method: "POST" }),
  approve: (timesheetId: string, comment?: string) =>
    request<TimesheetOut>(`/timesheets/${timesheetId}/approve`, { method: "POST", body: { comment } }),
  // Approved -> draft again; only someone above the employee's manager.
  reopen: (timesheetId: string) => request<TimesheetOut>(`/timesheets/${timesheetId}/reopen`, { method: "POST" }),
  reject: (timesheetId: string, reason: string) =>
    request<TimesheetOut>(`/timesheets/${timesheetId}/reject`, { method: "POST", body: { reason } }),
};

// ---------------------------------------------------------- Reports API ---

export const reportsApi = {
  myHoursByProject: (startDate?: string, endDate?: string) =>
    request<HoursByProject[]>("/reports/me/hours-by-project", {
      query: { start_date: startDate, end_date: endDate },
    }),
  myHoursByWeek: (weeks = 8) => request<HoursByWeek[]>("/reports/me/hours-by-week", { query: { weeks } }),
  teamSummary: () => request<TeamSummary>("/reports/team/summary"),
  teamHoursByProject: (startDate?: string, endDate?: string) =>
    request<HoursByProject[]>("/reports/team/hours-by-project", {
      query: { start_date: startDate, end_date: endDate },
    }),
  teamHoursByWeek: (weeks = 8) => request<TeamHoursByWeek[]>("/reports/team/hours-by-week", { query: { weeks } }),
};

// ----------------------------------------------------- Notifications API ---

export interface NotificationParam { key: string; label: string; value: number; default: number; min: number; max: number; unit: string }
export interface NotificationSetting {
  type_key: string; name: string; description: string; category: string; audience: string;
  enabled: boolean; email_enabled: boolean; default_enabled: boolean; params: NotificationParam[];
  customized: boolean; inherited_enabled: boolean | null;
}
export interface NotificationSettings {
  scope: string; scope_name: string; can_change_scope: boolean;
  scopes: { id: string; name: string }[]; settings: NotificationSetting[];
}

export const notificationSettingsApi = {
  get: (scope?: string) => request<NotificationSettings>("/notification-settings", { query: scope ? { scope } : undefined }),
  update: (typeKey: string, scope: string, body: { enabled?: boolean; email_enabled?: boolean; params?: Record<string, number> }) =>
    request<NotificationSettings>(`/notification-settings/${typeKey}`, { method: "PUT", query: { scope }, body }),
  reset: (typeKey: string, scope: string) =>
    request<NotificationSettings>(`/notification-settings/${typeKey}`, { method: "DELETE", query: { scope } }),
  runChecks: (opts: { type_key?: string; scope?: string; force?: boolean } = {}) =>
    request<{ created: Record<string, number> }>("/notification-settings/run-checks", { method: "POST", query: { type_key: opts.type_key, scope: opts.scope, force: opts.force ? true : undefined } }),
};

// ----------------------------------------------- Notification email sender ---
export interface EmailSenderOut {
  scope: string; scope_name: string; customized: boolean;
  from_name: string; from_email: string; reply_to: string | null;
  effective: { from_name: string; from_email: string; reply_to: string | null; source: "organization" | "global" | "system" };
  can_change_scope: boolean; delivery_configured: boolean;
}
export const emailSenderApi = {
  get: (scope?: string) => request<EmailSenderOut>("/email-sender", { query: scope ? { scope } : undefined }),
  save: (scope: string, body: { from_name: string; from_email: string; reply_to: string | null }) =>
    request<EmailSenderOut>("/email-sender", { method: "PUT", query: { scope }, body }),
  reset: (scope: string) => request<EmailSenderOut>("/email-sender", { method: "DELETE", query: { scope } }),
  sendTest: (scope: string) => request<{ sent_to: string; delivered: boolean }>("/email-sender/test", { method: "POST", query: { scope } }),
};

// ------------------------------------------------- Conversational insights ---

export interface InsightsChartResult {
  ok: boolean;
  message: string;
  warnings?: string[];
  title?: string;
  chart?: "bar" | "column" | "line" | "pie" | "table" | "metric";
  spec?: Record<string, unknown>;
  unit?: string;
  dataset_label?: string;
  period_label?: string;
  dimension?: string;
  labels?: string[];
  series?: { key: string; name: string; unit: string; values: number[] }[];
  columns?: string[];
  rows?: (string | number)[][];
  engine?: { engine: "ai" | "keywords" | "examples"; model: string | null; seconds: number };
}

export interface InsightsStatus {
  configured: boolean;
  reachable: boolean;
  model: string | null;
  detail: string;
}

export const insightsApi = {
  chart: (prompt: string, previousSpec?: Record<string, unknown> | null) =>
    request<InsightsChartResult>("/insights/chart", { method: "POST", body: { prompt, previous_spec: previousSpec ?? null } }),
  status: () => request<InsightsStatus>("/insights/status"),
};

export const notificationsApi = {
  list: () => request<NotificationOut[]>("/notifications"),
  markRead: (id: string) => request<{ message: string }>(`/notifications/${id}/read`, { method: "POST" }),
  markAllRead: () => request<{ message: string }>("/notifications/read-all", { method: "POST" }),
};

// -------------------------------------------------------- Licensing API ---
// Every route here is superuser-only (enforced server-side — these calls
// simply 403 for anyone else). Note there's no way to change a price's
// AMOUNT through this API at all — see PriceUpdate's docstring on the
// backend; that's set only by scripts/set_pricing.py.

export const licensingApi = {
  // Org-level: is there at least one non-expired activation code
  // registered at all? Used to gate the Superuser's nav (see
  // AppShell.tsx) until that's true — distinct from per-user seat checks.
  getStatus: () => request<LicenseStatusOut>("/licensing/status"),

  // The most recent successfully-paid order, org-wide — `null` if nothing's
  // been paid for yet. Backs the Pricing page's success banner so it's
  // still there on a fresh load/refresh, not just right after paying.
  getLatestPayment: () => request<PaymentVerifiedOut | null>("/licensing/orders/latest-paid"),

  listPlans: () => request<PlanOut[]>("/licensing/plans"),

  updatePriceMeta: (planId: string, billingType: BillingType, fields: { min_users?: number | null; payment_url?: string | null }) =>
    request<PlanOut>(`/licensing/plans/${planId}/prices/${billingType}`, { method: "PUT", body: fields }),

  addFeature: (planId: string, text: string, sort_order = 0) =>
    request<PlanOut>(`/licensing/plans/${planId}/features`, { method: "POST", body: { text, sort_order } }),

  updateFeature: (planId: string, featureId: string, fields: { text?: string; sort_order?: number }) =>
    request<PlanOut>(`/licensing/plans/${planId}/features/${featureId}`, { method: "PATCH", body: fields }),

  deleteFeature: (planId: string, featureId: string) =>
    request<PlanOut>(`/licensing/plans/${planId}/features/${featureId}`, { method: "DELETE" }),

  // `seats` only matters (and is only validated) for the two enterprise
  // billing types — see CheckoutRequest's docstring on the backend.
  // `organizationId`: the superuser names who the license is for; an admin's is always their own organization.
  createCheckout: (planId: string, billingType: BillingType, seats?: number, organizationId?: string) =>
    request<CheckoutOrderOut>("/licensing/checkout", {
      method: "POST",
      body: { plan_id: planId, billing_type: billingType, seats, organization_id: organizationId },
    }),

  /** Purchases: every organization's for the superuser (or one's), the admin's own organization's for an admin. */
  listPayments: (organizationId?: string) =>
    request<PaymentRecordOut[]>("/licensing/orders", { query: { organization_id: organizationId || undefined } }),

  // Returns the reference IDs + purchase details the Pricing page shows
  // on a successful payment — see PaymentVerifiedOut on the backend.
  verifyCheckout: (razorpay_order_id: string, razorpay_payment_id: string, razorpay_signature: string) =>
    request<PaymentVerifiedOut>("/licensing/checkout/verify", {
      method: "POST",
      body: { razorpay_order_id, razorpay_payment_id, razorpay_signature },
    }),

  // Activation codes are generated by the separate codegen/ app (a
  // vendor/ops tool) — these calls register a submitted code and map
  // users onto it. The backend decodes and verifies the code's signature
  // itself; the plan and seat count are never sent from here.
  listActivationCodes: (organizationId?: string) =>
    request<ActivationCodeOut[]>("/licensing/activation-codes", { query: { organization_id: organizationId || undefined } }),

  createActivationCode: (code: string, organizationId: string) =>
    request<ActivationCodeOut>("/licensing/activation-codes", {
      method: "POST",
      body: { code, organization_id: organizationId },
    }),

  /** Manually end a license now. A scheduled renewal for the same organization starts straight away. */
  expireLicense: (codeId: string) =>
    request<ActivationCodeOut>(`/licensing/activation-codes/${codeId}/expire`, { method: "POST" }),

  /** Turn a deactivated (or scheduled) license on; refused while the organization has another active one. */
  activateLicense: (codeId: string) =>
    request<ActivationCodeOut>(`/licensing/activation-codes/${codeId}/activate`, { method: "POST" }),

  /** For older codes registered before licenses were per organization. */
  setCodeOrganization: (codeId: string, organizationId: string) =>
    request<ActivationCodeOut>(`/licensing/activation-codes/${codeId}`, { method: "PATCH", body: { organization_id: organizationId } }),

  deleteActivationCode: (codeId: string) =>
    request<void>(`/licensing/activation-codes/${codeId}`, { method: "DELETE" }),

  assignUserToCode: (codeId: string, userId: string) =>
    request<ActivationCodeOut>(`/licensing/activation-codes/${codeId}/assignments`, {
      method: "POST",
      body: { user_id: userId },
    }),

  removeUserFromCode: (codeId: string, userId: string) =>
    request<ActivationCodeOut>(`/licensing/activation-codes/${codeId}/assignments/${userId}`, { method: "DELETE" }),
};

// ------------------------------------------- Plan-Based Feature Management ---
// A separate system from the plan "features" bullet list above (PlanOut's
// `features: FeatureOut[]`, which is just marketing copy on the Pricing
// card). This is real feature-gating: a global catalog of app features,
// each independently assignable to Standard and/or Premium, enabled/disabled
// and marked default-vs-optional per plan. Superuser-only, same as the rest
// of licensingApi.

export interface AppFeaturePlanAssignmentOut {
  plan_id: string;
  plan_key: string;
  plan_name: string;
  enabled: boolean;
  is_default: boolean;
}

export interface AppFeatureOut {
  id: string;
  key: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  assignments: AppFeaturePlanAssignmentOut[];
}

export interface EffectiveFeaturesOut {
  plan_ids: string[];
  plan_keys: string[];
  enabled_feature_keys: string[];
}

export interface OrgFeatureSummary {
  id: string;
  name: string;
  user_count: number;
  override_count: number;
  /** "shared" up to 25 users, "dedicated" above - a hint only. */
  suggested_deployment: "shared" | "dedicated";
}

export interface OrgFeature {
  feature_id: string;
  key: string;
  name: string;
  description: string | null;
  /** What the plan says for this feature. */
  plan_enabled: boolean;
  /** null = follow the plan; true / false = forced for this organization. */
  override: boolean | null;
  effective: boolean;
}

/** What the signed-in user's organization has on (feature key -> on/off). */
export const featuresApi = {
  mine: () => request<{ features: Record<string, boolean> }>("/features/mine").then((r) => r.features),
};

export const featureManagementApi = {
  list: () => request<AppFeatureOut[]>("/licensing/features"),

  // Per-customer: organizations (with user counts), one organization's features, and the override.
  listOrganizations: () => request<OrgFeatureSummary[]>("/licensing/features/organizations"),
  organizationFeatures: (organizationId: string) =>
    request<OrgFeature[]>(`/licensing/features/organizations/${organizationId}`),
  /** enabled true / false forces the feature on / off for the organization; null goes back to the plan. */
  setOrganizationFeature: (organizationId: string, featureId: string, enabled: boolean | null) =>
    request<OrgFeature[]>(`/licensing/features/organizations/${organizationId}/${featureId}`, {
      method: "PUT",
      body: { enabled },
    }),

  // What's actually enabled for the org right now, computed from whichever
  // plan(s) have a non-expired activation code registered. Not used by the
  // admin panel itself (which manages the catalog, not the org's current
  // entitlement) but available for a future "what do we actually have"
  // view.
  getEffective: () => request<EffectiveFeaturesOut>("/licensing/features/effective"),

  create: (key: string, name: string, description?: string) =>
    request<AppFeatureOut>("/licensing/features", { method: "POST", body: { key, name, description } }),

  update: (featureId: string, fields: { name?: string; description?: string }) =>
    request<AppFeatureOut>(`/licensing/features/${featureId}`, { method: "PATCH", body: fields }),

  remove: (featureId: string) => request<void>(`/licensing/features/${featureId}`, { method: "DELETE" }),

  // Assigns (or re-configures) this feature on one plan. Call again with a
  // different plan_id to assign it to the other plan too; call it for the
  // destination plan and removeAssignment for the source to "move" a
  // feature from one plan to the other.
  setAssignment: (featureId: string, planId: string, enabled: boolean, isDefault: boolean) =>
    request<AppFeatureOut>(`/licensing/features/${featureId}/assignments`, {
      method: "PUT",
      body: { plan_id: planId, enabled, is_default: isDefault },
    }),

  removeAssignment: (featureId: string, planId: string) =>
    request<AppFeatureOut>(`/licensing/features/${featureId}/assignments/${planId}`, { method: "DELETE" }),
};

// ------------------------------------------------------------ Roles API ---
// Custom roles (a label + the Employee/Manager/Admin access level it carries).
// "Superuser" can never be created through these; Admin access is superuser-only.

export interface RoleOut {
  id: string;
  name: string;
  /** POS-0001 style, auto-generated unless typed. */
  position_code?: string | null;
  description: string | null;
  base_role: "employee" | "manager" | "admin";
  organization_id?: string | null; // the organization this role belongs to (null = not assigned yet)
  organization_name?: string | null;
  user_count: number;
  created_at: string;
  updated_at: string;
}

export interface RoleImportRowResult {
  row: number;
  name: string | null;
  base_role: string | null;
  status: "created" | "failed";
  error: string | null;
}

export interface RoleImportOut {
  created: number;
  failed: number;
  results: RoleImportRowResult[];
}

export const rolesApi = {
  list: () => request<RoleOut[]>("/roles"),
  // organization_id is superuser-only; an org admin's roles always go to their own organization.
  create: (name: string, base_role: "employee" | "manager" | "admin", description?: string, organization_id?: string | null) =>
    request<RoleOut>("/roles", { method: "POST", body: { name, base_role, description, organization_id: organization_id || undefined } }),
  /** POS-<Org Code>-0001 style: generated, never typed. */
  nextCode: (organizationId?: string | null) =>
    request<{ position_code: string }>("/roles/next-code", { query: { organization_id: organizationId || undefined } }),
  setOrganization: (roleId: string, organizationId: string | null) =>
    request<RoleOut>(`/roles/${roleId}/organization`, { method: "PATCH", body: { organization_id: organizationId } }),
  remove: (roleId: string) => request<void>(`/roles/${roleId}`, { method: "DELETE" }),
  importTemplate: () => downloadBlob("/roles/import-template"),
  importXlsx: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<RoleImportOut>("/roles/import", form);
  },
  // roleId null clears the user's custom role. Setting one also sets the
  // user's access level to the role's base_role.
  assign: (userId: string, roleId: string | null) =>
    request<User>(`/roles/assign/${userId}`, { method: "PUT", body: { role_id: roleId } }),
};

// ------------------------------------------------------- Bill Codes API ---
// Superuser-maintained master data. No delete — deactivate instead.

export type BillType = "billable" | "non_billable";

export interface BillCodeOut {
  id: string;
  code: string;
  description: string | null;
  is_active: boolean;
  /** Hours logged under a non-billable code are not chargeable. */
  bill_type: BillType;
  organization_id?: string | null; // null = not assigned to an organization yet (superuser-only)
  organization_name?: string | null;
  /** The project this code is assigned to (null = not assigned yet). */
  project_id?: string | null;
  project_name?: string | null;
  /** The bill rate on that project (null/absent while the code isn't on a project). */
  bill_rate?: number | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectBillCodeOut {
  bill_code_id: string;
  code: string;
  description: string | null;
  is_active: boolean;
  bill_type?: BillType;
  bill_rate: number;
  role_id: string | null;
  role_name: string | null;
  /** Another bill code of this project that overtime worked under this one is logged and billed on. */
  overtime_enabled?: boolean;
  overtime_percent?: number | null;
  overtime_rate?: number | null;
}

export const billCodesApi = {
  list: () => request<BillCodeOut[]>("/bill-codes"),
  // Active codes not on any project yet (plus the ones on `projectId`, when editing).
  available: (projectId?: string) => request<BillCodeOut[]>("/bill-codes/available", { query: { project_id: projectId } }),
  create: (code: string, description?: string, is_active = true, bill_type: BillType = "billable", organization_id?: string | null, project?: { project_id: string; bill_rate: number } | null) =>
    request<BillCodeOut>("/bill-codes", { method: "POST", body: { code, description, is_active, bill_type, organization_id: organization_id || undefined, ...(project ?? {}) } }),
  // project_id: a project id maps the code to it, null takes it off its project; leave it out to leave the mapping alone.
  update: (id: string, fields: { code?: string; description?: string; is_active?: boolean; bill_type?: BillType; organization_id?: string | null; project_id?: string | null; bill_rate?: number }) =>
    request<BillCodeOut>(`/bill-codes/${id}`, { method: "PATCH", body: fields }),
};

// ------------------------------------------------------ Assignments API ---
// Superuser-only. An assignment = user + project + project role + date range;
// the bill code/rate mapped to that role on the project is applied automatically.

export interface AssignmentOut {
  id: string;
  /** ASN-0001 style, generated automatically. */
  assignment_code?: string | null;
  project_id: string;
  project_name: string;
  user_id: string;
  user_name: string;
  user_email: string;
  role_id: string;
  role_name: string;
  bill_code_id: string;
  bill_code: string;
  bill_rate: number;
  start_date: string;
  end_date: string;
  created_at: string;
}

export interface MyAssignedProject {
  project_id: string;
  project_name: string;
  client_name: string | null;
  manager_name: string | null;
  status: string;
  total_hours: number;
  /** The project's standard (billable) hours per working day; hours above it are overtime. */
  standard_hours?: number;
  /** The bill code overtime hours are logged on (null = none for this user on this project). */
  overtime_enabled?: boolean;
  overtime_percent?: number | null;
  overtime_rate?: number | null;
  assigned_hours: number;
}

export const assignmentsApi = {
  // One row per project the signed-in user is assigned to, with hours logged vs assigned.
  myProjects: () => request<MyAssignedProject[]>("/assignments/mine/projects"),
  list: (projectId?: string) => request<AssignmentOut[]>("/assignments", { query: { project_id: projectId } }),
  // The signed-in user's own assignments (limits where/when they can log time).
  mine: () => request<AssignmentOut[]>("/assignments/mine"),
  // Assignments on the projects the signed-in manager manages (read-only).
  managed: () => request<AssignmentOut[]>("/assignments/managed"),
  // The people the signed-in user may assign: a manager only sees those under them.
  assignableUsers: () => request<User[]>("/assignments/assignable-users"),
  create: (payload: { project_id: string; user_id: string; role_id: string; start_date: string; end_date: string }) =>
    request<AssignmentOut>("/assignments", { method: "POST", body: payload }),
  remove: (id: string) => request<void>(`/assignments/${id}`, { method: "DELETE" }),
};

// ------------------------------------------------------- Speech to text ---
export const speechApi = {
  status: () => request<{ enabled: boolean; provider: string; live: boolean }>("/speech/status"),
  /** WebSocket URL for live dictation (the access token is sent as the first message, never in the URL). */
  liveUrl: () => {
    const url = new URL(`${API_BASE}/speech/live`, window.location.origin);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    return url.toString();
  },
  transcribe: (audio: Blob, filename: string) => {
    const form = new FormData();
    form.append("file", audio, filename);
    return uploadFile<{ text: string }>("/speech/transcribe", form);
  },
};

// ------------------------------------------------ Approval delegation API ---
export type DelegationMode = "person" | "ai";
export type DelegationStatus = "upcoming" | "active" | "expired" | "revoked";
export interface AiRules {
  require_hours: boolean;
  max_day_hours: number | null; // null = no daily limit
  max_week_hours: number | null; // null = no weekly limit
  within_assignment: boolean;
}
export interface DelegationOut {
  id: string;
  manager_id: string;
  manager_name: string;
  mode: DelegationMode;
  delegate_id: string | null;
  delegate_name: string | null;
  delegate_email: string | null;
  start_date: string;
  end_date: string;
  ai_rules: AiRules | null;
  status: DelegationStatus;
  created_at: string;
}
export interface AiRunOut {
  approved: number;
  held: { timesheet_id: string; employee: string; week_start_date: string; reasons: string[] }[];
}

export const delegationsApi = {
  given: () => request<DelegationOut[]>("/approval-delegations"),
  received: () => request<DelegationOut[]>("/approval-delegations/received"),
  create: (payload: { mode: DelegationMode; delegate_email?: string; start_date: string; end_date: string; ai_rules?: AiRules }) =>
    request<DelegationOut>("/approval-delegations", { method: "POST", body: payload }),
  revoke: (id: string) => request<void>(`/approval-delegations/${id}`, { method: "DELETE" }),
  runAi: () => request<AiRunOut>("/approval-delegations/ai/run", { method: "POST" }),
};

// ------------------------------------------------------------ Billing API ---
export type BillingModel = "time_material" | "fixed_price";
export type BillingRunStatus = "draft" | "ready" | "invoiced";
export type BillingLineKind = "effort" | "fixed" | "expense" | "adjustment";
export interface BillingProject {
  project_id: string;
  project_name: string;
  client_name: string | null;
  status: string;
  manager_name: string | null;
  billing_model: BillingModel;
  fixed_price: number | null;
  budgeted_cost: number | null;
  currency: string;
  billed_to_date: number;
}
export interface BillingRunSummary {
  id: string;
  project_id: string;
  project_name: string;
  client_name: string | null;
  period_start: string;
  period_end: string;
  billing_model: BillingModel;
  currency: string;
  status: BillingRunStatus;
  invoice_ref: string | null;
  total: number;
  created_at: string;
}
export interface BillingLine {
  id: string;
  kind: BillingLineKind;
  description: string;
  line_date: string | null;
  user_name: string | null;
  bill_code: string | null;
  hours: number | null;
  rate: number | null;
  cost: number | null;
  markup_pct: number | null;
  amount: number;
  is_overtime?: boolean;
}
export interface FixedFinancials {
  contract_value: number;
  budgeted_cost: number | null;
  actual_effort_cost: number;
  actual_extra_cost: number;
  actual_cost: number;
  cost_variance: number | null;
  profit_loss: number;
  margin_pct: number | null;
  billed_to_date: number;
}
export interface BillingRunDetail extends BillingRunSummary {
  notes: string | null;
  lines: BillingLine[];
  totals: { effort_value: number; effort_billed: number; fixed: number; expenses: number; adjustments: number; total: number; overtime_hours?: number; overtime_amount?: number };
  warnings: { pending_hours: number; unrated_hours: number; non_billable_hours: number };
  fixed_price: number | null;
  fixed_billed_elsewhere: number;
  financials: FixedFinancials | null;
  invoice_id: string | null;
}
export interface BillingLineIn {
  kind: "fixed" | "expense" | "adjustment";
  description: string;
  line_date?: string | null;
  cost?: number | null;
  markup_pct?: number | null;
  amount?: number | null;
}

export const billingApi = {
  projects: () => request<BillingProject[]>("/billing/projects"),
  saveProject: (id: string, payload: { billing_model: BillingModel; fixed_price: number | null; budgeted_cost: number | null; currency: string }) =>
    request<BillingProject>(`/billing/projects/${id}`, { method: "PUT", body: payload }),
  runs: (projectId?: string) => request<BillingRunSummary[]>("/billing/runs", { query: projectId ? { project_id: projectId } : undefined }),
  createRun: (payload: { project_id: string; period_start: string; period_end: string; notes?: string }) =>
    request<BillingRunDetail>("/billing/runs", { method: "POST", body: payload }),
  run: (id: string) => request<BillingRunDetail>(`/billing/runs/${id}`),
  updateRun: (id: string, payload: { notes?: string | null; invoice_ref?: string | null }) =>
    request<BillingRunDetail>(`/billing/runs/${id}`, { method: "PATCH", body: payload }),
  deleteRun: (id: string) => request<void>(`/billing/runs/${id}`, { method: "DELETE" }),
  recalculate: (id: string) => request<BillingRunDetail>(`/billing/runs/${id}/recalculate`, { method: "POST" }),
  setStatus: (id: string, target: "draft" | "ready" | "invoiced") =>
    request<BillingRunDetail>(`/billing/runs/${id}/status/${target}`, { method: "POST" }),
  addLine: (id: string, payload: BillingLineIn) => request<BillingRunDetail>(`/billing/runs/${id}/lines`, { method: "POST", body: payload }),
  updateLine: (id: string, lineId: string, payload: BillingLineIn) =>
    request<BillingRunDetail>(`/billing/runs/${id}/lines/${lineId}`, { method: "PUT", body: payload }),
  deleteLine: (id: string, lineId: string) => request<BillingRunDetail>(`/billing/runs/${id}/lines/${lineId}`, { method: "DELETE" }),
  exportFile: (id: string, format: "csv" | "xlsx") => downloadBlob(`/billing/runs/${id}/export?format=${format}`),
};

// ----------------------------------------------------------- Invoices API ---
export type InvoiceStatus = "issued" | "paid" | "void";
export interface InvoiceSummary {
  id: string;
  invoice_number: string;
  project_id: string;
  project_name: string;
  project_code?: string | null;
  bill_to_name: string;
  issue_date: string;
  due_date: string;
  currency: string;
  status: InvoiceStatus;
  overdue: boolean;
  total: number;
  paid_at: string | null;
  created_at: string;
}
export interface InvoiceItem {
  id: string;
  kind: string;
  description: string;
  quantity: number;
  unit: string | null;
  unit_price: number;
  amount: number;
}
export interface InvoiceDetail extends InvoiceSummary {
  run_id: string;
  period_start: string;
  period_end: string;
  billing_model: string;
  issuer_name: string | null;
  bill_to_address: string | null;
  tax_pct: number;
  subtotal: number;
  tax_amount: number;
  notes: string | null;
  items: InvoiceItem[];
}
export interface InvoiceCreateIn {
  run_id: string;
  bill_to_name: string;
  bill_to_address?: string | null;
  issue_date: string;
  due_date: string;
  tax_pct: number;
  notes?: string | null;
}

export const invoicesApi = {
  list: (status?: InvoiceStatus) => request<InvoiceSummary[]>("/invoices", { query: status ? { status } : undefined }),
  get: (id: string) => request<InvoiceDetail>(`/invoices/${id}`),
  create: (payload: InvoiceCreateIn) => request<InvoiceDetail>("/invoices", { method: "POST", body: payload }),
  markPaid: (id: string, paidDate?: string) => request<InvoiceDetail>(`/invoices/${id}/paid`, { method: "POST", body: paidDate ? { paid_date: paidDate } : {} }),
  void: (id: string) => request<InvoiceDetail>(`/invoices/${id}/void`, { method: "POST" }),
  exportFile: (id: string, format: "csv" | "xlsx") => downloadBlob(`/invoices/${id}/export?format=${format}`),
};

// -------------------------------------------------------- Hierarchy API ---
// Admin-only: Organization -> Manager (reports-to chain) -> Project -> Employee tree, optionally filtered.

export interface HierarchyMember {
  id: string;
  name: string;
  email: string;
  role: Role | null; // access level, so managers can be drawn differently from employees
  role_name: string | null;
  start_date: string | null;
  end_date: string | null;
}
export interface HierarchyProject {
  id: string;
  name: string;
  status: string;
  members: HierarchyMember[];
}
export interface HierarchyManager {
  id: string | null;
  name: string;
  email: string | null;
  role: "admin" | "manager" | null; // null = the "no manager assigned" bucket
  projects: HierarchyProject[];
  /** Managers who report to this one (the reports-to chain, one level down). */
  reports: HierarchyManager[];
  /** Employees who report directly to this person (not repeated if already on one of their projects). */
  employees?: HierarchyMember[];
}
export interface HierarchyOrganization {
  id: string | null;
  name: string;
  managers: HierarchyManager[];
}
export interface HierarchyOption {
  id: string;
  name: string;
  manager_id: string | null;
  organization_id: string | null;
}
/** What a manager may filter on: only the people, projects and organizations under them. */
export interface HierarchyOptions {
  organizations: HierarchyOption[];
  managers: HierarchyOption[];
  projects: HierarchyOption[];
}
export interface HierarchyOut {
  organizations: HierarchyOrganization[];
  /** Only on a manager's (scoped) view. */
  options?: HierarchyOptions | null;
}

export const hierarchyApi = {
  get: (filters: { project_id?: string; manager_id?: string; organization_id?: string } = {}) =>
    request<HierarchyOut>("/hierarchy", { query: filters }),
};

// ----------------------------------------------------- Organizations API ---
// Superuser-maintained master data. No delete — deactivate instead.

export interface OrganizationOut {
  id: string;
  name: string;
  /** Prefix of the organization's project codes (ABC -> PRJ-ABC-0001). */
  code?: string | null;
  description: string | null;
  is_active: boolean;
  project_count: number;
  created_at: string;
  updated_at: string;
}

export interface SessionOut {
  id: string; user_id: string; full_name: string; email: string; role: string; is_active: boolean;
  organization: string | null; signed_in_at: string; expires_at: string;
}
/** Superuser only: live sign-ins and ending them. */
export const sessionsApi = {
  list: (q?: string) => request<SessionOut[]>("/sessions", { query: { q: q || undefined } }),
  end: (id: string) => request<{ message: string }>(`/sessions/${id}`, { method: "DELETE" }),
  endAllForUser: (userId: string) => request<{ message: string }>(`/sessions/users/${userId}/end`, { method: "POST" }),
};

export const organizationsApi = {
  // mine = only the organization the signed-in Admin is tied to.
  list: (mine = false) => request<OrganizationOut[]>("/organizations", { query: { mine: mine || undefined } }),
  create: (name: string, description?: string, is_active = true, code?: string) =>
    request<OrganizationOut>("/organizations", { method: "POST", body: { name, description, is_active, code: code || undefined } }),
  update: (id: string, fields: { name?: string; code?: string; description?: string; is_active?: boolean }) =>
    request<OrganizationOut>(`/organizations/${id}`, { method: "PATCH", body: fields }),
};

// ------------------------------------------------- Org-wide report (admin) ---
export interface OrgOverview {
  hours_by_week: { week_start_date: string; hours: number; approved_hours: number }[];
  timesheets_by_status: { status: string; count: number }[];
  hours_by_project: { name: string; hours: number }[];
  hours_by_user: { name: string; hours: number }[];
}

export interface OrgUtilization {
  hours_per_week: number;
  weekly: { week_start_date: string; logged_hours: number; billable_hours: number; overtime_hours?: number; capacity_hours: number }[];
  by_person: { name: string; logged: number; billable: number; overtime?: number; capacity: number }[];
  by_manager: { name: string; logged: number; billable: number; overtime?: number; capacity: number; people: number }[];
}

export const orgReportsApi = {
  utilization: (weeks = 12) => request<OrgUtilization>("/reports/org/utilization", { query: { weeks } }),
  overview: (weeks = 12) => request<OrgOverview>("/reports/org/overview", { query: { weeks } }),
  // Excel workbook (one sheet + native chart per report, plus an "All data" sheet).
  exportXlsx: (sheets: unknown[]) => postForBlob("/reports/org/export-xlsx", { sheets }),
  // A .zip with one CSV or JSON table per chart (plus an index) — for Tableau / Power BI.
  exportZip: (format: "csv" | "json", sheets: unknown[]) => postForBlob("/reports/org/export-zip", { format, sheets }),
};


// ------------------------------------------------------- Connectors API ---
// Admin / superuser: saved project-import sources (a file or a URL / REST API) with a field mapping.

export type ConnectorSourceType = "file" | "http";
export type ConnectorTarget = "projects" | "tasks";
export const SECRET_MASK = "__secret__";

export interface ConnectorMapping {
  fields?: Record<string, string>;
  bill_fields?: Record<string, string>;
  sheet?: string;
  bill_sheet?: string;
  bill_project_key?: string;
  bill_codes_path?: string;
  defaults?: Record<string, string>;
  status_map?: Record<string, string>;
  date_format?: string;
  /** Tasks only: what to do with a task that already exists. */
  on_existing?: "skip" | "update" | "fail";
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type ConnectorConfig = Record<string, any>;

export interface ConnectorRunSummary {
  id: string;
  connector_id: string;
  status: "success" | "partial" | "failed";
  started_at: string;
  finished_at: string | null;
  source_rows: number;
  created: number;
  skipped: number;
  failed: number;
  bill_codes_added: number;
  bill_codes_created: number;
  error: string | null;
  triggered_by_name: string | null;
  trigger: "manual" | "schedule";
}

export type ScheduleFrequency = "none" | "hourly" | "daily" | "weekly" | "monthly";

/** When a URL / API connector runs by itself. Times are in the schedule's own zone (tz_offset = minutes east of UTC). */
export interface ConnectorSchedule {
  frequency: ScheduleFrequency;
  time: string; // HH:MM; for hourly only the minutes count
  weekday: number; // weekly: 0 = Monday
  day: number; // monthly: 1-28
  tz_offset: number;
}

export interface ConnectorScheduleOut extends ConnectorSchedule {
  next_run_at: string | null; // UTC ISO
  failures: number;
  note: string | null; // why it was switched off
}

export interface ConnectorRunDetail extends ConnectorRunSummary {
  report: ProjectImportOut | null;
}

export interface ConnectorOut {
  id: string;
  organization_id: string | null;
  organization_name: string | null;
  name: string;
  target: ConnectorTarget;
  source_type: ConnectorSourceType;
  config: ConnectorConfig;
  mapping: ConnectorMapping;
  on_duplicate: "skip" | "fail";
  created_at: string;
  updated_at: string;
  last_run: ConnectorRunSummary | null;
  schedule: ConnectorScheduleOut;
}

export interface ConnectorIn {
  /** The superuser picks the organization; an admin's is always their own. */
  organization_id?: string | null;
  name: string;
  target: ConnectorTarget;
  source_type: ConnectorSourceType;
  config: ConnectorConfig;
  mapping: ConnectorMapping;
  on_duplicate: "skip" | "fail";
  schedule: ConnectorSchedule;
}

export interface ConnectorFieldDef {
  key: string;
  label: string;
  required: boolean;
  hint: string;
}

export interface ConnectorSchema {
  project_fields: ConnectorFieldDef[];
  bill_fields: ConnectorFieldDef[];
  task_fields: ConnectorFieldDef[];
}

export interface ConnectorDetect {
  format: string;
  sheets: Record<string, string[]>;
  fields: string[];
  bill_sheet_fields: string[];
  array_paths: Record<string, string[]>;
  preview: Record<string, unknown>[];
  record_count: number;
  suggested_mapping: ConnectorMapping;
  mapped_preview: {
    name: string | null;
    project_code?: string | null;
    client?: string | null;
    status?: string | null;
    start_date?: string | null;
    end_date?: string | null;
    bill_codes?: { bill_code: string | null; rate: unknown; role: string | null }[];
    // task previews
    project?: string | null;
    external_id?: string | null;
    type?: string | null;
    owner?: string | null;
    due_date?: string | null;
    estimated_hours?: unknown;
  }[];
  notes: string[];
}

export const connectorsApi = {
  schema: () => request<ConnectorSchema>("/connectors/schema"),
  list: (organizationId?: string) => request<ConnectorOut[]>("/connectors", { query: { organization_id: organizationId || undefined } }),
  create: (payload: ConnectorIn) => request<ConnectorOut>("/connectors", { method: "POST", body: payload }),
  update: (id: string, payload: ConnectorIn) => request<ConnectorOut>(`/connectors/${id}`, { method: "PUT", body: payload }),
  remove: (id: string) => request<void>(`/connectors/${id}`, { method: "DELETE" }),
  runs: (id: string) => request<ConnectorRunSummary[]>(`/connectors/${id}/runs`),
  runDetail: (runId: string) => request<ConnectorRunDetail>(`/connectors/runs/${runId}`),
  /** Reads a sample (the file, or the URL) and returns the fields found + a suggested mapping. */
  detect: (payload: { connector_id?: string; target: ConnectorTarget; source_type: ConnectorSourceType; config: ConnectorConfig; mapping: ConnectorMapping }, file?: File | null) => {
    const form = new FormData();
    form.append("payload", JSON.stringify(payload));
    if (file) form.append("file", file);
    return uploadFile<ConnectorDetect>("/connectors/detect", form);
  },
  run: (id: string, file?: File | null) => {
    const form = new FormData();
    if (file) form.append("file", file);
    return uploadFile<ConnectorRunDetail>(`/connectors/${id}/run`, form);
  },
};


// ------------------------------------------------------ Tasks & milestones ---
export type TaskStatus = "todo" | "in_progress" | "blocked" | "done" | "cancelled";

export const TASK_STATUS_LABEL: Record<TaskStatus, string> = {
  todo: "To do",
  in_progress: "In progress",
  blocked: "Blocked",
  done: "Done",
  cancelled: "Cancelled",
};

export interface TaskOut {
  id: string;
  project_id: string;
  project_name: string | null;
  external_id: string | null;
  name: string;
  description: string | null;
  is_milestone: boolean;
  status: TaskStatus;
  owner_id: string | null;
  owner_name: string | null;
  start_date: string | null;
  due_date: string | null;
  estimated_hours: number | null;
  logged_hours: number;
  completed_at: string | null;
  is_overdue: boolean;
  /** Ids of the tasks that must finish before this one can start. */
  depends_on: string[];
  /** How many of those are still unfinished. */
  waiting_on: number;
  /** It is planned to start before a predecessor is due to finish. */
  schedule_conflict: boolean;
  /** The person asking owns it. */
  is_mine: boolean;
  created_at: string;
  updated_at: string;
}

export interface TaskIn {
  name: string;
  description?: string | null;
  is_milestone?: boolean;
  status?: TaskStatus;
  owner_id?: string | null;
  start_date?: string | null;
  due_date?: string | null;
  estimated_hours?: number | null;
  external_id?: string | null;
  /** On an update: omit to leave as is, [] to remove them all. */
  depends_on?: string[];
}

/** Someone a task can be assigned to: the project's manager, a member or an assigned employee. */
export interface TaskPerson {
  id: string;
  name: string;
  email: string;
  role: string | null;
  is_manager: boolean;
}

export const tasksApi = {
  /** Who tasks of this project can be assigned to (manager / admin). */
  people: (projectId: string) => request<TaskPerson[]>(`/projects/${projectId}/task-people`),
  forProject: (projectId: string) => request<TaskOut[]>(`/projects/${projectId}/tasks`),
  /** Open tasks on the projects I'm assigned to: what the timesheet offers to log time against. */
  mine: () => request<TaskOut[]>("/tasks/mine"),
  create: (projectId: string, payload: TaskIn) =>
    request<TaskOut>(`/projects/${projectId}/tasks`, { method: "POST", body: payload }),
  update: (taskId: string, fields: Partial<TaskIn>) => request<TaskOut>(`/tasks/${taskId}`, { method: "PATCH", body: fields }),
  remove: (taskId: string) => request<void>(`/tasks/${taskId}`, { method: "DELETE" }),
  /** The Excel template; with a project, its name fills the example rows. */
  importTemplate: (projectId?: string) => downloadBlob(`/tasks/import-template${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ""}`),
  /** Imports tasks and milestones from an .xlsx. Rows without a Project use `projectId`. */
  importXlsx: (file: File, opts: { projectId?: string; onExisting: "skip" | "update" }) => {
    const form = new FormData();
    form.append("file", file);
    if (opts.projectId) form.append("project_id", opts.projectId);
    form.append("on_existing", opts.onExisting);
    return uploadFile<ProjectImportOut>("/tasks/import", form);
  },
};

// ------------------------------------------------------ Budget vs actual ---
export type BudgetHealth = "none" | "on_track" | "warning" | "over";

export interface BudgetTaskRow {
  task_id: string | null;
  name: string;
  is_milestone: boolean;
  status: string | null;
  owner_name: string | null;
  due_date: string | null;
  estimated_hours: number | null;
  logged_hours: number;
  used_pct: number | null;
  over_estimate: boolean;
}

export interface BudgetWeek {
  week_start: string;
  hours: number;
  cumulative_hours: number;
  amount: number;
  cumulative_amount: number;
}

export interface BudgetOut {
  project_id: string;
  project_name: string;
  client_name: string | null;
  status: string;
  manager_name: string | null;
  currency: string;
  billing_model: string;
  contract_value: number | null;
  budget_hours: number | null;
  budget_amount: number | null;
  alert_pct: number;
  approved_hours: number;
  pending_hours: number;
  draft_hours: number;
  logged_hours: number;
  logged_amount: number;
  non_billable_hours: number;
  unrated_hours: number;
  billed_hours: number;
  billed_amount: number;
  hours_used_pct: number | null;
  amount_used_pct: number | null;
  billed_pct: number | null;
  remaining_hours: number | null;
  remaining_amount: number | null;
  health: BudgetHealth;
  tasks: BudgetTaskRow[];
  weeks: BudgetWeek[];
}

export interface BudgetSummaryRow {
  project_id: string;
  project_name: string;
  client_name: string | null;
  status: string;
  manager_name: string | null;
  currency: string;
  budget_hours: number | null;
  budget_amount: number | null;
  logged_hours: number;
  logged_amount: number;
  billed_amount: number;
  hours_used_pct: number | null;
  amount_used_pct: number | null;
  health: BudgetHealth;
}

export const budgetApi = {
  summary: (includeArchived = false) =>
    request<BudgetSummaryRow[]>("/budgets/summary", { query: { include_archived: includeArchived } }),
  get: (projectId: string) => request<BudgetOut>(`/projects/${projectId}/budget`),
  save: (projectId: string, payload: { budget_hours: number | null; budget_amount: number | null; alert_pct: number }) =>
    request<BudgetOut>(`/projects/${projectId}/budget`, { method: "PUT", body: payload }),
};

// ------------------------------------------------------ Leave Calendar API ---
// Every employee marks and sees their own leaves; the server only ever returns the caller's.
export interface LeaveRequestOut {
  id: string;
  leave_type: "annual" | "sick" | "casual" | "comp" | "unpaid";
  from_date: string;
  to_date: string;
  day_part: "full" | "first" | "second";
  days: number;
  reason: string | null;
  status: "pending" | "approved" | "rejected";
  review_note: string | null;
  reviewed_by_name: string | null;
  user_id: string;
  user_name: string;
  user_email: string | null;
  organization_name: string | null;
  can_decide: boolean;
}

export const leavesApi = {
  list: (from: string, to: string) => request<unknown[]>("/leaves", { query: { from, to } }),
  balance: (year: number) => request<unknown[]>("/leaves/balance", { query: { year } }),
  create: (body: object) => request<unknown>("/leaves", { method: "POST", body }),
  remove: (id: string) => request<void>(`/leaves/${id}`, { method: "DELETE" }),
  // Approvals (managers, admins, superuser): requests of the people they may review.
  team: (from: string, to: string) => request<LeaveRequestOut[]>("/leaves/team", { query: { from, to } }),
  requests: (status?: string) => request<LeaveRequestOut[]>("/leaves/requests", { query: status ? { status } : {} }),
  pendingCount: () => request<{ count: number }>("/leaves/requests/pending-count"),
  approve: (id: string, note?: string) => request<unknown>(`/leaves/${id}/approve`, { method: "POST", body: { note: note || null } }),
  reject: (id: string, note?: string) => request<unknown>(`/leaves/${id}/reject`, { method: "POST", body: { note: note || null } }),
  importTemplate: () => downloadBlob("/leaves/import/template"),
  previewImport: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<unknown>("/leaves/import/preview", form);
  },
  commitImport: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<unknown>("/leaves/import", form);
  },
};


// ------------------------------------------------------- Project utilization ---
export interface UtilPerson { user_id: string; name: string; capacity: number; leave: number; logged: number; approved: number; overtime?: number; utilization: number }
export interface UtilWeek { week_start_date: string; capacity: number; leave: number; logged: number; overtime?: number; utilization: number }
export interface UtilProject {
  project_id: string; name: string; status: string;
  capacity_hours: number; leave_hours: number; logged_hours: number; approved_hours: number; billable_hours: number; overtime_hours?: number;
  utilization: number; people: UtilPerson[]; weekly: UtilWeek[];
}
export interface ProjectUtilization {
  from: string; to: string; hours_per_day: number;
  totals: { capacity_hours: number; leave_hours: number; logged_hours: number; approved_hours: number; billable_hours: number; overtime_hours?: number; utilization: number };
  projects: UtilProject[];
  choices: { id: string; name: string }[];
}
export const projectUtilizationApi = {
  get: (p: { project_id?: string; start_date: string; end_date: string }) =>
    request<ProjectUtilization>("/reports/projects/utilization", { query: { ...(p.project_id ? { project_id: p.project_id } : {}), start_date: p.start_date, end_date: p.end_date } }),
};


// ------------------------------------------------------------ National holidays ---
export interface HolidayOut { id: string; date: string; name: string }
export interface OrgSettings {
  organization_id: string; organization_name: string; country: string | null; currency: string | null; idle_timeout_minutes: number | null;
  countries: string[]; currencies: string[]; year: number; holidays: HolidayOut[];
}
export interface HolidayImportRow { row: number; date: string | null; name: string | null; status: "new" | "update" | "error"; error: string | null }
export interface HolidayImportPreview { rows: HolidayImportRow[]; new: number; update: number; problems: number }
// Holidays shown on the calendars: the signed-in person's own organization.
export const holidaysApi = {
  // `currency` is the organization's default currency from Org Settings (null until one is set).
  list: (from: string, to: string, organizationId?: string | null) =>
    request<{ country: string | null; currency: string | null; holidays: HolidayOut[] }>("/holidays", { query: { from, to, ...(organizationId ? { organization_id: organizationId } : {}) } }),
};
// Org Settings (superuser): per organization.
/** Live USD exchange rate for one currency (1 USD = per_usd <currency>). */
export interface FxRate {
  base: "USD";
  currency: string;
  per_usd: number;
  usd_per_unit: number;
  as_of: string | null;
  next_update: string | null;
  stale: boolean;
  source: string;
  source_url: string;
}

export const orgSettingsApi = {
  get: (orgId: string, year: number) => request<OrgSettings>(`/org-settings/${orgId}`, { query: { year } }),
  save: (orgId: string, country: string | null, currency: string | null, idleTimeoutMinutes?: number | null) =>
    request<{ country: string | null; currency: string | null; idle_timeout_minutes: number | null }>(`/org-settings/${orgId}`, {
      method: "PUT",
      body: { country, currency, ...(idleTimeoutMinutes === undefined ? {} : { idle_timeout_minutes: idleTimeoutMinutes ?? 0 }) },
    }),
  loadYear: (orgId: string, year: number) => request<{ added: number }>(`/org-settings/${orgId}/holidays/load`, { method: "POST", body: { year } }),
  addHoliday: (orgId: string, date: string, name: string) => request<HolidayOut>(`/org-settings/${orgId}/holidays`, { method: "POST", body: { date, name } }),
  editHoliday: (orgId: string, id: string, fields: { date?: string; name?: string }) =>
    request<HolidayOut>(`/org-settings/${orgId}/holidays/${id}`, { method: "PATCH", body: fields }),
  holidayTemplate: (orgId: string, year?: number) =>
    downloadBlob(`/org-settings/${orgId}/holidays-template${year ? `?year=${year}` : ""}`),
  fxRate: (orgId: string, currency: string) =>
    request<FxRate>(`/org-settings/${orgId}/fx-rate`, { query: { currency } }),
  previewHolidays: (orgId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<HolidayImportPreview>(`/org-settings/${orgId}/holidays-import/preview`, form);
  },
  importHolidays: (orgId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return uploadFile<{ added: number; updated: number; skipped: number }>(`/org-settings/${orgId}/holidays-import`, form);
  },
  removeHoliday: (orgId: string, id: string) => request<void>(`/org-settings/${orgId}/holidays/${id}`, { method: "DELETE" }),
};

// ------------------------------------------------ Documents (knowledge base) ---
export interface RagStatus {
  enabled: boolean;
  /** Embedding model and Milvus are both ready. */
  configured: boolean;
  message: string;
  /** An answering model is connected (otherwise questions return the closest passages). */
  answering: boolean;
  /** Documents that can be searched right now. */
  documents: number;
  /** Documents indexed with an older embedding model: invisible to search until an admin re-indexes them. */
  needs_reindex: number;
}

/** Who may search / ask about a document. Each level includes the roles above it. */
export type DocAccess = "managers" | "admins" | "superuser";

export interface RagDocument {
  id: string;
  organization_id: string;
  organization_name: string;
  filename: string;
  file_type: "pdf" | "txt" | "docx" | "xlsx";
  size_bytes: number;
  status: "queued" | "processing" | "ready" | "failed";
  access_level: DocAccess;
  error: string | null;
  chunk_count: number;
  page_count: number;
  /** Indexed with an embedding model that is no longer the configured one: re-index it. */
  stale: boolean;
  uploaded_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface RagPassage {
  document_id: string;
  filename: string;
  locator: string;
  chunk_index: number;
  text: string;
  score: number;
}

export interface RagSource {
  n: number;
  document_id: string;
  filename: string;
  locator: string;
  text: string;
  score: number;
  cited: boolean;
}

export interface RagAnswer {
  answer: string;
  /** answer = written by the model; passages = model unavailable, closest passages shown; none = nothing found. */
  mode: "answer" | "passages" | "none";
  sources: RagSource[];
}

export const documentsApi = {
  status: () => request<RagStatus>("/documents/status"),
  list: (organizationId?: string) => request<RagDocument[]>("/documents", { query: { organization_id: organizationId } }),
  upload: (file: File, organizationId?: string, accessLevel: DocAccess = "managers") => {
    const form = new FormData();
    form.append("file", file);
    if (organizationId) form.append("organization_id", organizationId);
    form.append("access_level", accessLevel);
    return uploadFile<RagDocument>("/documents", form);
  },
  remove: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  setAccess: (id: string, accessLevel: DocAccess) =>
    request<RagDocument>(`/documents/${id}`, { method: "PATCH", body: { access_level: accessLevel } }),
  reindex: (id: string) => request<RagDocument>(`/documents/${id}/reindex`, { method: "POST" }),
  reindexAll: (organizationId?: string) =>
    request<{ queued: number }>("/documents/reindex", { method: "POST", query: { organization_id: organizationId } }),
  download: (id: string) => downloadBlob(`/documents/${id}/file`),
  search: (query: string, organizationId?: string, topK = 8) =>
    request<{ query: string; results: RagPassage[] }>("/documents/search", {
      method: "POST",
      body: { query, top_k: topK, organization_id: organizationId },
    }),
  ask: (question: string, history: { role: "user" | "assistant"; content: string }[], organizationId?: string) =>
    request<RagAnswer>("/documents/ask", { method: "POST", body: { question, history, organization_id: organizationId } }),
};

// ---- Product tour ---------------------------------------------------------
export type TourRole = "admin" | "manager" | "employee";
export interface TourStep { id?: string; position?: number; target: string; title: string; message: string; enabled?: boolean; page?: string; selector?: string }
export interface TourConfig { role: TourRole; enabled: boolean; steps: TourStep[]; updated_at?: string | null }
export interface TourMine { show: boolean; user_enabled: boolean; role: string; steps: TourStep[] }

export const tourApi = {
  /** The signed-in user's tour (show=false when off, empty, or for the superuser). */
  /** `replay` ignores the user's own off switch: they asked to see the tour again. */
  me: (replay = false) => request<TourMine>("/tour/me", { query: { replay: replay || undefined } }),
  /** The user's own "show the tour when I sign in" switch (profile). */
  setMine: (enabled: boolean) => request<TourMine>("/tour/me", { method: "PUT", body: { enabled } }),
  /** Superuser: all three role tours. */
  config: () => request<TourConfig[]>("/tour/config"),
  saveRole: (role: TourRole, enabled: boolean, steps: TourStep[]) =>
    request<TourConfig>(`/tour/config/${role}`, {
      method: "PUT",
      body: { enabled, steps: steps.map(({ target, title, message, enabled, page, selector }) => ({ target, title, message, enabled: enabled !== false, page: page || "", selector: selector || "" })) },
    }),
};

/** Anyone can run their tour again; the launcher in AppShell listens for this. */
export const TOUR_REPLAY_EVENT = "tsheet:tour-replay";
export function requestTourReplay() { window.dispatchEvent(new CustomEvent(TOUR_REPLAY_EVENT)); }

/** sessionStorage flag set by a fresh sign-in; ProductTour consumes it once. */
export const TOUR_PENDING_KEY = "tsheet.tour.pending";
export function markTourPending() { try { sessionStorage.setItem(TOUR_PENDING_KEY, "1"); } catch { /* private mode */ } }
export function takeTourPending(): boolean {
  try { const v = sessionStorage.getItem(TOUR_PENDING_KEY); sessionStorage.removeItem(TOUR_PENDING_KEY); return v === "1"; } catch { return false; }
}
