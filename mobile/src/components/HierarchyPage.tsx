// User Hierarchy — admins see everyone; a manager sees only the people and projects under them. A left-to-right tree of
// Organization -> Manager (and the managers they report to, as a chain) ->
// Project -> Employee, filterable by organization, manager or project, with
// zoom in / out / fit controls (buttons or Ctrl+scroll), drag-to-pan and
// click-to-collapse on any branch. It re-reads the data when you return to the
// tab, every 30 seconds, and from the Refresh button, so changes made on other
// pages (who reports to whom, assignments, project managers) show up without a
// page reload — without resetting your zoom or collapsed branches.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Panel } from "../lib/ui";
import {
  hierarchyApi,
  organizationsApi,
  projectsApi,
  usersApi,
  type HierarchyManager,
  type HierarchyOut,
  type OrganizationOut,
  type ProjectOut,
} from "../lib/api";

type Kind = "root" | "org" | "admin" | "manager" | "project" | "member-manager" | "employee";
interface TNode {
  key: string;
  kind: Kind;
  title: string;
  sub?: string;
  /** Small label in the node's corner — so levels differ by more than colour. */
  tag?: string;
  children: TNode[];
}
interface Placed extends TNode {
  x: number;
  y: number;
  parent?: Placed;
  collapsed: boolean;
}

const NODE_W = 210;
const NODE_H = 54;
const GAP_X = 72;
const GAP_Y = 14;
const PAD = 24;
const MIN_ZOOM = 0.25;
const MAX_ZOOM = 2;

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function managerNode(orgKey: string, m: HierarchyManager): TNode {
  const projectNodes: TNode[] = m.projects.map((p) => ({
    key: `p:${p.id}`,
    kind: "project" as Kind,
    tag: "Project",
    title: p.name,
    sub: `${p.status} · ${plural(p.members.length, "employee")}`,
    children: p.members.map((u) => ({
      key: `u:${p.id}:${u.id}`,
      // A manager working on a project is drawn as a manager, not as an employee.
      kind: (u.role === "manager" || u.role === "admin" ? "member-manager" : "employee") as Kind,
      tag: u.role === "admin" ? "Admin" : u.role === "manager" ? "Manager" : "Employee",
      title: u.name,
      sub: u.role_name ? `${u.role_name}${u.start_date ? ` · ${u.start_date} → ${u.end_date}` : ""}` : u.email,
      children: [],
    })),
  }));
  // Managers who report to this one come first, then this manager's own projects.
  const reportNodes = m.reports.map((r) => managerNode(orgKey, r));
  // Employees who report straight to this person, whether or not they are on a project.
  const employeeNodes: TNode[] = (m.employees ?? []).map((u) => ({
    key: `e:${orgKey}:${m.id}:${u.id}`,
    kind: "employee" as Kind,
    tag: "Employee",
    title: u.name,
    sub: u.email,
    children: [],
  }));
  return {
    key: `m:${orgKey}:${m.id ?? "none"}`,
    kind: (m.role === "admin" ? "admin" : "manager") as Kind,
    tag: m.role === "admin" ? "Admin" : m.id ? "Manager" : undefined,
    title: m.name,
    sub: m.id ? [m.email, m.reports.length ? `${plural(m.reports.length, "direct report")}` : null, m.employees?.length ? plural(m.employees.length, "employee") : null].filter(Boolean).join(" · ") : "Projects without a manager",
    children: [...reportNodes, ...employeeNodes, ...projectNodes],
  };
}

const countManagers = (ms: HierarchyManager[]): number => ms.reduce((n, m) => n + (m.id ? 1 : 0) + countManagers(m.reports), 0);
const countProjects = (ms: HierarchyManager[]): number => ms.reduce((n, m) => n + m.projects.length + countProjects(m.reports), 0);

function buildTree(data: HierarchyOut): TNode {
  const orgNodes: TNode[] = data.organizations.map((o) => {
    const orgKey = o.id ?? "none";
    return {
      key: `o:${orgKey}`,
      kind: "org" as Kind,
      title: o.name,
      sub: `${plural(countManagers(o.managers), "manager")} · ${plural(countProjects(o.managers), "project")}`,
      children: o.managers.map((m) => managerNode(orgKey, m)),
    };
  });
  // A single organization is the root itself; several hang off a shared root.
  if (orgNodes.length === 1) return orgNodes[0];
  return { key: "root", kind: "root", title: "All organizations", sub: plural(orgNodes.length, "organization"), children: orgNodes };
}

