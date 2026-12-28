// API calls for free trials. Kept in its own file so it doesn't depend on anything private in api.ts:
// it only uses what api.ts already exports (API_BASE, tokenStore, ApiError).
import { API_BASE, ApiError, tokenStore, type TokenPair } from "./api";

export interface TrialSettings {
  enabled: boolean;
  allowed_days: number[];
  default_days: number;
  plan_key: string | null;
  default_seats: number;
  max_seats: number;
  sample_data: boolean;
}

export type TrialState = "pending" | "rejected" | "active" | "expired";

export interface TrialRequest {
  id: string;
  full_name: string;
  email: string;
  company: string;
  phone: string | null;
  team_size: number;
  message: string | null;
  status: "pending" | "approved" | "rejected";
  state: TrialState;
  requested_at: string;
  decided_at: string | null;
  decided_by_name: string | null;
  reject_reason: string | null;
  trial_days: number | null;
  seats: number | null;
  expires_on: string | null;
  days_left: number | null;
  organization_id: string | null;
  organization_name: string | null;
}

export interface TrialApproved {
  request: TrialRequest;
  email_sent: boolean;
  setup_link: string | null;
  sample_data: string | null;
  sample_data_ok: boolean | null;
}

export interface TrialPlan {
  key: string;
  name: string;
}

export interface TrialForm {
  full_name: string;
  email: string;
  company: string;
  phone?: string;
  team_size: number;
  message?: string;
  website?: string; // honeypot — left empty by real people
}

let refreshing: Promise<boolean> | null = null;

async function refreshTokens(): Promise<boolean> {
  const refresh_token = tokenStore.getRefresh();
  if (!refresh_token) return false;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token }),
    });
    if (!res.ok) return false;
    tokenStore.set((await res.json()) as TokenPair);
    return true;
  } catch {
    return false;
  }
}

async function call<T>(path: string, method = "GET", body?: unknown, auth = true, retried = false): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = tokenStore.getAccess();
  if (auth && token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  if (res.status === 204) return undefined as T;
  if (res.status === 401 && auth && !retried) {
    if (!refreshing) refreshing = refreshTokens().finally(() => (refreshing = null));
    if (await refreshing) return call<T>(path, method, body, auth, true);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = (data as any)?.error ?? {};
    throw new ApiError(err.message || res.statusText || "Something went wrong.", err.code || "HTTP_ERROR", res.status, err.request_id);
  }
  return data as T;
}

export const trialApi = {
  // Public — the landing page
  config: () => call<{ enabled: boolean }>("/public/trial-config", "GET", undefined, false),
  submit: (form: TrialForm) => call<{ message: string }>("/public/trial-requests", "POST", form, false),
  // Superuser
  getSettings: () => call<TrialSettings>("/trials/settings"),
  saveSettings: (s: TrialSettings) => call<TrialSettings>("/trials/settings", "PUT", s),
  plans: () => call<TrialPlan[]>("/trials/plans"),
  list: () => call<TrialRequest[]>("/trials/requests"),
  approve: (id: string, body: { days: number; seats: number; plan_key: string | null }) =>
    call<TrialApproved>(`/trials/requests/${id}/approve`, "POST", body),
  reject: (id: string, reason: string) => call<TrialRequest>(`/trials/requests/${id}/reject`, "POST", { reason: reason || null }),
  remove: (id: string) => call<void>(`/trials/requests/${id}`, "DELETE"),
};
