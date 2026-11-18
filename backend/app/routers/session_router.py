"""User session management — superuser only."""
from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.dependencies import require_superuser
from app.models.common import Message
from app.services import session_service

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.get("")
def list_sessions(
    q: str = Query(default="", description="Filter by name or email"),
    current_user: dict = Depends(require_superuser), db: Database = Depends(get_db),
):
    """Every live sign-in (one row per device/browser), newest first."""
    return session_service.list_sessions(db, search=q)


@router.delete("/{session_id}", response_model=Message)
def end_session(session_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    session_service.revoke_session(db, session_id)
    return Message(message="Session ended.")


@router.post("/users/{user_id}/end", response_model=Message)
def end_user_sessions(user_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    """Sign a person out everywhere."""
    n = session_service.revoke_user_sessions(db, user_id)
    return Message(message=f"Ended {n} session(s).")
