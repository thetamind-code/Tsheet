"""Tasks and milestones. Reads are open to anyone on the project; writes follow task_service's rules."""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response

from app.db.database import Database, get_db
from app.dependencies import get_current_user, require_roles, require_feature
from app.models.project import ProjectImportOut
from app.models.task import TaskIn, TaskOut, TaskPerson, TaskUpdate
from app.services import task_import_service, task_service

router = APIRouter(tags=["tasks"], dependencies=[Depends(require_feature("tasks"))])


# Fixed paths are declared before "/tasks/{task_id}" so they aren't read as a task id.
@router.get("/tasks/mine", response_model=list[TaskOut])
def my_open_tasks(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    """Open tasks on the projects the caller is assigned to: what the timesheet offers to log time against."""
    return task_service.my_open_tasks(db, current_user)


@router.get("/tasks/import-template")
def download_import_template(
    project_id: Optional[str] = Query(default=None, description="Fills the example rows (and the people list) for this project"),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    return Response(
        content=task_import_service.build_template(db, current_user, project_id),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="tsheet-task-import-template.xlsx"'},
    )


@router.post("/tasks/import", response_model=ProjectImportOut)
def import_tasks(
    file: UploadFile = File(...),
    project_id: Optional[str] = Form(default=None, description="Project for rows that don't name one"),
    on_existing: str = Form(default="skip", description="skip | update, for tasks that already exist"),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Valid rows are imported even when others fail. A manager can only import into projects they manage."""
    return task_import_service.import_xlsx(
        db, file.file.read(), file.filename or "", current_user=current_user, project_id=project_id or None, on_existing=on_existing
    )


@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def list_tasks(project_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    return task_service.list_for_project(db, current_user, project_id)


@router.get("/projects/{project_id}/task-people", response_model=list[TaskPerson])
def task_people(project_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    """The people a task of this project can be assigned to (its manager, members and assigned employees)."""
    return task_service.people(db, current_user, project_id)


@router.post("/projects/{project_id}/tasks", response_model=TaskOut, status_code=201)
def create_task(
    project_id: str, payload: TaskIn, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)
):
    return task_service.create(db, current_user, project_id, payload)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: str, payload: TaskUpdate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)
):
    return task_service.update(db, current_user, task_id, payload)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    task_service.delete(db, current_user, task_id)
