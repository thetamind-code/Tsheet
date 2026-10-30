// Tasks and milestones.
//   Manager / admin: pick a project, then add, edit and track its tasks and milestones.
//   Employee ("My Tasks"): the open tasks on the projects they're assigned to; they can move their own along.
// Hours are logged against a task from the timesheet.
import { useEffect, useMemo, useRef, useState } from "react";
import { FilterTabs, Panel, PlusIcon, XIcon } from "../lib/ui";
import {
  ApiError, TASK_STATUS_LABEL, projectsApi, tasksApi,
  type ProjectOut, type TaskIn, type TaskOut, type TaskStatus,
} from "../lib/api";
import { formatHours } from "../lib/format";
import GanttChart from "./GanttChart";
import KanbanBoard from "./KanbanBoard";
import ImportTasksPanel from "./ImportTasksPanel";
import { saveBlob } from "../lib/exportReports";

const btnPrimary = "h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover disabled:opacity-50";
const btnGhost = "h-9 px-4 rounded-md border border-line text-sm font-semibold text-ink hover:bg-paper disabled:opacity-50";
const input = "w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";
const label = "text-[11px] font-medium text-ink-soft";
const errMsg = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

const STATUSES: TaskStatus[] = ["todo", "in_progress", "blocked", "done", "cancelled"];
const STATUS_STYLE: Record<TaskStatus, string> = {
  todo: "bg-paper text-ink-soft border border-line",
  in_progress: "bg-primary/10 text-primary",
  blocked: "bg-warning-bg text-warning",
  done: "bg-success-bg text-success",
  cancelled: "bg-paper text-ink-faint line-through border border-line",
};

function StatusPill({ status }: { status: TaskStatus }) {
  return <span className={`inline-block px-2 py-0.5 rounded text-[11px] font-medium ${STATUS_STYLE[status]}`}>{TASK_STATUS_LABEL[status]}</span>;
}

function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** Under a task's name: what it is waiting for, or a plan that starts it too early. */
function DependencyNote({ task }: { task: TaskOut }) {
  if (!task.waiting_on && !task.schedule_conflict) return null;
  return (
    <p className="text-[11px] mt-0.5">
      {task.waiting_on > 0 && (
        <span className="text-warning" title="Tasks it depends on that aren't finished yet">
          Waiting on {task.waiting_on} task{task.waiting_on === 1 ? "" : "s"}
        </span>
      )}
      {task.waiting_on > 0 && task.schedule_conflict && <span className="text-ink-faint"> · </span>}
      {task.schedule_conflict && <span className="text-danger" title="It's planned to start before a task it depends on is due to finish">Starts before its predecessor ends</span>}
    </p>
  );
}

/** The Task button with an arrow: add a task, or import / download the Excel template. */
function TaskMenuButton({ onNew, onImport, onTemplate }: { onNew: () => void; onImport: () => void; onTemplate: () => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const item = "w-full text-left px-4 py-2 text-sm text-ink hover:bg-paper";
  return (
    <div ref={box} className="relative inline-flex">
      <button onClick={onNew} className={`${btnPrimary} rounded-r-none inline-flex items-center gap-2`}><PlusIcon /> Task</button>
      <button
        onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open} aria-label="More task actions"
        className="h-9 w-9 rounded-r-md border-l border-primary-foreground/30 bg-primary text-primary-foreground hover:bg-primary-hover inline-flex items-center justify-center"
      >
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden><path d="M2 4.5 6 8.5 10 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full mt-1 z-30 w-60 py-1 rounded-md border border-line bg-surface shadow-lg">
          <button role="menuitem" className={item} onClick={() => { setOpen(false); onNew(); }}>New task</button>
          <button role="menuitem" className={item} onClick={() => { setOpen(false); onImport(); }}>
            Import tasks and milestones
            <span className="block text-[11px] text-ink-faint">From an Excel file (.xlsx)</span>
          </button>
          <button role="menuitem" className={item} onClick={() => { setOpen(false); onTemplate(); }}>Download Excel template</button>
        </div>
      )}
    </div>
  );
}

