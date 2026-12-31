// API calls for a project's approval hierarchy. Uses only what api.ts already exports (API_BASE, tokenStore, ApiError).
import { API_BASE, ApiError, tokenStore, type TokenPair } from "./api";

/** One person who can approve at a level. */
export interface ApproverUser {
  id: string;
  full_name: string;
  email: string | null;
}

/** Level 1 first. levels[0] = Level 1. */
export type ApprovalLevels = ApproverUser[][];

interface LevelOut {
  level: number;
  approvers: { user_id: string; full_name: string; email: string | null }[];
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

async function call<T>(path: string, method = "GET", body?: unknown, retried = false): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = tokenStore.getAccess();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  if (res.status === 401 && !retried) {
    if (!refreshing) refreshing = refreshTokens().finally(() => (refreshing = null));
    if (await refreshing) return call<T>(path, method, body, true);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = (data as { error?: { message?: string; code?: string; request_id?: string } })?.error ?? {};
    throw new ApiError(err.message || res.statusText || "Something went wrong.", err.code || "HTTP_ERROR", res.status, err.request_id);
  }
  return data as T;
}

const toLevels = (out: LevelOut[]): ApprovalLevels =>
  [...out].sort((a, b) => a.level - b.level).map((l) => l.approvers.map((a) => ({ id: a.user_id, full_name: a.full_name, email: a.email })));

export const approvalApi = {
  get: async (projectId: string): Promise<ApprovalLevels> => toLevels(await call<LevelOut[]>(`/projects/${projectId}/approvers`)),
  set: async (projectId: string, levels: ApprovalLevels): Promise<ApprovalLevels> =>
    toLevels(await call<LevelOut[]>(`/projects/${projectId}/approvers`, "PUT", { levels: levels.map((l) => ({ user_ids: l.map((u) => u.id) })) })),
  /** Is the signed-in user named as an approver on any project? (Decides whether an employee sees the Approvals menu.) */
  isApprover: async (): Promise<boolean> => (await call<{ is_approver: boolean }>("/timesheets/approver-status")).is_approver === true,
  /** Approve only one project's part of a timesheet (leaves the other projects you approve for pending). */
  approveProject: (timesheetId: string, projectId: string, comment?: string) =>
    call<unknown>(`/timesheets/${timesheetId}/approve`, "POST", { comment: comment || null, project_id: projectId }),
};

/** What the server adds to a timesheet that is routed through project approvers. */
export interface ApprovalStep {
  id: string;
  project_id: string | null;
  project_name: string | null;
  level: number;
  status: "pending" | "approved" | "skipped" | "rejected" | "cancelled";
  approver_ids: string[];
  approvers: string[];
  acted_by_name: string | null;
  acted_at: string | null;
  comment: string | null;
  is_current: boolean;
}
export interface ApprovalInfo {
  approval_steps?: ApprovalStep[];
  can_review?: boolean | null;
  awaiting?: string | null;
}
