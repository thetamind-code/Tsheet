// Kanban board for a project's tasks and milestones: one column per status, cards you drag between columns
// (or tap and use the status menu on a card) to change the status. Click a card to edit it.
import { useState } from "react";
import { Avatar } from "../lib/ui";
import { TASK_STATUS_LABEL, type TaskOut, type TaskStatus } from "../lib/api";
import { formatHours } from "../lib/format";

const COLUMNS: { status: TaskStatus; ring: string; bar: string }[] = [
  { status: "todo", ring: "border-danger", bar: "from-danger/60 to-warning/60" },
  { status: "in_progress", ring: "border-info", bar: "from-info/60 to-success/50" },
  { status: "blocked", ring: "border-warning", bar: "from-warning/60 to-danger/50" },
  { status: "done", ring: "border-success", bar: "from-success/60 to-success/20" },
  { status: "cancelled", ring: "border-ink-faint", bar: "from-ink-faint/50 to-line" },
];

function shortDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function Card({ task: t, dragging, onOpen, onMove }: { task: TaskOut; dragging: boolean; onOpen: () => void; onMove: (s: TaskStatus) => void }) {
  const stripe = t.is_overdue ? "bg-danger" : t.waiting_on > 0 || t.schedule_conflict ? "bg-warning" : t.status === "done" ? "bg-success" : "bg-transparent";
  return (
    <div
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData("text/plain", t.id);
        e.dataTransfer.effectAllowed = "move";
      }}
      onClick={onOpen}
      className={`relative overflow-hidden rounded-lg border bg-surface shadow-sm hover:shadow-md cursor-grab active:cursor-grabbing transition-shadow ${
        t.is_overdue ? "border-danger/40" : "border-line"
      } ${dragging ? "opacity-40" : ""}`}
    >
      <span className={`absolute left-0 top-0 bottom-0 w-1 ${stripe}`} />
      <div className="p-3 pl-4 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium text-ink-soft truncate">
            {t.is_milestone ? "◆ " : ""}
            {t.external_id ?? (t.is_milestone ? "Milestone" : "Task")}
          </span>
          {t.owner_name ? <span title={t.owner_name}><Avatar name={t.owner_name} size={22} /></span> : <span className="text-[10px] text-ink-faint">Unassigned</span>}
        </div>
        <p className={`text-sm font-semibold text-ink leading-snug ${t.status === "cancelled" ? "line-through text-ink-faint" : ""}`}>{t.name}</p>
        <div className="flex flex-wrap gap-1">
          {t.is_overdue && <span className="text-[10px] px-1.5 py-0.5 rounded bg-danger-bg text-danger">Overdue</span>}
          {t.waiting_on > 0 && <span className="text-[10px] px-1.5 py-0.5 rounded bg-warning-bg text-warning">Waiting on {t.waiting_on}</span>}
          {t.schedule_conflict && <span className="text-[10px] px-1.5 py-0.5 rounded bg-danger-bg text-danger">Starts early</span>}
        </div>
        <div className="flex items-center justify-between gap-2 border-t border-dashed border-line pt-2 text-[11px] text-ink-soft">
          <span>{t.due_date ? `Due ${shortDate(t.due_date)}` : "No due date"}</span>
          <span className="flex items-center gap-2">
            {!t.is_milestone && (t.estimated_hours != null || t.logged_hours > 0) && (
              <span title="Logged / estimated hours">
                {formatHours(t.logged_hours)}
                {t.estimated_hours != null ? `/${formatHours(t.estimated_hours)}` : ""}h
              </span>
            )}
            <select
              value={t.status}
              onClick={(e) => e.stopPropagation()}
              onChange={(e) => onMove(e.target.value as TaskStatus)}
              aria-label={`Move ${t.name}`}
              className="h-6 max-w-[88px] rounded border border-line bg-surface text-[10px] text-ink-soft"
            >
              {COLUMNS.map((c) => <option key={c.status} value={c.status}>{TASK_STATUS_LABEL[c.status]}</option>)}
            </select>
          </span>
        </div>
      </div>
    </div>
  );
}

export default function KanbanBoard({ tasks, onOpen, onMove }: { tasks: TaskOut[]; onOpen: (t: TaskOut) => void; onMove: (t: TaskOut, s: TaskStatus) => void }) {
  const [dragId, setDragId] = useState<string | null>(null);
  const [over, setOver] = useState<TaskStatus | null>(null);

  const visible = COLUMNS.filter((c) => c.status !== "cancelled" || tasks.some((t) => t.status === "cancelled"));

  return (
    <div className="p-4 overflow-x-auto">
      <div className="flex gap-4 min-w-max">
        {visible.map((col) => {
          const items = tasks.filter((t) => t.status === col.status);
          const hours = items.reduce((s, t) => s + (t.is_milestone ? 0 : t.estimated_hours ?? 0), 0);
          return (
            <section
              key={col.status}
              onDragOver={(e) => {
                e.preventDefault();
                setOver(col.status);
              }}
              onDragLeave={() => setOver((o) => (o === col.status ? null : o))}
              onDrop={(e) => {
                e.preventDefault();
                const id = e.dataTransfer.getData("text/plain");
                const t = tasks.find((x) => x.id === id);
                setOver(null);
                setDragId(null);
                if (t && t.status !== col.status) onMove(t, col.status);
              }}
              className={`w-72 shrink-0 rounded-xl p-2 transition-colors ${over === col.status ? "bg-primary/5 ring-2 ring-primary/30" : "bg-paper/60"}`}
            >
              <header className="px-1 pt-1">
                <div className="flex items-center justify-between">
                  <h3 className="flex items-center gap-2 text-xs font-semibold tracking-wide text-ink uppercase">
                    <span className={`w-3.5 h-3.5 rounded-full border-2 ${col.ring}`} />
                    {TASK_STATUS_LABEL[col.status]}
                    <span className="font-normal text-ink-soft">({items.length})</span>
                  </h3>
                  {hours > 0 && <span className="text-[11px] text-ink-soft">{formatHours(hours)}h est.</span>}
                </div>
                <div className={`mt-2 h-[3px] rounded-full bg-gradient-to-r ${col.bar}`} />
              </header>
              <div className="mt-3 space-y-3 min-h-[120px]" onDragEnd={() => { setDragId(null); setOver(null); }}>
                {items.map((t) => (
                  <div key={t.id} onDragStart={() => setDragId(t.id)}>
                    <Card task={t} dragging={dragId === t.id} onOpen={() => onOpen(t)} onMove={(s) => onMove(t, s)} />
                  </div>
                ))}
                {items.length === 0 && <p className="text-center text-[11px] text-ink-faint py-6">Drop a task here</p>}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