/** Tidy left-to-right layout: leaves stack vertically, parents centre on their children. */
function layout(root: TNode, collapsed: Set<string>) {
  const placed: Placed[] = [];
  let nextY = PAD;
  function walk(n: TNode, depth: number, parent?: Placed): Placed {
    const isCollapsed = collapsed.has(n.key) && n.children.length > 0;
    const me: Placed = { ...n, x: PAD + depth * (NODE_W + GAP_X), y: 0, parent, collapsed: isCollapsed };
    placed.push(me);
    const kids = isCollapsed ? [] : n.children.map((c) => walk(c, depth + 1, me));
    if (kids.length === 0) {
      me.y = nextY;
      nextY += NODE_H + GAP_Y;
    } else {
      me.y = (kids[0].y + kids[kids.length - 1].y) / 2;
    }
    return me;
  }
  walk(root, 0);
  const width = Math.max(...placed.map((p) => p.x)) + NODE_W + PAD;
  const height = nextY - GAP_Y + PAD;
  return { placed, width, height };
}

// Each level looks different: organization (brass), admin (dark, brass edge),
// manager (solid navy), project (white, brass edge), a manager on a project
// (navy outline on light blue) and an employee (soft green, thin edge).
const KIND_STYLE: Record<Kind, string> = {
  root: "bg-sidebar text-sidebar-fg border-brass",
  org: "bg-brass text-white border-brass",
  admin: "bg-sidebar text-sidebar-fg border-brass border-2",
  manager: "bg-primary text-primary-foreground border-primary",
  project: "bg-surface text-ink border-brass",
  "member-manager": "bg-primary-soft text-ink border-primary border-2",
  employee: "bg-success-bg text-ink border-line",
};
const KIND_SUB: Record<Kind, string> = {
  root: "text-sidebar-fg-muted",
  org: "text-white/80",
  admin: "text-sidebar-fg-muted",
  manager: "text-primary-foreground/80",
  project: "text-ink-soft",
  "member-manager": "text-ink-soft",
  employee: "text-ink-soft",
};

const selectCls = "h-9 rounded-md border border-line bg-surface px-2.5 text-sm text-ink min-w-[12rem]";
const ctlBtn =
  "h-8 min-w-8 px-2 rounded-md border border-line bg-surface text-sm font-semibold text-ink hover:bg-paper transition-colors disabled:opacity-40";

