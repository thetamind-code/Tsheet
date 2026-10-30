from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status

from app.db.database import Database, get_db
from app.dependencies import get_current_user
from app.core.leave_config import MAX_IMPORT_BYTES
from app.models.leave import BalanceItem, ImportPreview, ImportResult, LeaveDecision, LeaveIn, LeaveOut, LeaveRequestOut
from app.services import leave_service as svc

router = APIRouter(prefix="/leaves", tags=["leaves"])


def _uid(user: dict) -> str:
    return user["id"]


def _org(user: dict) -> str | None:
    """users.organization_id: stored on each leave so reports can filter by organization."""
    return user.get("organization_id")


def _http(e: svc.LeaveError) -> HTTPException:
    code = {svc.NoWorkingDays: 422, svc.LeaveConflict: 409, svc.LeaveNotFound: 404, svc.LeaveForbidden: 403}.get(type(e), 400)
    return HTTPException(code, str(e))


@router.get("", response_model=list[LeaveOut])
def list_leaves(from_date: date = Query(alias="from"), to_date: date = Query(alias="to"),
                user=Depends(get_current_user), db: Database = Depends(get_db)):
    """Leaves that touch a date range (the visible calendar month)."""
    return svc.list_leaves(db, _uid(user), from_date, to_date)


@router.post("", response_model=LeaveOut, status_code=status.HTTP_201_CREATED)
def create_leave(body: LeaveIn, user=Depends(get_current_user), db: Database = Depends(get_db)):
    try:
        return svc.create_leave(db, _uid(user), _org(user), body)
    except svc.LeaveError as e:
        raise _http(e)


@router.get("/requests", response_model=list[LeaveRequestOut])
def list_requests(status_: str | None = Query(default=None, alias="status", pattern="^(pending|approved|rejected)$"),
                  user=Depends(get_current_user), db: Database = Depends(get_db)):
    """Leave requests the caller can review: a manager's reports, an admin's organization, everyone for the superuser."""
    try:
        return svc.list_requests(db, user, status_)
    except svc.LeaveError as e:
        raise _http(e)


@router.get("/team", response_model=list[LeaveRequestOut])
def team_calendar(from_date: date = Query(alias="from"), to_date: date = Query(alias="to"),
                  user=Depends(get_current_user), db: Database = Depends(get_db)):
    """Leave taken and applied by the people the caller oversees (managers, admins, superuser)."""
    try:
        return svc.list_team(db, user, from_date, to_date)
    except svc.LeaveError as e:
        raise _http(e)


@router.get("/requests/pending-count")
def pending_count(user=Depends(get_current_user), db: Database = Depends(get_db)):
    if user["role"] not in ("manager", "admin"):
        return {"count": 0}
    return {"count": svc.pending_count(db, user)}


@router.post("/{leave_id}/approve", response_model=LeaveOut)
def approve(leave_id: str, body: LeaveDecision | None = None, user=Depends(get_current_user),
            db: Database = Depends(get_db)):
    try:
        return svc.decide(db, user, leave_id, True, body.note if body else None)
    except svc.LeaveError as e:
        raise _http(e)


@router.post("/{leave_id}/reject", response_model=LeaveOut)
def reject(leave_id: str, body: LeaveDecision | None = None, user=Depends(get_current_user),
           db: Database = Depends(get_db)):
    try:
        return svc.decide(db, user, leave_id, False, body.note if body else None)
    except svc.LeaveError as e:
        raise _http(e)


@router.get("/balance", response_model=list[BalanceItem])
def balance(year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
            user=Depends(get_current_user), db: Database = Depends(get_db)):
    return svc.get_balance(db, _uid(user), year)


@router.get("/import/template")
def import_template(user=Depends(get_current_user)):
    return Response(
        content=svc.template_file(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="leave-import-template.xlsx"'},
    )


async def _read_upload(file: UploadFile) -> bytes:
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(400, "Upload an .xlsx file")
    data = await file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "File is larger than 2 MB")
    return data


@router.post("/import/preview", response_model=ImportPreview)
async def import_preview(file: UploadFile = File(...), user=Depends(get_current_user),
                         db: Database = Depends(get_db)):
    data = await _read_upload(file)
    try:
        return svc.preview_import(db, _uid(user), data)
    except svc.ImportFileError as e:
        raise HTTPException(400, str(e))


@router.post("/import", response_model=ImportResult)
async def import_leaves(file: UploadFile = File(...), user=Depends(get_current_user),
                        db: Database = Depends(get_db)):
    data = await _read_upload(file)
    try:
        return svc.commit_import(db, _uid(user), _org(user), data)
    except svc.ImportFileError as e:
        raise HTTPException(400, str(e))


@router.delete("/{leave_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_leave(leave_id: str, user=Depends(get_current_user), db: Database = Depends(get_db)):
    try:
        svc.delete_leave(db, _uid(user), leave_id)
    except svc.LeaveError as e:
        raise _http(e)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
