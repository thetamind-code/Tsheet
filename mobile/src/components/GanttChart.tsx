// Timeline of a project's tasks and milestones, with the dependencies between them.
// Hand-drawn SVG (no chart library). Bars run from start date to due date; a milestone is a diamond on its
// due date; arrows run from the end of a task to the start of the task that waits for it, and turn red when
// the plan has the second one starting before the first is due to finish. The list view is the table
// equivalent of this chart.
import { useEffect, useMemo, useRef, useState } from "react";
import { TASK_STATUS_LABEL, type TaskOut, type TaskStatus } from "../lib/api";
import { formatHours } from "../lib/format";

const ROW = 34;
const HEAD = 44;
const LABEL_W = 250;
const DAY_MS = 86_400_000;

const ZOOMS = { Days: 26, Weeks: 9, Months: 3 } as const;
type Zoom = keyof typeof ZOOMS;

const day = (iso: string) => {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return Math.round(Date.UTC(y, m - 1, d) / DAY_MS);
};
const dateOf = (n: number) => new Date(n * DAY_MS);
const fmt = (iso: string | null) =>
  iso ? dateOf(day(iso)).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) : "—";

const BAR: Record<TaskStatus, string> = {
  todo: "fill-surface stroke-primary",
  in_progress: "fill-primary stroke-primary",
  blocked: "fill-warning stroke-warning",
  done: "fill-success stroke-success",
  cancelled: "fill-paper stroke-ink-faint",
};

type Row = { task: TaskOut; start: number | null; end: number | null };

