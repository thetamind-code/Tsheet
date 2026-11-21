// Create User — superuser-only card shown above the role list on the Assign
// Role page. Two ways in: add a single user with the form, or bulk-import
// many from an .xlsx filled in from a downloadable template.
//
// There's no email-invite flow, so when a password is left blank the server
// generates a temporary one and returns it ONCE; this card shows it (with
// copy / download) right after creation. Creating an account doesn't give it
// a license seat — that's still done on the Activation Codes page.
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Panel, PlusIcon } from "../lib/ui";
import {
  ApiError,
  authApi,
  usersApi,
  type OrganizationOut,
  type User,
  type UserImportOut,
} from "../lib/api";
import { emailProblem, passwordProblem, personNameProblem } from "../lib/inputGuard";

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

function csvCell(v: string | null | undefined) {
  const s = v ?? "";
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export default function CreateUserPanel({ managers, onCreated, isSuperuser = false, orgs = [] }: { managers: User[]; onCreated: () => void; isSuperuser?: boolean; orgs?: OrganizationOut[] }) {
  const [mode, setMode] = useState<Mode>("single");

  return (
    <Panel
      title="Create user"
      subtitle="Add one person, or import many at once from a spreadsheet. New users need a license seat before they can sign in (it can be assigned as they are created)."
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
              {m === "single" ? "Single user" : "Bulk import (.xlsx)"}
            </button>
          ))}
        </div>
      }
    >
      <div className="p-5">
        {mode === "single" ? <SingleUserForm managers={managers} onCreated={onCreated} isSuperuser={isSuperuser} orgs={orgs} /> : <BulkImport onCreated={onCreated} />}
      </div>
    </Panel>
  );
}

const roleText = (u: User) => (u.role === "admin" ? "Admin" : "Manager");

