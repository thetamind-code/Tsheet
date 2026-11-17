// Organizations. The superuser adds and edits all organizations (name +
// description) and switches each Active / Inactive. An Admin sees only the ONE
// organization the superuser tied them to and can edit its name and description
// — no adding, no other organizations, no Active toggle. Projects are
// assigned to an organization on the Project Setup page, and the User
// Hierarchy can be filtered by organization. No delete on purpose: deactivate
// an organization instead so its projects stay meaningful. Every write is
// re-checked server-side (require_superuser).
import { useEffect, useMemo, useState } from "react";
import { FilterTabs, Panel, PlusIcon, SearchInput } from "../lib/ui";
import { ApiError, organizationsApi, type OrganizationOut } from "../lib/api";

function Toggle({ on, disabled, onChange, label }: { on: boolean; disabled?: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={`relative inline-flex h-5 w-9 flex-shrink-0 items-center rounded-full transition-colors disabled:opacity-50 ${on ? "bg-success" : "bg-line"}`}
    >
      <span className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${on ? "translate-x-4" : "translate-x-0.5"}`} />
    </button>
  );
}

const COLS = "sm:grid-cols-[14rem_6rem_1fr_5rem_7rem_6rem]";

export default function OrganizationsPage({ isSuperuser = true }: { isSuperuser?: boolean }) {
  const [orgs, setOrgs] = useState<OrganizationOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("All");
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  // Add form
  const [newName, setNewName] = useState("");
  const [newCode, setNewCode] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newActive, setNewActive] = useState(true);
  const [adding, setAdding] = useState(false);

  // Inline edit
  const [editId, setEditId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editCode, setEditCode] = useState("");
  const [editDesc, setEditDesc] = useState("");

  function reload() {
    organizationsApi
      .list(!isSuperuser)
      .then(setOrgs)
      .catch(() => setError("Couldn't load organizations."));
  }
  useEffect(reload, []);

  function replace(updated: OrganizationOut) {
    setOrgs((prev) => (prev ? prev.map((o) => (o.id === updated.id ? updated : o)) : prev));
  }

  async function add() {
    if (!newName.trim()) return;
    setAdding(true);
    setError(null);
    try {
      await organizationsApi.create(newName.trim(), newDesc.trim() || undefined, newActive, newCode.trim() || undefined);
      setNewName("");
      setNewCode("");
      setNewDesc("");
      setNewActive(true);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add that organization.");
    } finally {
      setAdding(false);
    }
  }

  async function toggle(o: OrganizationOut, next: boolean) {
    setBusyId(o.id);
    setError(null);
    try {
      replace(await organizationsApi.update(o.id, { is_active: next }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update that organization.");
    } finally {
      setBusyId(null);
    }
  }

  function startEdit(o: OrganizationOut) {
    setEditId(o.id);
    setEditName(o.name);
    setEditCode(o.code ?? "");
    setEditDesc(o.description ?? "");
  }

  async function saveEdit(o: OrganizationOut) {
    if (!editName.trim()) return;
    setBusyId(o.id);
    setError(null);
    try {
      // description is always sent so it can be cleared ("" → null server-side).
      // Only the superuser can rename an organization (its name is on licenses and payments).
      replace(await organizationsApi.update(o.id, isSuperuser ? { name: editName.trim(), ...(editCode.trim() && editCode.trim().toUpperCase() !== (o.code ?? "") ? { code: editCode.trim() } : {}), description: editDesc.trim() } : { description: editDesc.trim() }));
      setEditId(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't save that organization.");
    } finally {
      setBusyId(null);
    }
  }

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (orgs ?? [])
      .filter((o) => filter === "All" || (filter === "Active" ? o.is_active : !o.is_active))
      .filter((o) => !q || o.name.toLowerCase().includes(q) || (o.description ?? "").toLowerCase().includes(q));
  }, [orgs, filter, search]);

  const input = "mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";

  return (
    <div className="space-y-4 max-w-5xl">
      {isSuperuser && (
      <Panel title="Add an organization" subtitle="Projects belong to an organization; the User Hierarchy can be filtered by it. Deactivate instead of deleting.">
        <div className="p-5 flex flex-wrap items-end gap-3">
          <div className="w-60">
            <label className="text-[11px] font-medium text-ink-soft">Organization name *</label>
            <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Acme Corp" className={input} />
          </div>
          <div className="w-32">
            <label className="text-[11px] font-medium text-ink-soft" title="Prefix of this organization's project codes, e.g. ABC gives PRJ-ABC-0001">Code</label>
            <input
              value={newCode}
              onChange={(e) => setNewCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12))}
              placeholder="Auto"
              className={`${input} font-mono`}
            />
          </div>
          <div className="flex-1 min-w-[220px]">
            <label className="text-[11px] font-medium text-ink-soft">Description</label>
            <input
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && add()}
              placeholder="Optional"
              className={input}
            />
          </div>
          <div className="flex items-center gap-2 h-9">
            <Toggle on={newActive} onChange={setNewActive} label="New organization is active" />
            <span className="text-xs text-ink-soft">{newActive ? "Active" : "Inactive"}</span>
          </div>
          <button
            onClick={add}
            disabled={adding || !newName.trim()}
            className="h-9 px-4 inline-flex items-center gap-1.5 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50"
          >
            <PlusIcon size={12} />
            {adding ? "Adding…" : "Add"}
          </button>
        </div>
        {error && <div className="px-5 pb-4 text-sm text-danger">{error}</div>}
      </Panel>
      )}
      {!isSuperuser && error && <div className="text-sm text-danger px-1">{error}</div>}

      <Panel
        title={isSuperuser ? "Organizations" : "Your organization"}
        subtitle={isSuperuser ? undefined : "You can edit the details of the organization you're assigned to."}
        right={
          isSuperuser ? (
            <div className="flex flex-wrap items-center gap-2">
              <FilterTabs options={["All", "Active", "Inactive"]} value={filter} onChange={setFilter} />
              <SearchInput value={search} onChange={setSearch} placeholder="Search organizations" />
            </div>
          ) : undefined
        }
      >
        {!orgs && <div className="px-5 py-8 text-center text-sm text-ink-soft">Loading…</div>}
        {orgs && visible.length === 0 && (
          <div className="px-5 py-8 text-center text-sm text-ink-soft">
            {orgs.length === 0
              ? isSuperuser
                ? "No organizations yet — add the first one above."
                : "No organization is assigned to you yet. Ask the superuser to assign one on User & Access Setup."
              : "No organizations match."}
          </div>
        )}
        {orgs && visible.length > 0 && (
          <div className="divide-y divide-line">
            <div className={`hidden sm:grid ${COLS} gap-3 px-5 py-2 text-[11px] font-medium text-ink-faint`}>
              <span>Organization</span>
              <span title="Prefix of its project codes">Code</span>
              <span>Description</span>
              <span>Projects</span>
              <span>Status</span>
              <span />
            </div>
            {visible.map((o) => {
              const editing = editId === o.id;
              return (
                <div key={o.id} className={`grid ${COLS} items-center gap-3 px-5 py-3`}>
                  {editing ? (
                    <>
                      {isSuperuser ? (
                        <input value={editName} onChange={(e) => setEditName(e.target.value)} className="h-8 px-2 rounded-md border border-line text-sm bg-surface text-ink" />
                      ) : (
                        <span className="text-sm font-semibold text-ink" title="Only the superuser can rename an organization">{o.name}</span>
                      )}
                      {isSuperuser ? (
                        <input
                          value={editCode}
                          onChange={(e) => setEditCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12))}
                          aria-label="Organization code"
                          className="h-8 px-2 rounded-md border border-line text-sm font-mono bg-surface text-ink"
                        />
                      ) : (
                        <span className="text-sm font-mono text-ink-soft" title="Only the superuser can change the code">{o.code ?? "—"}</span>
                      )}
                      <input
                        value={editDesc}
                        onChange={(e) => setEditDesc(e.target.value)}
                        onKeyDown={(e) => e.key === "Enter" && saveEdit(o)}
                        placeholder="Description"
                        className="h-8 px-2 rounded-md border border-line text-sm bg-surface text-ink"
                      />
                    </>
                  ) : (
                    <>
                      <span className={`text-sm font-semibold ${o.is_active ? "text-ink" : "text-ink-faint"}`}>{o.name}</span>
                      <span className="text-sm font-mono text-ink-soft">{o.code ?? "—"}</span>
                      <span className={`text-sm ${o.is_active ? "text-ink-soft" : "text-ink-faint"}`}>{o.description || "—"}</span>
                    </>
                  )}
                  <span className="text-sm font-mono tabular-nums text-ink-soft">{o.project_count}</span>
                  <div className="flex items-center gap-2">
                    {isSuperuser && <Toggle on={o.is_active} disabled={busyId === o.id} onChange={(v) => toggle(o, v)} label={`${o.name} active`} />}
                    <span className={`text-xs ${o.is_active ? "text-success" : "text-ink-faint"}`}>{o.is_active ? "Active" : "Inactive"}</span>
                  </div>
                  <div className="flex justify-end gap-2">
                    {editing ? (
                      <>
                        <button
                          onClick={() => saveEdit(o)}
                          disabled={busyId === o.id || !editName.trim()}
                          className="h-8 px-3 rounded-md bg-primary text-primary-foreground text-xs font-semibold disabled:opacity-50"
                        >
                          Save
                        </button>
                        <button onClick={() => setEditId(null)} className="h-8 px-2 text-xs text-ink-soft hover:text-ink">
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        onClick={() => startEdit(o)}
                        className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-paper hover:text-ink"
                      >
                        Edit
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Panel>
    </div>
  );
}
