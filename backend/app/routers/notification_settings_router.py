"""Admin endpoints to switch notifications on/off and tune the overdue reminders."""
from typing import Optional

from fastapi import APIRouter, Depends

from app.db.database import Database, get_db
from app.dependencies import require_admin
from app.models.notification_setting import NotificationSettingsOut, NotificationSettingUpdate, RunChecksOut
from app.services import notification_service

router = APIRouter(prefix="/notification-settings", tags=["notification-settings"])


@router.get("", response_model=NotificationSettingsOut)
def get_settings(scope: Optional[str] = None, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return notification_service.get_settings(db, current_user, scope)


@router.put("/{type_key}", response_model=NotificationSettingsOut)
def update_setting(type_key: str, payload: NotificationSettingUpdate, scope: Optional[str] = None,
                   current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return notification_service.update_setting(db, current_user, scope, type_key, payload)


@router.delete("/{type_key}", response_model=NotificationSettingsOut)
def reset_setting(type_key: str, scope: Optional[str] = None,
                  current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Back to the default (for an organization: follow the global setting again)."""
    return notification_service.reset_setting(db, current_user, scope, type_key)


@router.post("/run-checks", response_model=RunChecksOut)
def run_checks(type_key: Optional[str] = None, scope: Optional[str] = None, force: bool = False,
               current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Send the overdue reminders now instead of waiting for the next scheduled check. With `type_key` only that
    reminder; with `force` ("Send now") everyone it applies to gets it regardless of earlier reminders. An
    organization's admin (or the superuser viewing one organization) only reaches that organization's people."""
    created = notification_service.send_now(db, current_user, scope, type_key, force)
    return RunChecksOut(created=created)