/** "Reports to": a search box. Type a name or email to narrow the list; you must pick someone from it. */
function ReportsToPicker({
  options, value, onChange, onCleared, invalid, className,
}: { options: User[]; value: string; onChange: (id: string) => void; onCleared: () => void; invalid: boolean; className: string }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const listRef = useRef<HTMLUListElement>(null);
  const selected = options.find((o) => o.id === value) ?? null;
  const labelOf = (u: User) => `${u.full_name} (${roleText(u)})`;

  const matches = useMemo(() => {
    const q = text.trim().toLowerCase();
    const hit = q ? options.filter((o) => `${o.full_name} ${o.email} ${roleText(o)}`.toLowerCase().includes(q)) : options;
    return [...hit].sort((x, y) => (x.role === y.role ? x.full_name.localeCompare(y.full_name) : x.role === "admin" ? -1 : 1));
  }, [options, text]);

  useEffect(() => {
    listRef.current?.children[active]?.scrollIntoView?.({ block: "nearest" });
  }, [active, open]);

  function choose(u: User) {
    onChange(u.id);
    setText("");
    setOpen(false);
  }

  return (
    <div className="relative" onBlur={() => { setOpen(false); setText(""); }}>
      <input
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-required="true"
        aria-invalid={invalid}
        aria-activedescendant={open && matches[active] ? `${listId}-${matches[active].id}` : undefined}
        autoComplete="off"
        value={open ? text : selected ? labelOf(selected) : ""}
        placeholder={open && selected ? labelOf(selected) : "Search a Manager or Admin…"}
        onFocus={() => { setOpen(true); setText(""); setActive(Math.max(0, matches.findIndex((m) => m.id === value))); }}
        onChange={(e) => { setText(e.target.value); setOpen(true); setActive(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive((i) => Math.min(i + 1, Math.max(0, matches.length - 1))); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)); }
          else if (e.key === "Enter") { if (open && matches[active]) { e.preventDefault(); choose(matches[active]); } }
          else if (e.key === "Escape") { setOpen(false); setText(""); }
        }}
        className={`${className} pr-8`}
      />
      {selected && !open && (
        <button
          type="button"
          aria-label="Clear Reports to"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => { onChange(""); onCleared(); }}
          className="absolute right-2 top-1/2 -translate-y-1/2 mt-0.5 text-ink-faint hover:text-ink text-base leading-none"
        >
          ×
        </button>
      )}
      {open && (
        <ul
          id={listId}
          ref={listRef}
          role="listbox"
          className="absolute z-30 left-0 right-0 mt-1 max-h-60 overflow-auto rounded-md border border-line bg-surface shadow-lg py-1"
        >
          {matches.length === 0 && <li className="px-3 py-2 text-sm text-ink-soft">No Manager or Admin matches “{text.trim()}”.</li>}
          {matches.map((m, i) => (
            <li
              key={m.id}
              id={`${listId}-${m.id}`}
              role="option"
              aria-selected={m.id === value}
              onMouseDown={(e) => { e.preventDefault(); choose(m); }}
              onMouseEnter={() => setActive(i)}
              className={`flex items-center justify-between gap-3 px-3 py-2 text-sm cursor-pointer ${i === active ? "bg-paper" : ""}`}
            >
              <span className="min-w-0">
                <span className={`block truncate text-ink ${m.id === value ? "font-semibold" : ""}`}>{m.full_name}</span>
                <span className="block truncate text-[11px] text-ink-soft">{m.email}</span>
              </span>
              <span className="flex-shrink-0 rounded border border-line px-1.5 text-[10px] text-ink-soft">{roleText(m)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SingleUserForm({ managers, onCreated, isSuperuser, orgs }: { managers: User[]; onCreated: () => void; isSuperuser: boolean; orgs: OrganizationOut[] }) {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"employee" | "manager" | "admin">("employee");
  const [orgId, setOrgId] = useState("");
  const [managerId, setManagerId] = useState("");
  const [reportsCleared, setReportsCleared] = useState(false); // the person emptied "Reports to" themselves: don't refill it
  const [meId, setMeId] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [assignLicense, setAssignLicense] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ name: string; email: string; tempPassword: string | null; license: { ok: boolean; message: string } | null } | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    authApi.me().then((u) => setMeId(u.id)).catch(() => {});
  }, []);

  // "Reports to" starts as the Admin of this organization: the signed-in Admin, or the organization's Admin. The
  // superuser belongs to no organization, so nothing is filled in for them.
  const defaultAdminId = useMemo(() => {
    if (isSuperuser) return "";
    const admins = managers.filter((m) => m.role === "admin");
    return (admins.find((a) => a.id === meId) ?? [...admins].sort((x, y) => x.full_name.localeCompare(y.full_name))[0])?.id ?? "";
  }, [managers, isSuperuser, meId]);
  const isAdminRole = role === "admin";
  useEffect(() => {
    if (!isAdminRole && !managerId && !reportsCleared && defaultAdminId) setManagerId(defaultAdminId);
  }, [defaultAdminId, isAdminRole, managerId, reportsCleared]);

  // Typed text is checked as people type (the server checks again).
  const nameProblem = fullName ? personNameProblem(fullName, "Full name") : null;
  const emailProb = email ? emailProblem(email) : null;
  const passwordProb = passwordProblem(password);
  const valid =
    !!fullName.trim() && !nameProblem && !!email.trim() && !emailProb && !passwordProb && (isAdminRole ? !!orgId : !!managerId);

  async function submit() {
    if (!valid) return;
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const res = await usersApi.create({
        full_name: fullName.trim(),
        email: email.trim(),
        role,
        manager_id: isAdminRole ? undefined : managerId,
        organization_id: isAdminRole ? orgId : undefined,
        password: password || undefined,
        assign_license: assignLicense,
      });
      setDone({
        name: res.user.full_name,
        email: res.user.email,
        tempPassword: res.temporary_password,
        license: res.license_message ? { ok: !!res.license_assigned, message: res.license_message } : null,
      });
      setFullName("");
      setEmail("");
      setRole("employee");
      setManagerId(""); // refilled with the organization's Admin
      setReportsCleared(false);
      setOrgId("");
      setPassword("");
      onCreated();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create that user.");
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked — the password is visible to copy by hand */
    }
  }

  const field = (bad: boolean) =>
    `mt-1 w-full h-9 px-2.5 rounded-md border text-sm text-ink bg-surface focus:outline-none ${bad ? "border-danger focus:border-danger" : "border-line focus:border-primary"}`;
  const label = "text-[11px] font-medium text-ink-soft";
  const hint = "mt-1 text-[11px] text-ink-faint";
  const err = "mt-1 text-[11px] text-danger";
  const star = <span className="text-danger"> *</span>;

  return (
    <div className="space-y-4">
      <div className="grid sm:grid-cols-2 gap-3">
        <div>
          <label className={label} htmlFor="cu-name">Full name{star}</label>
          <input id="cu-name" value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Jane Doe" autoComplete="off" aria-required="true" aria-invalid={!!nameProblem} className={field(!!nameProblem)} />
          {nameProblem ? <p className={err}>{nameProblem}</p> : <p className={hint}>Letters, numbers, spaces and . &amp; _ - &apos; only.</p>}
        </div>
        <div>
          <label className={label} htmlFor="cu-email">Email{star}</label>
          <input id="cu-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="jane.doe@company.com" autoComplete="off" aria-required="true" aria-invalid={!!emailProb} className={field(!!emailProb)} />
          {emailProb && <p className={err}>{emailProb}</p>}
        </div>
        <div>
          <label className={label} htmlFor="cu-role">Access level</label>
          <select id="cu-role" value={role} onChange={(e) => setRole(e.target.value as "employee" | "manager" | "admin")} className={field(false)}>
            <option value="employee">Employee</option>
            <option value="manager">Manager</option>
            {isSuperuser && <option value="admin">Admin</option>}
          </select>
        </div>
        {isAdminRole && isSuperuser ? (
        <div>
          <label className={label} htmlFor="cu-org">Organization{star}</label>
          <select id="cu-org" value={orgId} onChange={(e) => setOrgId(e.target.value)} required aria-required="true" className={field(false)}>
            <option value="">Select an organization…</option>
            {orgs.filter((o) => o.is_active !== false).map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
          {orgs.length === 0 && <p className="mt-1 text-[11px] text-warning">Create an organization first.</p>}
        </div>
        ) : (
        <div>
          <label className={label} htmlFor="cu-reports">Reports to{star}</label>
          <ReportsToPicker
            options={managers}
            value={managerId}
            onChange={setManagerId}
            onCleared={() => setReportsCleared(true)}
            invalid={false}
            className={field(false)}
          />
          {managers.length === 0 && (
            <p className="mt-1 text-[11px] text-warning">There is no Manager or Admin to choose from yet.</p>
          )}
        </div>
        )}
        <div className="sm:col-span-2">
          <label className={label} htmlFor="cu-pw">Password</label>
          <input
            id="cu-pw"
            type="text"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Leave blank to generate a strong temporary password"
            autoComplete="off"
            aria-invalid={!!passwordProb}
            className={field(!!passwordProb)}
          />
          {passwordProb ? (
            <p className={err}>{passwordProb} A password needs 10+ characters with upper &amp; lower case, a number and a symbol.</p>
          ) : (
            <p className={hint}>Optional. If you set one: 10+ characters with upper &amp; lower case, a number and a symbol.</p>
          )}
        </div>
        <label className="sm:col-span-2 flex items-start gap-2 text-sm text-ink cursor-pointer">
          <input
            type="checkbox"
            checked={assignLicense}
            onChange={(e) => setAssignLicense(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-primary"
          />
          <span>
            Assign a license seat now
            <span className="block text-[11px] text-ink-soft">
              Only if your organization has a valid license with a free seat; otherwise the user is created without one.
            </span>
          </span>
        </label>
      </div>

      <div className="flex items-center gap-3">
        <button
          onClick={submit}
          disabled={busy || !valid}
          className="h-9 px-4 inline-flex items-center gap-1.5 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
        >
          <PlusIcon size={12} />
          {busy ? "Creating…" : "Create user"}
        </button>
        {error && <p className="text-sm text-danger">{error}</p>}
      </div>

      {done && (
        <div className="rounded-md border border-success/30 bg-success-bg px-4 py-3 text-sm space-y-1">
          <p className="font-semibold text-success">
            Created {done.name} ({done.email})
          </p>
          {done.tempPassword ? (
            <div className="flex flex-wrap items-center gap-2 text-xs text-ink-soft">
              Temporary password (shown once):
              <code className="font-mono text-ink bg-surface border border-line rounded px-1.5 py-0.5">{done.tempPassword}</code>
              <button onClick={() => copy(done.tempPassword!)} className="font-medium text-primary hover:text-primary-hover">
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          ) : (
            <p className="text-xs text-ink-soft">They can sign in with the password you set{done.license?.ok ? "." : ", once they have a license seat."}</p>
          )}
          {done.license && (
            <p className={`text-xs font-medium ${done.license.ok ? "text-success" : "text-warning"}`}>{done.license.message}</p>
          )}
        </div>
      )}
    </div>
  );
}

function BulkImport({ onCreated }: { onCreated: () => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<UserImportOut | null>(null);

  async function getTemplate(format: "xlsx" | "csv") {
    setError(null);
    try {
      downloadFile(`tsheet-user-import-template.${format}`, await usersApi.importTemplate(format));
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
      const res = await usersApi.importXlsx(file);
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

  function downloadResults() {
    if (!result) return;
    const lines = [["Row", "Full Name", "Email", "Access Level", "Status", "Temporary Password", "License", "Error"].join(",")];
    for (const r of result.results) {
      lines.push(
        [String(r.row), csvCell(r.full_name), csvCell(r.email), csvCell(r.role), r.status, csvCell(r.temporary_password), csvCell(r.license_message), csvCell(r.error)].join(",")
      );
    }
    downloadFile("tsheet-import-results.csv", new Blob([lines.join("\n")], { type: "text/csv" }));
  }

  return (
    <div className="space-y-4">
      <ol className="text-xs text-ink-soft space-y-1 list-decimal pl-4">
        <li>
          Download the template and fill one user per row.{" "}
          <button onClick={() => getTemplate("xlsx")} className="font-medium text-ink underline hover:text-primary">
            Download template (.xlsx)
          </button>
          {" or "}
          <button onClick={() => getTemplate("csv")} className="font-medium text-ink underline hover:text-primary">
            (.csv)
          </button>
        </li>
        <li>
          Columns match the Create user form: Full Name, Email and Reports To (the Manager or Admin's email) are required; Access Level (Employee or Manager),
          Password (blank = generated) and Assign License (Yes or No, blank = Yes) are optional. Full Name may use letters, numbers, spaces and . &amp; _ - &apos; only.
        </li>
        <li>Upload the saved .xlsx or .csv file below — up to 500 users at a time.</li>
      </ol>

      <div className="flex flex-wrap items-center gap-3">
        <input
          ref={fileRef}
          type="file"
          accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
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
          {busy ? "Importing…" : "Import users"}
        </button>
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}

      {result && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-ink">
              <span className="font-semibold text-success">{result.created} created</span>
              {result.failed > 0 && <span className="font-semibold text-danger"> · {result.failed} failed</span>}
            </p>
            <button onClick={downloadResults} className="text-xs font-medium text-primary hover:text-primary-hover">
              Download results (.csv{result.results.some((r) => r.temporary_password) ? ", includes temporary passwords" : ""})
            </button>
          </div>
          <div className="max-h-64 overflow-y-auto rounded-md border border-line">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-paper text-ink-faint text-left">
                <tr>
                  <th className="px-3 py-2 font-medium w-12">Row</th>
                  <th className="px-3 py-2 font-medium">User</th>
                  <th className="px-3 py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {result.results.map((r) => (
                  <tr key={r.row}>
                    <td className="px-3 py-2 text-ink-faint">{r.row}</td>
                    <td className="px-3 py-2 text-ink">
                      {r.full_name || "—"} <span className="text-ink-soft">· {r.email || "no email"}</span>
                    </td>
                    <td className="px-3 py-2">
                      {r.status === "created" ? (
                        <span className="text-success">
                          Created
                          {r.temporary_password && (
                            <>
                              {" "}
                              · <code className="font-mono text-ink">{r.temporary_password}</code>
                            </>
                          )}
                          {r.license_message && (
                            <span className={`block text-[11px] ${r.license_assigned ? "text-success" : "text-warning"}`}>{r.license_message}</span>
                          )}
                        </span>
                      ) : (
                        <span className="text-danger">{r.error}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {result.results.some((r) => r.temporary_password) && (
            <p className="text-[11px] text-ink-faint">Temporary passwords are shown only now — download the results file to keep them.</p>
          )}
        </div>
      )}
    </div>
  );
}