function Logged({ task }: { task: TaskOut }) {
  if (task.is_milestone) return <span className="text-ink-faint">—</span>;
  const est = task.estimated_hours;
  const pct = est ? Math.min(100, (task.logged_hours / est) * 100) : 0;
  const over = !!est && task.logged_hours > est;
  return (
    <div className="min-w-[110px]">
      <p className={`text-xs font-mono tabular-nums ${over ? "text-danger font-semibold" : "text-ink"}`}>
        {formatHours(task.logged_hours)}h{est ? ` / ${formatHours(est)}h` : ""}
      </p>
      {!!est && (
        <div className="mt-1 h-1 rounded-full bg-line overflow-hidden" aria-hidden>
          <div className={`h-full rounded-full ${over ? "bg-danger" : "bg-primary"}`} style={{ width: `${pct}%` }} />
        </div>
      )}
      {over && <p className="text-[10px] text-danger mt-0.5">Over estimate</p>}
    </div>
  );
}

export default function TasksPage({ role, isAdmin, currentUserId }: { role: "employee" | "manager"; isAdmin: boolean; currentUserId: string }) {
  return role === "employee" ? <MyTasks /> : <ManageTasks isAdmin={isAdmin} currentUserId={currentUserId} />;
}

// ------------------------------------------------------------ employee view ---

