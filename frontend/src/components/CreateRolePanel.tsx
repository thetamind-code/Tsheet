// Create Position — its own page (Timesheet Setup > Project Roles). Define one custom role with the form, or bulk-import many from an
// .xlsx filled in from a downloadable template. A custom role is a label that
// carries an access level (Employee or Manager); Admin and Superuser can't be created
// here (the server rejects it too).
import { useEffect, useRef, useState } from "react";
import { Panel, PlusIcon, XIcon } from "../lib/ui";
import { ApiError, organizationsApi, rolesApi, type OrganizationOut, type RoleImportOut, type RoleOut } from "../lib/api";

type Mode = "single" | "bulk";

function downloadFile(name: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function CreateRolePanel({
  roles,
  onChanged,
  isSuperuser = false,
}: {
  roles: RoleOut[];
  onChanged: () => void;
  isSuperuser?: boolean;
}) {
  const [mode, setMode] = useState<Mode>("single");
  // Superuser only: which organization a role belongs to (org admins' roles always go to their own).
  const [orgs, setOrgs] = useState<OrganizationOut[]>([]);
  useEffect(() => {
    if (isSuperuser) organizationsApi.list().then(setOrgs).catch(() => {});
  }, [isSuperuser]);

  async function moveToOrg(role: RoleOut, orgId: string) {
    setBusyId(role.id);
    setError(null);
    try {
      await rolesApi.setOrganization(role.id, orgId || null);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't change that role's organization.");
    } finally {
      setBusyId(null);
    }
  }
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function remove(role: RoleOut) {
    const note = role.user_count > 0 ? ` ${role.user_count} user(s) will lose this label but keep their access level.` : "";
    if (!confirm(`Delete the "${role.name}" role?${note}`)) return;
    setBusyId(role.id);
    setError(null);
    try {
      await rolesApi.remove(role.id);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't delete that role.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Panel
      title="Project Position"
      subtitle="Define roles with the access they carry (Employee or Manager)."
      right={
        <div className="flex gap-1">
          {(["single", "bulk"] as Mode[]).map((m) => (
            <button
              key={m}
              onClick={() => setMode(m)}
              className={`px-3 h-8 rounded-md text-xs font-medium transition-colors ${
                mode === m ? "bg-primary text-primary-foreground" : "border border-line text-ink-soft hover:bg-paper hover:text-ink"
              }`}
            >
              {m === "single" ? "Single role" : "Bulk import (.xlsx)"}
            </button>
          ))}
        </div>
      }
    >
      <div className="p-5 space-y-5">
        {mode === "single" ? <SingleRoleForm onCreated={onChanged} orgs={isSuperuser ? orgs : null} /> : <BulkRoleImport onCreated={onChanged} />}

        <div className="border-t border-line pt-4">
          <p className="text-xs font-semibold text-ink mb-2">Your roles ({roles.length})</p>
          {error && <p className="text-xs text-danger mb-2">{error}</p>}
          {roles.length === 0 ? (
            <p className="text-xs text-ink-faint">No custom roles yet. Employee and Manager access levels are built in.</p>
          ) : (
            <div className="divide-y divide-line rounded-md border border-line">
              {roles.map((r) => (
                <div key={r.id} className="flex items-center gap-3 px-3 py-2">
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-ink truncate">
                      {r.position_code && <span className="mr-2 font-mono text-[11px] font-semibold text-ink-soft">{r.position_code}</span>}
                      {r.name}
                    </p>
                    {r.description && <p className="text-xs text-ink-soft truncate">{r.description}</p>}
                  </div>
                  {isSuperuser && (
                    <select
                      value={r.organization_id ?? ""}
                      onChange={(e) => moveToOrg(r, e.target.value)}
                      disabled={busyId === r.id}
                      aria-label={`Organization of ${r.name}`}
                      className="h-7 max-w-[10rem] px-1.5 rounded-md border border-line text-xs bg-surface text-ink"
                    >
                      <option value="">No organization yet</option>
                      {orgs.map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.name}
                        </option>
                      ))}
                    </select>
                  )}
                  <span className="text-[11px] text-ink-soft capitalize border border-line rounded-sm px-1.5 py-0.5">{r.base_role} access</span>
                  <span className="text-[11px] text-ink-faint w-16 text-right">{r.user_count} user{r.user_count === 1 ? "" : "s"}</span>
                  <button
                    onClick={() => remove(r)}
                    disabled={busyId === r.id}
                    className="text-ink-faint hover:text-danger p-0.5"
                    aria-label={`Delete ${r.name}`}
                  >
                    <XIcon size={12} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </Panel>
  );
}

function SingleRoleForm({ onCreated, orgs }: { onCreated: () => void; orgs: OrganizationOut[] | null }) {
  const [orgId, setOrgId] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [nextCode, setNextCode] = useState("");
  const [baseRole, setBaseRole] = useState<"employee" | "manager">("employee");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function submit() {
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const r = await rolesApi.create(name.trim(), baseRole, description.trim() || undefined, orgs ? orgId || null : null);
      setDone(`Created the "${r.name}" position${r.position_code ? ` (${r.position_code})` : ""}.`);
      setName("");
      setDescription("");
      setBaseRole("employee");
      setOrgId("");
      setCodeTick((t) => t + 1);
      onCreated();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create that role.");
    } finally {
      setBusy(false);
    }
  }

  const input = "mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";
  const label = "text-[11px] font-medium text-ink-soft";
  // The code is generated (POS-<Org Code>-0001): refreshed when the organization changes and after each create.
  const [codeTick, setCodeTick] = useState(0);
  useEffect(() => {
    rolesApi.nextCode(orgId || null).then((n) => setNextCode(n.position_code)).catch(() => setNextCode(""));
  }, [orgId, codeTick]);

  return (
    <div className="space-y-4">
      <div className="grid sm:grid-cols-[1fr_2fr_1fr] gap-3">
        <div>
          <label className={label}>Position code</label>
          <input value={nextCode} readOnly aria-readonly placeholder="Generated automatically" className={`${input} font-mono bg-line/40 text-ink-soft cursor-not-allowed focus:outline-none`} />
        </div>
        <div>
          <label className={label}>Role name *</label>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Team Lead" className={input} />
        </div>
        <div>
          <label className={label}>Access level</label>
          <select value={baseRole} onChange={(e) => setBaseRole(e.target.value as "employee" | "manager")} className={input}>
            <option value="employee">Employee access</option>
            <option value="manager">Manager access</option>
          </select>
        </div>
        {orgs && (
          <div className="sm:col-span-2">
            <label className={label}>Organization</label>
            <select value={orgId} onChange={(e) => setOrgId(e.target.value)} className={input}>
              <option value="">No organization yet (assign later)</option>
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="sm:col-span-2">
          <label className={label}>Description (optional)</label>
          <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What this role is for" className={input} />
        </div>
      </div>
      <div className="flex items-center gap-3">
        <button
          onClick={submit}
          disabled={busy || !name.trim()}
          className="h-9 px-4 inline-flex items-center gap-1.5 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
        >
          <PlusIcon size={12} />
          {busy ? "Creating…" : "Create role"}
        </button>
        {error && <p className="text-sm text-danger">{error}</p>}
        {done && <p className="text-sm text-success">{done}</p>}
      </div>
    </div>
  );
}

function BulkRoleImport({ onCreated }: { onCreated: () => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RoleImportOut | null>(null);

  async function getTemplate() {
    setError(null);
    try {
      downloadFile("tsheet-role-import-template.xlsx", await rolesApi.importTemplate());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't download the template.");
    }
  }

  async function runImport() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await rolesApi.importXlsx(file);
      setResult(res);
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      if (res.created > 0) onCreated();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't import that file.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <ol className="text-xs text-ink-soft space-y-1 list-decimal pl-4">
        <li>
          Download the template and fill one role per row.{" "}
          <button onClick={getTemplate} className="font-medium text-primary hover:text-primary-hover underline">
            Download template (.xlsx)
          </button>
        </li>
        <li>Columns: Role Name is required; Description and Access Level (employee / manager) are optional.</li>
        <li>Upload the saved file below — up to 200 roles at a time. Admin and superuser roles are rejected.</li>
      </ol>
      <div className="flex flex-wrap items-center gap-3">
        <input
          ref={fileRef}
          type="file"
          accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setResult(null);
          }}
          className="text-xs text-ink-soft file:mr-3 file:h-8 file:px-3 file:rounded-md file:border file:border-line file:bg-surface file:text-xs file:font-medium file:text-ink hover:file:bg-paper"
        />
        <button
          onClick={runImport}
          disabled={busy || !file}
          className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
        >
          {busy ? "Importing…" : "Import roles"}
        </button>
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}

      {result && (
        <div className="space-y-2">
          <p className="text-sm">
            <span className="font-semibold text-success">{result.created} created</span>
            {result.failed > 0 && <span className="font-semibold text-danger"> · {result.failed} failed</span>}
          </p>
          <div className="max-h-56 overflow-y-auto rounded-md border border-line">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-paper text-ink-faint text-left">
                <tr>
                  <th className="px-3 py-2 font-medium w-12">Row</th>
                  <th className="px-3 py-2 font-medium">Role</th>
                  <th className="px-3 py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {result.results.map((r) => (
                  <tr key={r.row}>
                    <td className="px-3 py-2 text-ink-faint">{r.row}</td>
                    <td className="px-3 py-2 text-ink">
                      {r.name || "—"} <span className="text-ink-soft capitalize">· {r.base_role}</span>
                    </td>
                    <td className="px-3 py-2">{r.status === "created" ? <span className="text-success">Created</span> : <span className="text-danger">{r.error}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