export default function GanttChart({ tasks, onSelect }: { tasks: TaskOut[]; onSelect?: (t: TaskOut) => void }) {
  const [zoom, setZoom] = useState<Zoom>("Weeks");
  const [hover, setHover] = useState<{ id: string; x: number; y: number } | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const ppd = ZOOMS[zoom];
  const today = Math.round(Date.UTC(new Date().getFullYear(), new Date().getMonth(), new Date().getDate()) / DAY_MS);

  const rows: Row[] = useMemo(() => {
    const r = tasks.map((task) => {
      const s = task.start_date ? day(task.start_date) : null;
      const e = task.due_date ? day(task.due_date) : null;
      const start = task.is_milestone ? e : s ?? e;
      const end = task.is_milestone ? e : e ?? s;
      return { task, start, end };
    });
    // Scheduled first by start, then the ones without dates.
    return r.sort((a, b) => {
      if ((a.start === null) !== (b.start === null)) return a.start === null ? 1 : -1;
      return (a.start ?? 0) - (b.start ?? 0) || (a.end ?? 0) - (b.end ?? 0) || a.task.name.localeCompare(b.task.name);
    });
  }, [tasks]);

  const scheduled = rows.filter((r) => r.start !== null);
  const min = Math.min(today - 7, ...scheduled.map((r) => r.start as number)) - 3;
  const max = Math.max(today + 14, ...scheduled.map((r) => r.end as number)) + 7;
  const days = max - min + 1;
  const W = days * ppd;
  const H = HEAD + rows.length * ROW;
  const x = (d: number) => (d - min) * ppd;
  const rowY = new Map(rows.map((r, i) => [r.task.id, HEAD + i * ROW + ROW / 2]));
  const byId = new Map(rows.map((r) => [r.task.id, r]));

  useEffect(() => {
    // Start with today in view.
    if (scroller.current) scroller.current.scrollLeft = Math.max(0, x(today) - 220);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zoom, tasks.length]);

  // Axis: months on the top line; days (Days), week starts (Weeks) or nothing more (Months) below.
  const months: { x: number; w: number; label: string }[] = [];
  for (let d = min; d <= max; ) {
    const dt = dateOf(d);
    const next = Math.round(Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth() + 1, 1) / DAY_MS);
    const end = Math.min(next, max + 1);
    months.push({
      x: x(d), w: (end - d) * ppd,
      label: dt.toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" }),
    });
    d = end;
  }
  const ticks: { x: number; label: string }[] = [];
  if (zoom === "Days") for (let d = min; d <= max; d++) ticks.push({ x: x(d) + ppd / 2, label: String(dateOf(d).getUTCDate()) });
  if (zoom === "Weeks") for (let d = min; d <= max; d++) if (dateOf(d).getUTCDay() === 1) ticks.push({ x: x(d), label: String(dateOf(d).getUTCDate()) });
  const weekends: number[] = [];
  if (zoom !== "Months") for (let d = min; d <= max; d++) { const w = dateOf(d).getUTCDay(); if (w === 0 || w === 6) weekends.push(d); }

  // Dependency arrows, predecessor end -> successor start.
  const links: { key: string; d: string; bad: boolean; ex: number; ey: number }[] = [];
  rows.forEach((r) => {
    if (r.start === null) return;
    r.task.depends_on.forEach((pid) => {
      const p = byId.get(pid);
      if (!p || p.end === null) return;
      const x1 = x(p.end + 1) - (p.task.is_milestone ? ppd / 2 : 0);
      const x2 = x(r.start as number) + (r.task.is_milestone ? ppd / 2 - 7 : 0);
      const y1 = rowY.get(pid) as number;
      const y2 = rowY.get(r.task.id) as number;
      const bad = x2 < x1;
      const down = y2 > y1 ? 1 : -1;
      const path = !bad
        ? `M${x1},${y1} H${x1 + 6} V${y2} H${x2}`
        : `M${x1},${y1} H${x1 + 6} V${y1 + down * (ROW / 2)} H${x2 - 8} V${y2} H${x2}`;
      links.push({ key: `${pid}>${r.task.id}`, d: path, bad, ex: x2, ey: y2 });
    });
  });

  const ht = hover ? tasks.find((t) => t.id === hover.id) : null;
  const names = new Map(tasks.map((t) => [t.id, t.name]));

  if (tasks.length === 0) return <p className="px-5 py-10 text-center text-sm text-ink-soft">No tasks to show yet.</p>;

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 border-b border-line">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-ink-soft">
          {(["todo", "in_progress", "blocked", "done"] as TaskStatus[]).map((s) => (
            <span key={s} className="inline-flex items-center gap-1.5">
              <svg width="14" height="10" aria-hidden><rect x="1" y="1" width="12" height="8" rx="2" className={BAR[s]} strokeWidth={1.5} /></svg>
              {TASK_STATUS_LABEL[s]}
            </span>
          ))}
          <span className="inline-flex items-center gap-1.5"><span className="text-brass">◆</span> Milestone</span>
          <span className="inline-flex items-center gap-1.5">
            <svg width="22" height="8" aria-hidden><path d="M1 4 H20" className="stroke-ink-soft" strokeWidth={1.5} /><path d="M20 4 l-4 -3 v6z" className="fill-ink-soft" /></svg>
            Depends on
          </span>
          <span className="inline-flex items-center gap-1.5">
            <svg width="22" height="8" aria-hidden><path d="M1 4 H20" className="stroke-danger" strokeWidth={1.5} /><path d="M20 4 l-4 -3 v6z" className="fill-danger" /></svg>
            Starts too early
          </span>
        </div>
        <div className="inline-flex rounded-md border border-line overflow-hidden" role="group" aria-label="Zoom">
          {(Object.keys(ZOOMS) as Zoom[]).map((z) => (
            <button key={z} onClick={() => setZoom(z)} aria-pressed={zoom === z}
              className={`px-3 h-8 text-xs font-semibold ${zoom === z ? "bg-primary text-primary-foreground" : "bg-surface text-ink-soft hover:bg-paper"}`}>{z}</button>
          ))}
        </div>
      </div>

      <div className="flex">
        {/* Names */}
        <div className="shrink-0 border-r border-line bg-surface" style={{ width: LABEL_W }}>
          <div style={{ height: HEAD }} className="border-b border-line px-4 flex items-end pb-2 text-[11px] font-semibold uppercase tracking-wide text-ink-soft">Task</div>
          {rows.map(({ task, start }) => (
            <button key={task.id} onClick={() => onSelect?.(task)} style={{ height: ROW }}
              className="w-full flex items-center gap-2 px-4 text-left border-b border-line last:border-b-0 hover:bg-paper" title={task.name}>
              {task.is_milestone && <span className="text-brass text-xs" aria-label="Milestone">◆</span>}
              <span className={`truncate text-sm ${task.status === "done" || task.status === "cancelled" ? "text-ink-faint" : "text-ink"}`}>{task.name}</span>
              {start === null && <span className="ml-auto shrink-0 text-[10px] text-ink-faint">No dates</span>}
              {task.waiting_on > 0 && start !== null && (
                <span className="ml-auto shrink-0 text-[10px] text-warning" title={`Waiting on ${task.waiting_on} unfinished task${task.waiting_on === 1 ? "" : "s"}`}>Waits for {task.waiting_on}</span>
              )}
            </button>
          ))}
        </div>

        {/* Timeline */}
        <div ref={scroller} className="relative overflow-x-auto flex-1">
          <svg width={W} height={H} role="img" aria-label="Project timeline" className="block">
            {weekends.map((d) => <rect key={d} x={x(d)} y={HEAD} width={ppd} height={H - HEAD} className="fill-paper" />)}
            {months.map((m, i) => (
              <g key={i}>
                <line x1={m.x} x2={m.x} y1={0} y2={H} className="stroke-line" strokeWidth={1} />
                <text x={m.x + 6} y={16} className="fill-ink-soft" fontSize={11} fontWeight={600}>{m.w > 56 ? m.label : ""}</text>
              </g>
            ))}
            {ticks.map((t, i) => (
              <text key={i} x={t.x} y={36} textAnchor={zoom === "Days" ? "middle" : "start"} dx={zoom === "Days" ? 0 : 3} className="fill-ink-faint" fontSize={10}>{t.label}</text>
            ))}
            <line x1={0} x2={W} y1={HEAD} y2={HEAD} className="stroke-line" />
            {rows.map((_, i) => <line key={i} x1={0} x2={W} y1={HEAD + (i + 1) * ROW} y2={HEAD + (i + 1) * ROW} className="stroke-line" strokeWidth={1} />)}

            {/* today */}
            <line x1={x(today) + ppd / 2} x2={x(today) + ppd / 2} y1={HEAD - 6} y2={H} className="stroke-brass" strokeWidth={1.5} strokeDasharray="4 3" />
            <text x={x(today) + ppd / 2 + 4} y={HEAD - 8} className="fill-brass" fontSize={10} fontWeight={600}>Today</text>

            {links.map((l) => (
              <g key={l.key}>
                <path d={l.d} fill="none" className={l.bad ? "stroke-danger" : "stroke-ink-soft"} strokeWidth={1.25} />
                <path d={`M${l.ex},${l.ey} l-5,-3.5 v7z`} className={l.bad ? "fill-danger" : "fill-ink-soft"} />
              </g>
            ))}

            {rows.map(({ task, start, end }) => {
              if (start === null || end === null) return null;
              const cy = rowY.get(task.id) as number;
              const open = task.status === "todo" || task.status === "in_progress" || task.status === "blocked";
              const overdue = task.is_overdue && open;
              const common = {
                tabIndex: 0, role: "button" as const, className: "cursor-pointer outline-none focus-visible:opacity-80",
                "aria-label": `${task.name}, ${TASK_STATUS_LABEL[task.status]}, ${fmt(task.start_date)} to ${fmt(task.due_date)}`,
                onMouseEnter: (e: React.MouseEvent) => setHover({ id: task.id, x: e.clientX, y: e.clientY }),
                onMouseMove: (e: React.MouseEvent) => setHover({ id: task.id, x: e.clientX, y: e.clientY }),
                onMouseLeave: () => setHover(null),
                onFocus: (e: React.FocusEvent) => { const b = (e.currentTarget as SVGGElement).getBoundingClientRect(); setHover({ id: task.id, x: b.left + b.width / 2, y: b.top }); },
                onBlur: () => setHover(null),
                onClick: () => onSelect?.(task),
                onKeyDown: (e: React.KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect?.(task); } },
              };
              if (task.is_milestone) {
                const cx = x(start) + ppd / 2;
                return (
                  <g key={task.id} {...common}>
                    <rect x={cx - 14} y={cy - ROW / 2} width={28} height={ROW} fill="transparent" />
                    <path d={`M${cx},${cy - 8} l8,8 l-8,8 l-8,-8z`} className={task.status === "done" ? "fill-success stroke-surface" : overdue ? "fill-danger stroke-surface" : "fill-brass stroke-surface"} strokeWidth={2} />
                  </g>
                );
              }
              const bx = x(start), bw = Math.max((end - start + 1) * ppd, 8);
              const est = task.estimated_hours;
              const pct = est ? Math.min(1, task.logged_hours / est) : 0;
              return (
                <g key={task.id} {...common}>
                  <rect x={bx - 1} y={cy - ROW / 2} width={bw + 2} height={ROW} fill="transparent" />
                  <rect x={bx} y={cy - 8} width={bw} height={16} rx={4} className={`${BAR[task.status]} ${overdue ? "!stroke-danger" : ""}`} strokeWidth={1.5} strokeDasharray={task.status === "cancelled" ? "3 2" : undefined} />
                  {pct > 0 && task.status !== "done" && task.status !== "cancelled" && (
                    <rect x={bx + 1} y={cy + 3} width={Math.max(0, (bw - 2) * pct)} height={3} rx={1.5} className={task.logged_hours > (est ?? 0) ? "fill-danger" : "fill-primary"} />
                  )}
                </g>
              );
            })}
          </svg>

          {rows.every((r) => r.start === null) && (
            <p className="absolute inset-x-0 top-16 text-center text-sm text-ink-soft px-6">None of these tasks has dates yet. Give them a start and due date to see them here.</p>
          )}
        </div>
      </div>

      {hover && ht && (
        <div className="fixed z-50 pointer-events-none bg-sidebar text-sidebar-fg text-xs rounded-md px-3 py-2 shadow-lg max-w-[280px]"
          style={{ left: Math.min(hover.x + 14, window.innerWidth - 300), top: hover.y + 16 }}>
          <p className="font-semibold">{ht.is_milestone ? "◆ " : ""}{ht.name}</p>
          <p className="opacity-80">{TASK_STATUS_LABEL[ht.status]}{ht.owner_name ? ` · ${ht.owner_name}` : ""}</p>
          <p className="opacity-80">{ht.is_milestone ? fmt(ht.due_date) : `${fmt(ht.start_date)} → ${fmt(ht.due_date)}`}</p>
          {!ht.is_milestone && <p className="opacity-80">{formatHours(ht.logged_hours)}h logged{ht.estimated_hours ? ` of ${formatHours(ht.estimated_hours)}h` : ""}</p>}
          {ht.depends_on.length > 0 && <p className="opacity-80 mt-1">Depends on: {ht.depends_on.map((i) => names.get(i) ?? "?").join(", ")}</p>}
          {ht.schedule_conflict && <p className="text-[#ffb4a8] mt-1">Planned to start before a predecessor finishes.</p>}
        </div>
      )}
    </div>
  );
}
