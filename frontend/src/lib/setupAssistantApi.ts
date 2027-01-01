// API for the setup assistant chat. Uses only what api.ts already exports (API_BASE, tokenStore, ApiError).
// The assistant only talks and proposes; every record is created here through the same endpoints the normal screens use,
// as the signed-in user, so permissions, organizations and licences behave exactly as they do there.
import { API_BASE, ApiError, tokenStore, type TokenPair } from "./api";

export interface SetupField {
  key: string;
  label: string;
  type: "text" | "number" | "date" | "select";
  value: string | number;
  required: boolean;
  /** "body": a key of the request body. "last_bill_code": a key of the last line in body.bill_codes. */
  target: "body" | "last_bill_code";
  options?: string[][];
}
export interface SetupProposal {
  kind: string;
  title: string;
  summary: string[][];
  fields: SetupField[];
  request: { method: "POST" | "PUT"; path: string; body: unknown };
}
export interface SetupEvent {
  type: "created" | "cancelled" | "failed";
  kind?: string;
  result?: unknown;
  /** The body that was really sent (the user may have edited the proposal). */
  request_body?: unknown;
  error?: string;
}
export interface SetupContext {
  projects: unknown[];
  positions: unknown[];
  bill_codes: unknown[];
  users: unknown[];
  organizations: unknown[];
}
export interface SetupTurn {
  reply: string;
  state: Record<string, unknown>;
  proposal: SetupProposal | null;
  execute: boolean;
  quick_replies: string[];
  engine: string;
  finished: boolean;
}

let refreshing: Promise<boolean> | null = null;
async function refreshTokens(): Promise<boolean> {
  const refresh_token = tokenStore.getRefresh();
  if (!refresh_token) return false;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token }) });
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
    const detail = (data as { detail?: unknown }).detail;
    const msg = err.message || (typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join("; ") : "") || res.statusText || "Something went wrong.";
    throw new ApiError(msg, err.code || "HTTP_ERROR", res.status, err.request_id);
  }
  return data as T;
}

const ALLOWED = [/^\/projects(\/[\w-]+\/(bill-codes|approvers|tasks))?$/, /^\/setup-assistant\/projects\/[\w-]+\/(positions|bill-codes)$/, /^\/users$/, /^\/assignments$/];

/** Lists the assistant needs to match names (best effort: a list the user may not see just comes back empty). */
export async function loadContext(isSuperuser: boolean): Promise<SetupContext> {
  const safe = <T,>(p: Promise<T>): Promise<T | []> => p.catch(() => []);
  const [projects, positions, codes, users, orgs] = await Promise.all([
    safe(call<unknown[]>("/projects")),
    safe(call<unknown[]>("/roles")),
    safe(call<unknown[]>("/bill-codes/available")),
    safe(call<unknown[]>("/users")),
    isSuperuser ? safe(call<unknown[]>("/organizations")) : Promise.resolve([] as unknown[]),
  ]);
  const pick = (rows: unknown[], keys: string[]) => (rows as Record<string, unknown>[]).map((r) => Object.fromEntries(keys.map((k) => [k, r[k]])));
  return {
    projects: pick(projects as unknown[], ["id", "name", "start_date", "end_date", "manager_id", "project_code"]),
    positions: pick(positions as unknown[], ["id", "name"]),
    bill_codes: pick(codes as unknown[], ["id", "code", "description"]),
    users: pick(users as unknown[], ["id", "full_name", "email", "role"]),
    organizations: pick(orgs as unknown[], ["id", "name"]),
  };
}

export const setupAssistantApi = {
  turn: (body: { message?: string; state: Record<string, unknown> | null; event?: SetupEvent; context: SetupContext }) =>
    call<SetupTurn>("/setup-assistant/turn", "POST", { message: body.message ?? "", state: body.state, event: body.event ?? null, context: body.context }),
  /** Runs one proposal as the signed-in user. Only the endpoints the assistant builds are allowed. */
  run: (p: SetupProposal, body: unknown = p.request.body) => {
    if (!ALLOWED.some((re) => re.test(p.request.path))) throw new ApiError("That request isn't allowed here.", "BLOCKED", 400);
    return call<unknown>(p.request.path, p.request.method, body);
  },
};

/** Puts the values the user typed on the card into a copy of the request body. Blank optional values are left out. */
export function bodyWithEdits(p: SetupProposal, values: Record<string, string>): unknown {
  const body = JSON.parse(JSON.stringify(p.request.body ?? {})) as Record<string, unknown>;
  const lines = Array.isArray(body.bill_codes) ? (body.bill_codes as Record<string, unknown>[]) : [];
  for (const f of p.fields ?? []) {
    const target = f.target === "last_bill_code" ? lines[lines.length - 1] : body;
    if (!target) continue;
    const raw = (values[f.key] ?? String(f.value ?? "")).trim();
    if (raw === "") {
      if (f.target === "last_bill_code") target[f.key] = null;
      else delete target[f.key];
    } else {
      target[f.key] = f.type === "number" ? Number(raw) : raw;
    }
  }
  if (p.kind === "project_bill_codes" && lines.length) {
    const last = lines[lines.length - 1];
    last.overtime_enabled = Number(last.overtime_percent) > 0;
  }
  return body;
}

/** Why the card can't be created yet (empty required field, bad number, end before start), or null. */
export function proposalProblem(p: SetupProposal, values: Record<string, string>): string | null {
  const get = (k: string) => (values[k] ?? String(p.fields.find((f) => f.key === k)?.value ?? "")).trim();
  for (const f of p.fields ?? []) {
    const v = get(f.key);
    if (f.required && v === "") return `${f.label} is required.`;
    if (f.type === "number" && v !== "" && (!Number.isFinite(Number(v)) || Number(v) < 0)) return `${f.label} must be a number.`;
  }
  const s = get("start_date"), e = get("end_date") || get("due_date");
  if (s && e && e < s) return "The end date is before the start date.";
  return null;
}
