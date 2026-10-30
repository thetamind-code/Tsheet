"""
Builds the Organization -> Admin -> Manager (reports-to chain) -> Project -> Employee
tree for the hierarchy page. People show whether or not projects exist; the project
filter is optional and only narrows the tree.
Employees on a project come from its members and its assignments (an
assignment adds the person to the project, so they overlap); a person with
an assignment shows their project role and dates. Optionally filtered to one
organization, project manager or project.
"""
from app.db.database import Database
from app.gateway.errors import ForbiddenError
from app.models.hierarchy import (
    HierarchyOption,
    HierarchyOptions,
    HierarchyManager,
    HierarchyMember,
    HierarchyOrganization,
    HierarchyOut,
    HierarchyProject,
)
from app.repositories import hierarchy_repo


def _with_reports(users: dict[str, dict], manager_id: str) -> list[str]:
    """The manager plus everyone below them in the reports-to chain."""
    children: dict[str, list[str]] = {}
    for u in users.values():
        if u.get("manager_id"):
            children.setdefault(u["manager_id"], []).append(u["id"])
    out, stack = [], [manager_id]
    while stack:
        uid = stack.pop()
        if uid in out:
            continue
        out.append(uid)
        stack.extend(children.get(uid, []))
    return out


def build(
    db: Database, *, project_id: str | None, manager_id: str | None, organization_id: str | None = None,
    viewer_manager_id: str | None = None,
) -> HierarchyOut:
    """`viewer_manager_id` limits the tree to that manager and everyone below them (a manager's own view): their
    projects and their reports' projects, the people on those and the employees reporting to them. Nobody above
    them, beside them or outside it is ever included."""
    users = {u["id"]: u for u in hierarchy_repo.list_users(db)}
    scope: set[str] | None = None
    above: set[str] = set()  # a manager's own bosses, shown only as the path down to them
    options: HierarchyOptions | None = None
    if viewer_manager_id:
        scope = set(_with_reports(users, viewer_manager_id))
        boss = users.get(viewer_manager_id, {}).get("manager_id")
        while boss and boss in users and boss not in above and boss != viewer_manager_id:
            above.add(boss)
            boss = users[boss].get("manager_id")
        if manager_id and manager_id not in scope:
            raise ForbiddenError("You can only see the people and projects under you.")
        manager_id = manager_id or viewer_manager_id
        scoped_projects = hierarchy_repo.list_projects(db, None, sorted(scope), None)
        if project_id and project_id not in {p["id"] for p in scoped_projects}:
            raise ForbiddenError("You can only see the projects under you.")
        org_names = {p["organization_id"]: p["organization_name"] for p in scoped_projects if p["organization_id"]}
        options = HierarchyOptions(
            organizations=sorted((HierarchyOption(id=i, name=n) for i, n in org_names.items()), key=lambda o: o.name.lower()),
            managers=sorted(
                (HierarchyOption(id=uid, name=users[uid]["full_name"]) for uid in scope
                 if users[uid]["role"] in ("manager", "admin") and not users[uid].get("is_superuser")),
                key=lambda o: o.name.lower(),
            ),
            projects=[HierarchyOption(id=p["id"], name=p["name"], manager_id=p["manager_id"], organization_id=p["organization_id"]) for p in scoped_projects],
        )
    # Filtering by a manager includes everyone who reports to them (any depth),
    # so a senior manager with no projects of their own still shows their teams.
    manager_ids = _with_reports(users, manager_id) if manager_id else None
    projects = hierarchy_repo.list_projects(db, project_id, manager_ids, organization_id)
    ids = [p["id"] for p in projects]

    members: dict[str, dict[str, HierarchyMember]] = {pid: {} for pid in ids}
    for m in hierarchy_repo.list_members(db, ids):
        members[m["project_id"]][m["user_id"]] = HierarchyMember(id=m["user_id"], name=m["full_name"], email=m["email"], role=m["role"])
    for a in hierarchy_repo.list_assignments(db, ids):
        # Latest assignment wins when someone has several on one project.
        members[a["project_id"]][a["user_id"]] = HierarchyMember(
            id=a["user_id"],
            name=a["full_name"],
            email=a["email"],
            role=a["role"],
            role_name=a["role_name"],
            start_date=str(a["start_date"])[:10],
            end_date=str(a["end_date"])[:10],
        )

    # organization -> admins / managers (reports-to chain) -> projects -> people.
    #  * Admins always sit directly under the organization, at the same level.
    #  * Everyone else hangs under whoever they report to, so the immediate
    #    manager under an admin is whoever has "Reports To = that admin".
    #  * A manager shows even with no project of their own, so the chain is
    #    complete (e.g. a manager who only reports to another manager).
    is_person = lambda u: u["role"] in ("manager", "admin") and not u.get("is_superuser")
    people = {uid for uid, u in users.items() if is_person(u)}
    admins = {uid for uid in people if users[uid]["role"] == "admin"}
    filtering = bool(project_id or manager_id)

    # Each admin / manager belongs to ONE organization, so every organization shows its own separate chain:
    #  * an admin: the organization they are tied to,
    #  * a manager: the organization(s) of the projects they manage, else of projects they work on,
    #    else whoever they report to; None = no organization.
    all_projects = hierarchy_repo.list_projects(db, None, None, None)
    managed: dict[str, set] = {}
    for p in all_projects:
        if p["manager_id"] in people:
            managed.setdefault(p["manager_id"], set()).add(p["organization_id"])
    worked: dict[str, set] = {}
    for m in hierarchy_repo.list_all_project_people(db):
        if m["user_id"] in people:
            worked.setdefault(m["user_id"], set()).add(m["organization_id"])

    home: dict[str, set] = {}

    def home_of(uid: str, trail: tuple[str, ...] = ()) -> set:
        if uid in home:
            return home[uid]
        u = users[uid]
        if u["role"] == "admin":
            result = {u.get("organization_id")}
        elif managed.get(uid):
            result = set(managed[uid])
        elif worked.get(uid):
            result = set(worked[uid])
        else:
            boss = u.get("manager_id")
            result = home_of(boss, trail + (uid,)) if boss in people and boss not in trail and boss != uid else {None}
        home[uid] = result
        return result

    for uid in people:
        home_of(uid)
    placed = lambda uid, org_key: org_key in home[uid]
    presence: dict[str | None, set[str]] = {}  # org -> managers who manage the filtered projects
    for p in projects:
        if p["manager_id"] in people:
            presence.setdefault(p["organization_id"], set()).add(p["manager_id"])

    orgs: dict[str | None, HierarchyOrganization] = {}
    # The hierarchy does not depend on projects: every organization is shown with its
    # people. Only picking a specific project narrows it to that project's organization.
    if not project_id:
        for o in hierarchy_repo.list_organizations(db, organization_id):
            orgs[o["id"]] = HierarchyOrganization(id=o["id"], name=o["name"], managers=[])
    nodes: dict[tuple[str | None, str | None], HierarchyManager] = {}

    def person_node(org: HierarchyOrganization, user_id: str, trail: tuple[str, ...] = ()) -> HierarchyManager:
        key = (org.id, user_id)
        if key in nodes:
            return nodes[key]
        u = users[user_id]
        node = HierarchyManager(id=user_id, name=u["full_name"], email=u["email"], role=u["role"], projects=[], reports=[])
        nodes[key] = node
        boss_id = u.get("manager_id")
        # Admins are never nested; `trail` guards against a corrupt loop (the API prevents loops).
        if u["role"] != "admin" and boss_id in people and boss_id != user_id and boss_id not in trail and placed(boss_id, org.id) and (scope is None or boss_id in scope or boss_id in above):
            person_node(org, boss_id, trail + (user_id,)).reports.append(node)
        else:
            org.managers.append(node)
        return node

    for p in projects:
        org_key = p["organization_id"]
        if org_key not in orgs:
            orgs[org_key] = HierarchyOrganization(
                id=org_key, name=p["organization_name"] or "No organization", managers=[]
            )
        org = orgs[org_key]
        if p["manager_id"] in people:
            holder = person_node(org, p["manager_id"])
        else:
            holder = nodes.get((org_key, None))
            if holder is None:
                holder = HierarchyManager(id=None, name="No manager assigned", email=None, projects=[], reports=[])
                nodes[(org_key, None)] = holder
                org.managers.append(holder)
        holder.projects.append(
            HierarchyProject(
                id=p["id"],
                name=p["name"],
                status=p["status"],
                members=sorted(members[p["id"]].values(), key=lambda m: m.name.lower()),
            )
        )

    # People whose organization is none get a "No organization" group, but only when no organization or project is picked.
    candidates = people if not filtering else (set(manager_ids or []) & people)
    if not project_id and not organization_id and None not in orgs and any(None in home[u] for u in candidates):
        orgs[None] = HierarchyOrganization(id=None, name="No organization", managers=[])
    for org_key, org in orgs.items():
        extra = set(presence.get(org_key, set()))
        if not filtering:
            extra |= {u for u in people if placed(u, org_key)}
        elif manager_ids:
            # the chosen manager and everyone reporting to them, each in their own organization only
            extra |= {u for u in set(manager_ids) & people if placed(u, org_key)}
        if above and manager_id == viewer_manager_id:
            # The path above the viewer (their manager, up to the org admin), so they see where they sit.
            extra |= {u for u in above & people if placed(u, org_key)}
        for uid in sorted(extra, key=lambda i: users[i]["full_name"].lower()):
            person_node(org, uid)

    if not project_id:
        # Employees hang under the manager/admin they report to, project or not.
        # (Anyone already listed on one of that person's projects is not repeated.)
        direct: dict[str, list[dict]] = {}
        for u in users.values():
            if u["role"] == "employee" and not u.get("is_superuser") and u.get("manager_id") in people:
                direct.setdefault(u["manager_id"], []).append(u)
        for (_org, uid), node in nodes.items():
            if uid is None or uid in above:
                continue  # people above the viewer are shown as a path only, never expanded
            on_project = {m.id for p in node.projects for m in p.members}
            node.employees = [
                HierarchyMember(id=e["id"], name=e["full_name"], email=e["email"], role="employee")
                for e in sorted(direct.get(uid, []), key=lambda x: x["full_name"].lower())
                if e["id"] not in on_project
            ]

    if manager_id:
        # Filtering by a manager hides organizations they have no part in.
        orgs = {k: o for k, o in orgs.items() if o.managers}

    def sort_chain(managers: list[HierarchyManager]) -> None:
        # Admins first, then managers, then the "no manager assigned" bucket.
        managers.sort(key=lambda m: (m.id is None, m.role != "admin", m.name.lower()))
        for m in managers:
            sort_chain(m.reports)

    for org in orgs.values():
        sort_chain(org.managers)
    ordered = sorted(orgs.values(), key=lambda o: (o.id is None, o.name.lower()))
    return HierarchyOut(organizations=ordered, options=options)