function MyTasks() {
  const [tasks, setTasks] = useState<TaskOut[] | null>(null);
  const [onlyMine, setOnlyMine] = useState(true);
  const [error, setError] = useState<string | null>(null);

  function load() {
    tasksApi.mine().then(setTasks).catch(() => setError("Couldn't load your tasks."));
  }
  useEffect(load, []);

  async function setStatus(t: TaskOut, status: TaskStatus) {
    setError(null);
    try {
      await tasksApi.update(t.id, { status });
      load();
    } catch (e) {
      setError(errMsg(e, "Couldn't update that task."));
    }
  }

  const shown = (tasks ?? []).filter((t) => !onlyMine || t.is_mine);
  const byProject = new Map<string, TaskOut[]>();
  shown.forEach((t) => byProject.set(t.project_name ?? "Project", [...(byProject.get(t.project_name ?? "Project") ?? []), t]));

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink-soft max-w-xl">Tasks your project manager gave you appear under "Assigned to me". Add them to your timesheet from My Timesheet and log your hours there.</p>
        <FilterTabs options={["Assigned to me", "All open tasks"]} value={onlyMine ? "Assigned to me" : "All open tasks"} onChange={(v) => setOnlyMine(v === "Assigned to me")} />
      </div>
      {error && <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}
      {!tasks ? (
        <p className="text-sm text-ink-soft">Loading…</p>
      ) : byProject.size === 0 ? (
        <Panel>
          <p className="px-5 py-10 text-center text-sm text-ink-soft">
            {onlyMine ? "No open tasks are assigned to you." : "There are no open tasks on your projects."}
          </p>
        </Panel>
      ) : (
        Array.from(byProject.entries()).map(([project, list]) => (
          <Panel key={project} title={project}>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-line bg-paper">
                    {["Task", "Status", "Due", "Hours"].map((h) => (
                      <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {list.map((t) => (
                    <tr key={t.id} className="border-b border-line last:border-0 text-sm align-top">
                      <td className="px-5 py-3">
                        <p className="font-medium text-ink">{t.name}</p>
                        <p className="text-[11px] text-ink-faint">{t.is_mine ? "Assigned to you" : t.owner_name ? `Owner: ${t.owner_name}` : "No owner"}</p>
                        <DependencyNote task={t} />
                      </td>
                      <td className="px-5 py-3">
                        {t.is_mine ? (
                          <select value={t.status} onChange={(e) => setStatus(t, e.target.value as TaskStatus)} className="h-8 px-2 rounded-md border border-line text-xs text-ink bg-surface">
                            {STATUSES.map((s) => <option key={s} value={s}>{TASK_STATUS_LABEL[s]}</option>)}
                          </select>
                        ) : (
                          <StatusPill status={t.status} />
                        )}
                      </td>
                      <td className={`px-5 py-3 text-xs ${t.is_overdue ? "text-danger font-semibold" : "text-ink-soft"}`}>
                        {fmtDate(t.due_date)}{t.is_overdue ? " · Overdue" : ""}
                      </td>
                      <td className="px-5 py-3"><Logged task={t} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        ))
      )}
    </div>
  );
}

// ------------------------------------------------------- manager / admin view ---

type Person = { id: string; name: string; role?: string | null };
const personLabel = (p: Person) => (p.role ? `${p.name} · ${p.role}` : p.name);

function ManageTasks({ isAdmin, currentUserId }: { isAdmin: boolean; currentUserId: string }) {
  const [projects, setProjects] = useState<ProjectOut[] | null>(null);
  const [projectId, setProjectId] = useState("");
  const [tasks, setTasks] = useState<TaskOut[] | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [filter, setFilter] = useState("Open");
  const [view, setView] = useState<"List" | "Timeline" | "Board">("List");
  const [importing, setImporting] = useState(false);
  const [editing, setEditing] = useState<{ task: TaskOut | null; milestone: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    projectsApi
      .list(isAdmin ? {} : { mine: true })
      .then((all) => {
        const list = all.filter((p) => isAdmin || p.manager_id === currentUserId).sort((a, b) => a.name.localeCompare(b.name));
        setProjects(list);
        const first = list.find((p) => p.status === "active") ?? list[0];
        if (first) setProjectId(first.id);
      })
      .catch(() => setError("Couldn't load your projects."));
  }, [isAdmin, currentUserId]);

  function load(id = projectId) {
    if (!id) return;
    setTasks(null);
    tasksApi.forProject(id).then(setTasks).catch((e) => setError(errMsg(e, "Couldn't load the tasks.")));
  }

  useEffect(() => {
    if (!projectId) return;
    setEditing(null);
    setImporting(false);
    setError(null);
    load(projectId);
    // Who can be given a task: the manager and the employees assigned to the project.
    tasksApi.people(projectId).then((list) => setPeople(list.map((p) => ({ id: p.id, name: p.name, role: p.is_manager && !p.role ? "Manager" : p.role })))).catch(() => setPeople([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  async function setStatus(t: TaskOut, status: TaskStatus) {
    setError(null);
    try {
      await tasksApi.update(t.id, { status });
      load();
    } catch (e) {
      setError(errMsg(e, "Couldn't update that task."));
    }
  }

  /** Board drag-and-drop: show the move straight away, put things back if the server says no. */
  async function moveOnBoard(t: TaskOut, status: TaskStatus) {
    setError(null);
    setTasks((prev) => (prev ? prev.map((x) => (x.id === t.id ? { ...x, status } : x)) : prev));
    try {
      await tasksApi.update(t.id, { status });
      load();
    } catch (e) {
      setError(errMsg(e, "Couldn't move that task."));
      load();
    }
  }

  async function setOwner(t: TaskOut, ownerId: string) {
    setError(null);
    try {
      await tasksApi.update(t.id, { owner_id: ownerId || null });
      load();
    } catch (e) {
      setError(errMsg(e, "Couldn't assign that task."));
    }
  }

  async function downloadTemplate() {
    setError(null);
    try {
      saveBlob("tsheet-task-import-template.xlsx", await tasksApi.importTemplate(projectId));
    } catch (e) {
      setError(errMsg(e, "Couldn't download the template."));
    }
  }

  async function remove(t: TaskOut) {
    const logged = t.logged_hours > 0 ? ` The ${formatHours(t.logged_hours)}h already logged on it stay on the timesheets.` : "";
    if (!confirm(`Delete "${t.name}"?${logged}`)) return;
    try {
      await tasksApi.remove(t.id);
      load();
    } catch (e) {
      setError(errMsg(e, "Couldn't delete that task."));
    }
  }

  const all = tasks ?? [];
  const isOpen = (t: TaskOut) => t.status === "todo" || t.status === "in_progress" || t.status === "blocked";
  const counts = useMemo(
    () => ({
      Open: all.filter(isOpen).length,
      Overdue: all.filter((t) => t.is_overdue).length,
      Milestones: all.filter((t) => t.is_milestone).length,
      Done: all.filter((t) => t.status === "done").length,
      All: all.length,
    }),
    [all],
  );
  const shown = all.filter((t) =>
    filter === "Open" ? isOpen(t) : filter === "Overdue" ? t.is_overdue : filter === "Milestones" ? t.is_milestone : filter === "Done" ? t.status === "done" : true,
  );
  const estimate = all.filter((t) => !t.is_milestone && t.status !== "cancelled").reduce((s, t) => s + (t.estimated_hours ?? 0), 0);
  const logged = all.reduce((s, t) => s + t.logged_hours, 0);

  if (!projects) return <div className="max-w-6xl mx-auto text-sm text-ink-soft">{error ?? "Loading…"}</div>;
  if (projects.length === 0) {
    return <div className="max-w-6xl mx-auto text-sm text-ink-soft">{isAdmin ? "There are no projects yet." : "You don't manage any projects yet."}</div>;
  }

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-[240px]">
          <label className={label}>Project</label>
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={`${input} mt-1`}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}{p.status !== "active" ? ` (${p.status})` : ""}</option>)}
          </select>
        </div>
        <div className="flex gap-2">
          <button onClick={() => setEditing({ task: null, milestone: true })} className={`${btnGhost} inline-flex items-center gap-2`}><PlusIcon /> Milestone</button>
          <TaskMenuButton
            onNew={() => { setImporting(false); setEditing({ task: null, milestone: false }); }}
            onImport={() => { setEditing(null); setImporting(true); }}
            onTemplate={downloadTemplate}
          />
        </div>
      </div>

      {error && <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}

      {importing && (
        <ImportTasksPanel
          projectId={projectId} projectName={projects.find((p) => p.id === projectId)?.name ?? "this project"}
          onClose={() => setImporting(false)} onImported={() => load()}
        />
      )}

      {editing && (
        <TaskForm
          key={editing.task?.id ?? (editing.milestone ? "new-ms" : "new-task")}
          projectId={projectId} task={editing.task} milestone={editing.milestone} people={people} others={all}
          onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }}
        />
      )}

      <Panel
        title="Tasks and milestones"
        subtitle={`${formatHours(logged)}h logged${estimate ? ` against ${formatHours(estimate)}h estimated` : ""}`}
        right={
          <div className="flex flex-wrap items-center gap-2">
            <FilterTabs options={["List", "Timeline", "Board"]} value={view} onChange={(v) => setView(v as "List" | "Timeline" | "Board")} />
            {view === "List" && <FilterTabs options={["Open", "Overdue", "Milestones", "Done", "All"]} value={filter} onChange={setFilter} counts={{ Overdue: counts.Overdue }} />}
          </div>
        }
      >
        {view === "Board" ? (
          !tasks ? <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p> : all.length === 0 ? (
            <p className="px-5 py-10 text-center text-sm text-ink-soft">No tasks yet. Add a task or milestone, or import them with a connector.</p>
          ) : (
            <KanbanBoard tasks={all} onMove={moveOnBoard} onOpen={(t) => { setEditing({ task: t, milestone: t.is_milestone }); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
          )
        ) : view === "Timeline" ? (
          !tasks ? <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p> : <GanttChart tasks={all} onSelect={(t) => { setEditing({ task: t, milestone: t.is_milestone }); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
        ) : !tasks ? (
          <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
        ) : shown.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-ink-soft">
            {all.length === 0 ? "No tasks yet. Add a task or milestone, or import them with a connector." : "Nothing matches this filter."}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {["Task", "Owner", "Status", "Due", "Hours", ""].map((h, i) => (
                    <th key={i} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((t) => (
                  <tr key={t.id} className="border-b border-line last:border-0 text-sm align-top">
                    <td className="px-5 py-3">
                      <p className="font-medium text-ink">
                        {t.is_milestone && <span className="text-brass mr-1.5" title="Milestone" aria-label="Milestone">◆</span>}
                        {t.name}
                      </p>
                      <p className="text-[11px] text-ink-faint">
                        {t.is_milestone ? "Milestone" : "Task"}{t.external_id ? ` · ${t.external_id}` : ""}
                      </p>
                      <DependencyNote task={t} />
                    </td>
                    <td className="px-5 py-3">
                      <select
                        value={t.owner_id ?? ""} onChange={(e) => setOwner(t, e.target.value)} aria-label={`Assign ${t.name}`}
                        className={`h-8 px-2 rounded-md border border-line text-xs bg-surface max-w-[230px] ${t.owner_id ? "text-ink" : "text-ink-faint"}`}
                      >
                        <option value="">Unassigned</option>
                        {people.map((p) => <option key={p.id} value={p.id}>{personLabel(p)}</option>)}
                        {t.owner_id && !people.some((p) => p.id === t.owner_id) && <option value={t.owner_id}>{t.owner_name}</option>}
                      </select>
                    </td>
                    <td className="px-5 py-3">
                      <select value={t.status} onChange={(e) => setStatus(t, e.target.value as TaskStatus)} className="h-8 px-2 rounded-md border border-line text-xs text-ink bg-surface" aria-label={`Status of ${t.name}`}>
                        {STATUSES.map((s) => <option key={s} value={s}>{TASK_STATUS_LABEL[s]}</option>)}
                      </select>
                    </td>
                    <td className={`px-5 py-3 text-xs ${t.is_overdue ? "text-danger font-semibold" : "text-ink-soft"}`}>
                      {fmtDate(t.due_date)}{t.is_overdue ? " · Overdue" : ""}
                    </td>
                    <td className="px-5 py-3"><Logged task={t} /></td>
                    <td className="px-5 py-3 text-right whitespace-nowrap">
                      <button onClick={() => setEditing({ task: t, milestone: t.is_milestone })} className="text-xs font-semibold text-ink-soft hover:text-ink mr-3">Edit</button>
                      <button onClick={() => remove(t)} className="text-xs font-semibold text-danger hover:underline">Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

function TaskForm({
  projectId, task, milestone, people, others, onCancel, onSaved,
}: {
  projectId: string; task: TaskOut | null; milestone: boolean; people: Person[]; others: TaskOut[]; onCancel: () => void; onSaved: () => void;
}) {
  const [name, setName] = useState(task?.name ?? "");
  const [description, setDescription] = useState(task?.description ?? "");
  const [owner, setOwner] = useState(task?.owner_id ?? "");
  const [status, setStatus] = useState<TaskStatus>(task?.status ?? "todo");
  const [start, setStart] = useState(task?.start_date?.slice(0, 10) ?? "");
  const [due, setDue] = useState(task?.due_date?.slice(0, 10) ?? "");
  const [estimate, setEstimate] = useState(task?.estimated_hours != null ? String(task.estimated_hours) : "");
  const [ref, setRef] = useState(task?.external_id ?? "");
  const [deps, setDeps] = useState<string[]>(task?.depends_on ?? []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Tasks that already wait (directly or not) for this one can't also be its predecessors: that would be a loop.
  const downstream = useMemo(() => {
    const out = new Set<string>();
    if (!task) return out;
    const stack = [task.id];
    while (stack.length) {
      const cur = stack.pop() as string;
      others.forEach((o) => { if (o.depends_on.includes(cur) && !out.has(o.id)) { out.add(o.id); stack.push(o.id); } });
    }
    return out;
  }, [task, others]);
  const candidates = others.filter((o) => o.id !== task?.id).sort((a, b) => a.name.localeCompare(b.name));
  const toggleDep = (id: string) => setDeps((d) => (d.includes(id) ? d.filter((x) => x !== id) : [...d, id]));

  async function save() {
    setError(null);
    if (!name.trim()) return setError("Give it a name.");
    if (milestone && !due) return setError("A milestone needs a due date.");
    if (start && due && due < start) return setError("The due date can't be before the start date.");
    const hours = estimate.trim() === "" ? null : Number(estimate);
    if (hours !== null && (isNaN(hours) || hours < 0)) return setError("Estimated hours must be a number.");
    setBusy(true);
    const payload: TaskIn = {
      name: name.trim(), description: description.trim() || null, is_milestone: milestone, status,
      owner_id: owner || null, start_date: start || null, due_date: due || null,
      estimated_hours: milestone ? null : hours,
      depends_on: deps,
    };
    try {
      if (task) await tasksApi.update(task.id, payload);
      else await tasksApi.create(projectId, { ...payload, external_id: ref.trim() || null });
      onSaved();
    } catch (e) {
      setError(errMsg(e, "Couldn't save."));
      setBusy(false);
    }
  }

  return (
    <Panel
      title={`${task ? "Edit" : "New"} ${milestone ? "milestone" : "task"}`}
      right={<button onClick={onCancel} className="text-ink-faint hover:text-ink p-1" aria-label="Close"><XIcon /></button>}
    >
      <div className="p-5 space-y-4">
        {error && <div className="px-4 py-2.5 rounded-md bg-danger-bg text-danger text-xs">{error}</div>}
        <div className="grid sm:grid-cols-[2fr_1fr] gap-3">
          <div>
            <label className={label}>Name *</label>
            <input value={name} onChange={(e) => setName(e.target.value)} className={`${input} mt-1`} autoFocus />
          </div>
          {!task && (
            <div>
              <label className={label}>Reference (optional)</label>
              <input value={ref} onChange={(e) => setRef(e.target.value)} placeholder="e.g. PRJ-12" className={`${input} mt-1`} />
            </div>
          )}
        </div>
        <div>
          <label className={label}>Description</label>
          <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={2} className="mt-1 w-full px-2.5 py-2 rounded-md border border-line text-sm text-ink bg-surface" />
        </div>
        <div className="grid sm:grid-cols-3 lg:grid-cols-5 gap-3">
          <div>
            <label className={label}>Assign to</label>
            <select value={owner} onChange={(e) => setOwner(e.target.value)} className={`${input} mt-1`}>
              <option value="">Unassigned</option>
              {people.map((p) => <option key={p.id} value={p.id}>{personLabel(p)}</option>)}
              {task?.owner_id && !people.some((p) => p.id === task.owner_id) && <option value={task.owner_id}>{task.owner_name}</option>}
            </select>
          </div>
          <div>
            <label className={label}>Status</label>
            <select value={status} onChange={(e) => setStatus(e.target.value as TaskStatus)} className={`${input} mt-1`}>
              {STATUSES.map((s) => <option key={s} value={s}>{TASK_STATUS_LABEL[s]}</option>)}
            </select>
          </div>
          <div>
            <label className={label}>Start date</label>
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className={`${input} mt-1`} />
          </div>
          <div>
            <label className={label}>Due date{milestone ? " *" : ""}</label>
            <input type="date" value={due} onChange={(e) => setDue(e.target.value)} className={`${input} mt-1`} />
          </div>
          {!milestone && (
            <div>
              <label className={label}>Estimated hours</label>
              <input value={estimate} onChange={(e) => setEstimate(e.target.value)} inputMode="decimal" className={`${input} mt-1`} />
            </div>
          )}
        </div>
        {candidates.length > 0 && (
          <div>
            <label className={label}>Can't start until these are finished</label>
            <div className="mt-1 max-h-40 overflow-y-auto rounded-md border border-line bg-surface divide-y divide-line">
              {candidates.map((o) => {
                const blocked = downstream.has(o.id);
                return (
                  <label key={o.id} className={`flex items-center gap-2.5 px-3 py-1.5 text-sm ${blocked ? "text-ink-faint" : "text-ink cursor-pointer hover:bg-paper"}`}>
                    <input type="checkbox" checked={deps.includes(o.id)} disabled={blocked} onChange={() => toggleDep(o.id)} />
                    <span className="truncate">{o.is_milestone && <span className="text-brass mr-1">◆</span>}{o.name}</span>
                    <span className="ml-auto shrink-0 text-[11px] text-ink-faint">{blocked ? "waits for this task" : TASK_STATUS_LABEL[o.status]}</span>
                  </label>
                );
              })}
            </div>
          </div>
        )}
        {!people.length && <p className="text-[11px] text-ink-faint">No employees are assigned to this project yet, so there's no one to give a task to. Assign people to the project first (Project Assignment).</p>}
        <div className="flex justify-end gap-2">
          <button onClick={onCancel} className={btnGhost}>Cancel</button>
          <button onClick={save} disabled={busy} className={btnPrimary}>{busy ? "Saving…" : "Save"}</button>
        </div>
      </div>
    </Panel>
  );
}
