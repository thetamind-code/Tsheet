from fastapi import APIRouter, Depends

from app.db.database import Database, get_db
from app.dependencies import get_current_user
from app.models.common import Message
from app.repositories import notification_repo

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def list_notifications(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    return notification_repo.list_for_user(db, current_user["id"])


@router.post("/{notification_id}/read", response_model=Message)
def mark_read(notification_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    notification_repo.mark_read(db, notification_id, current_user["id"])
    return Message(message="Marked as read.")


@router.post("/read-all", response_model=Message)
def mark_all_read(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    notification_repo.mark_all_read(db, current_user["id"])
    return Message(message="All notifications marked as read.")
