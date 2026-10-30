// Leave Calendar API: thin wrappers over the shared client in api.ts (auth, token refresh, base URL).
import { leavesApi } from "./api";
import type { BalanceItem, ImportPreview, ImportResult, Leave, LeaveDraft } from "./leaveUtils";

export const listLeaves = (from: string, to: string) => leavesApi.list(from, to) as Promise<Leave[]>;
export const getBalance = (year: number) => leavesApi.balance(year) as Promise<BalanceItem[]>;
export const createLeave = (body: Omit<LeaveDraft, "reason"> & { reason: string | null }) =>
  leavesApi.create(body) as Promise<Leave>;
export const deleteLeave = (id: string) => leavesApi.remove(id);
export const previewImport = (file: File) => leavesApi.previewImport(file) as Promise<ImportPreview>;
export const commitImport = (file: File) => leavesApi.commitImport(file) as Promise<ImportResult>;

export async function downloadTemplate(): Promise<void> {
  const blob = await leavesApi.importTemplate();
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: "leave-import-template.xlsx" });
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