export default function HierarchyPage({ scoped = false }: { scoped?: boolean }) {
  const [projects, setProjects] = useState<ProjectOut[]>([]);
  const [managerUsers, setManagerUsers] = useState<{ id: string; name: string }[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  // True when the next data change is a fresh filter load (re-fit, reset
  // collapsed branches) rather than a background refresh (leave the view alone).
  const freshLoad = useRef(true);
  const lastJson = useRef("");
  const [organizationId, setOrganizationId] = useState("");
  const [organizations, setOrganizations] = useState<OrganizationOut[]>([]);
  const [managerId, setManagerId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [data, setData] = useState<HierarchyOut | null>(null);
  const [error, setError] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [zoom, setZoom] = useState(1);

  const viewport = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);

  const filters = { project_id: projectId || undefined, manager_id: managerId || undefined, organization_id: organizationId || undefined };
  const filtersRef = useRef(filters);
  filtersRef.current = filters;

  // `silent` = background refresh: keeps the current zoom, scroll and collapsed branches.
  function load(silent: boolean) {
    if (silent) setRefreshing(true);
    else {
      freshLoad.current = true;
      lastJson.current = "";
      setData(null);
      setError(false);
    }
    // An admin picks from everything; a manager's choices come with the (already scoped) response below.
    if (!scoped) {
      projectsApi.list().then(setProjects).catch(() => {});
      organizationsApi.list().then(setOrganizations).catch(() => {});
      const orgFilter = filtersRef.current.organization_id;
      if (orgFilter) {
        // A picked organization only offers the managers / admins who belong to it.
        hierarchyApi
          .get({ organization_id: orgFilter })
          .then((d) => {
            const seen = new Map<string, string>();
            const walk = (ms: HierarchyManager[]) =>
              ms.forEach((m) => {
                if (m.id) seen.set(m.id, m.name);
                walk(m.reports);
              });
            d.organizations.forEach((o) => walk(o.managers));
            setManagerUsers([...seen].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name)));
          })
          .catch(() => {});
      } else {
        usersApi
          .list()
          .then((all) =>
            setManagerUsers(
              all
                .filter((u) => (u.role === "manager" || u.role === "admin") && !u.is_superuser)
                .map((u) => ({ id: u.id, name: u.full_name }))
                .sort((a, b) => a.name.localeCompare(b.name))
            )
          )
          .catch(() => {});
      }
    }
    hierarchyApi
      .get(filtersRef.current)
      .then((d) => {
        const json = JSON.stringify(d);
        setUpdatedAt(new Date());
        setError(false);
        if (silent && json === lastJson.current) return; // nothing changed
        lastJson.current = json;
        if (scoped && d.options) {
          setManagerUsers(d.options.managers.map((m) => ({ id: m.id, name: m.name })));
          setOrganizations(d.options.organizations.map((o) => ({ id: o.id, name: o.name, is_active: true })) as OrganizationOut[]);
          setProjects(d.options.projects.map((p) => ({ id: p.id, name: p.name, manager_id: p.manager_id, organization_id: p.organization_id })) as unknown as ProjectOut[]);
        }
        setData(d);
        if (!silent) setCollapsed(new Set());
      })
      .catch(() => {
        if (!silent) setError(true);
      })
      .finally(() => setRefreshing(false));
  }

  // Load on first open and whenever a filter changes.
  useEffect(() => {
    load(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, managerId, organizationId]);

  // Keep it current: refresh when the tab regains focus and every 30 seconds.
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible") load(true);
    };
    const timer = window.setInterval(refresh, 30000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Any manager (or admin) can be filtered on — including a senior manager who
  // runs no project but has teams reporting to them.
  const managers = managerUsers;
  const projectOptions = projects.filter(
    (p) => (!organizationId || p.organization_id === organizationId) && (!managerId || p.manager_id === managerId)
  );

  const tree = useMemo(() => (data ? layout(buildTree(data), collapsed) : null), [data, collapsed]);

  function changeZoom(next: number) {
    setZoom(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(next * 100) / 100)));
  }

  function fit() {
    if (!tree || !viewport.current) return;
    const { clientWidth, clientHeight } = viewport.current;
    changeZoom(Math.min(1, clientWidth / tree.width, clientHeight / tree.height));
    viewport.current.scrollTo({ left: 0, top: 0 });
  }

  // Fit a freshly loaded tree to the viewport.
  useLayoutEffect(() => {
    if (data && freshLoad.current) {
      freshLoad.current = false;
      fit();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  // Ctrl/Cmd + wheel zooms (a non-passive listener, so we can stop the page zooming).
  useEffect(() => {
    const el = viewport.current;
    if (!el) return;
    function onWheel(e: WheelEvent) {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      setZoom((z) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round((z + (e.deltaY < 0 ? 0.1 : -0.1)) * 100) / 100)));
    }
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  });

  function onMouseDown(e: React.MouseEvent) {
    const el = viewport.current;
    if (!el) return;
    drag.current = { x: e.clientX, y: e.clientY, left: el.scrollLeft, top: el.scrollTop, moved: false };
  }
  function onMouseMove(e: React.MouseEvent) {
    const d = drag.current;
    const el = viewport.current;
    if (!d || !el) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
    el.scrollLeft = d.left - dx;
    el.scrollTop = d.top - dy;
  }
  function endDrag() {
    // Leave `moved` readable for the click that follows mouseup, then clear.
    window.setTimeout(() => (drag.current = null), 0);
  }

  function toggle(key: string) {
    if (drag.current?.moved) return; // it was a pan, not a click
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  const empty = data && data.organizations.length === 0;

  return (
    <div className="space-y-4">
      <Panel title="User Hierarchy" subtitle={scoped ? "You and the managers who report to you → their projects → employees. Only people and projects under you are shown. Click a node to collapse or expand it." : "Organization → Admin → Managers (who reports to whom) → Project → Employee. Filter by organization, manager or project; click a node to collapse or expand it."}>
        <div className="p-5 flex flex-wrap items-end gap-3">
          <label className="text-xs font-medium text-ink-soft">
            Organization
            <select
              value={organizationId}
              onChange={(e) => {
                setOrganizationId(e.target.value);
                setManagerId("");
                setProjectId("");
              }}
              className={selectCls + " block mt-1"}
            >
              <option value="">All organizations</option>
              {organizations.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                  {o.is_active ? "" : " (inactive)"}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-medium text-ink-soft">
            Manager
            <select
              value={managerId}
              onChange={(e) => {
                setManagerId(e.target.value);
                setProjectId("");
              }}
              className={selectCls + " block mt-1"}
            >
              <option value="">All managers</option>
              {managers.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-medium text-ink-soft">
            Project
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={selectCls + " block mt-1"}>
              <option value="">All projects</option>
              {projectOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          {(organizationId || managerId || projectId) && (
            <button
              onClick={() => {
                setOrganizationId("");
                setManagerId("");
                setProjectId("");
              }}
              className="h-9 px-3 text-xs font-medium text-primary hover:underline"
            >
              Clear filters
            </button>
          )}

          <div className="ml-auto flex items-center gap-3">
          <div className="flex items-center gap-2">
            {updatedAt && (
              <span className="text-[11px] text-ink-faint tabular-nums" title="Also refreshes automatically every 30 seconds">
                Updated {updatedAt.toLocaleTimeString()}
              </span>
            )}
            <button onClick={() => load(true)} disabled={refreshing} className={ctlBtn} title="Reload the hierarchy now">
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
          </div>
          <div className="flex items-center gap-1.5" role="group" aria-label="Zoom controls">
            <button onClick={() => changeZoom(zoom - 0.1)} disabled={zoom <= MIN_ZOOM} className={ctlBtn} aria-label="Zoom out" title="Zoom out">
              −
            </button>
            <span className="w-12 text-center text-xs font-mono tabular-nums text-ink-soft">{Math.round(zoom * 100)}%</span>
            <button onClick={() => changeZoom(zoom + 0.1)} disabled={zoom >= MAX_ZOOM} className={ctlBtn} aria-label="Zoom in" title="Zoom in">
              +
            </button>
            <button onClick={fit} className={ctlBtn + " ml-1"} title="Fit the whole tree in view">
              Fit
            </button>
            <button onClick={() => changeZoom(1)} className={ctlBtn} title="Actual size">
              100%
            </button>
          </div>
          </div>
        </div>
      </Panel>

      <div className="bg-surface border border-line rounded-lg overflow-hidden">
        {error && <p className="px-5 py-10 text-center text-sm text-danger">Couldn't load the hierarchy.</p>}
        {!data && !error && <p className="px-5 py-10 text-center text-sm text-ink-soft">Loading…</p>}
        {empty && <p className="px-5 py-10 text-center text-sm text-ink-soft">Nothing matches these filters.</p>}
        {tree && !empty && (
          <div
            ref={viewport}
            onMouseDown={onMouseDown}
            onMouseMove={onMouseMove}
            onMouseUp={endDrag}
            onMouseLeave={endDrag}
            className="overflow-auto cursor-grab active:cursor-grabbing select-none bg-paper"
            style={{ height: "calc(100vh - 330px)", minHeight: 360 }}
          >
            <div style={{ width: tree.width * zoom, height: tree.height * zoom }}>
              <div style={{ width: tree.width, height: tree.height, transform: `scale(${zoom})`, transformOrigin: "0 0", position: "relative" }}>
                <svg width={tree.width} height={tree.height} className="absolute inset-0 text-ink-faint pointer-events-none">
                  {tree.placed
                    .filter((n) => n.parent)
                    .map((n) => {
                      const p = n.parent!;
                      const x1 = p.x + NODE_W;
                      const y1 = p.y + NODE_H / 2;
                      const x2 = n.x;
                      const y2 = n.y + NODE_H / 2;
                      const mx = (x1 + x2) / 2;
                      return (
                        <path
                          key={n.key}
                          d={`M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`}
                          fill="none"
                          stroke="currentColor"
                          strokeWidth={1.5}
                        />
                      );
                    })}
                </svg>
                {tree.placed.map((n) => {
                  const expandable = n.children.length > 0;
                  return (
                    <div
                      key={n.key}
                      onClick={() => expandable && toggle(n.key)}
                      title={n.title}
                      className={`absolute rounded-lg border px-3 flex flex-col justify-center shadow-sm ${KIND_STYLE[n.kind]} ${
                        expandable ? "cursor-pointer" : ""
                      }`}
                      style={{ left: n.x, top: n.y, width: NODE_W, height: NODE_H }}
                    >
                      <div className="flex items-baseline gap-2">
                        <p className="text-[13px] font-semibold truncate leading-tight flex-1">{n.title}</p>
                        {n.tag && <span className="text-[9px] font-semibold uppercase tracking-wide opacity-70 flex-shrink-0">{n.tag}</span>}
                      </div>
                      {n.sub && <p className={`text-[11px] truncate leading-tight mt-0.5 ${KIND_SUB[n.kind]}`}>{n.sub}</p>}
                      {n.collapsed && (
                        <span className="absolute -right-2 -top-2 min-w-5 h-5 px-1 rounded-full bg-brass text-[10px] font-bold text-white flex items-center justify-center">
                          +{n.children.length}
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="flex flex-wrap gap-4 text-[11px] text-ink-soft px-1">
        {(
          [
            ["root", "All organizations"],
            ["org", "Organization"],
            ["admin", "Admin (under the organization)"],
            ["manager", "Manager (reports-to chain)"],
            ["project", "Project"],
            ["member-manager", "Manager on a project"],
            ["employee", "Employee (project role · assignment dates)"],
          ] as [Kind, string][]
        ).map(([k, label]) => (
          <span key={k} className="flex items-center gap-1.5">
            <span className={`inline-block w-3 h-3 rounded-sm border ${KIND_STYLE[k]}`} />
            {label}
          </span>
        ))}
        <span className="ml-auto">Tip: Ctrl + scroll to zoom, drag to pan.</span>
      </div>
    </div>
  );
}
