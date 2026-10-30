"""Raw, parameterized SQL for the hierarchy view (read-only)."""
from typing import Optional

from app.db.database import Database


def list_users(db: Database) -> list[dict]:
    """Everyone, with who they report to — used to walk the manager chain."""
    return db.fetch_all("SELECT id, full_name, email, role, is_superuser, manager_id, organization_id FROM users")


def list_organizations(db: Database, organization_id: Optional[str] = None) -> list[dict]:
    """Organizations, so the tree shows them (and their admins) even before any project exists."""
    if organization_id:
        return db.fetch_all("SELECT id, name FROM organizations WHERE id = ?", (organization_id,))
    return db.fetch_all("SELECT id, name FROM organizations")


def list_projects(
    db: Database, project_id: Optional[str], manager_ids: Optional[list[str]], organization_id: Optional[str] = None
) -> list[dict]:
    sql = """
        SELECT p.id, p.name, p.status, p.manager_id, u.full_name AS manager_name, u.email AS manager_email,
               p.organization_id, o.name AS organization_name
        FROM projects p
        LEFT JOIN users u ON u.id = p.manager_id
        LEFT JOIN organizations o ON o.id = p.organization_id
        WHERE 1 = 1
    """
    params: list = []
    if project_id:
        sql += " AND p.id = ?"
        params.append(project_id)
    if manager_ids is not None:
        if not manager_ids:
            return []
        sql += f" AND p.manager_id IN ({','.join('?' for _ in manager_ids)})"
        params.extend(manager_ids)
    if organization_id:
        sql += " AND p.organization_id = ?"
        params.append(organization_id)
    sql += " ORDER BY p.name"
    return db.fetch_all(sql, tuple(params))


def list_members(db: Database, project_ids: list[str]) -> list[dict]:
    if not project_ids:
        return []
    marks = ",".join("?" for _ in project_ids)
    return db.fetch_all(
        f"""
        SELECT pm.project_id, u.id AS user_id, u.full_name, u.email, u.role
        FROM project_members pm JOIN users u ON u.id = pm.user_id
        WHERE pm.project_id IN ({marks})
        """,
        tuple(project_ids),
    )


def list_assignments(db: Database, project_ids: list[str]) -> list[dict]:
    if not project_ids:
        return []
    marks = ",".join("?" for _ in project_ids)
    return db.fetch_all(
        f"""
        SELECT a.project_id, a.user_id, u.full_name, u.email, u.role, r.name AS role_name, a.start_date, a.end_date
        FROM project_assignments a
        JOIN users u ON u.id = a.user_id
        JOIN roles r ON r.id = a.role_id
        WHERE a.project_id IN ({marks})
        ORDER BY a.start_date
        """,
        tuple(project_ids),
    )


def list_all_project_people(db: Database) -> list[dict]:
    """Everyone who is a member of, or assigned to, a project, with that project's organization."""
    return db.fetch_all(
        """
        SELECT pm.user_id, p.organization_id FROM project_members pm JOIN projects p ON p.id = pm.project_id
        UNION
        SELECT a.user_id, p.organization_id FROM project_assignments a JOIN projects p ON p.id = a.project_id
        """
    )
