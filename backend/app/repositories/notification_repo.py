"""Raw, parameterized SQL for `notifications`."""
from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


def create(db: Database, user_id: str, message: str) -> dict:
    notif_id = new_uuid()
    db.execute_write(
        "INSERT INTO notifications (id, user_id, message, is_read, created_at) VALUES (?, ?, ?, 0, ?)",
        (notif_id, user_id, message, utcnow_iso()),
    )
    return db.fetch_one("SELECT * FROM notifications WHERE id = ?", (notif_id,))


def list_for_user(db: Database, user_id: str, unread_only: bool = False) -> list[dict]:
    query = "SELECT * FROM notifications WHERE user_id = ?"
    params = [user_id]
    if unread_only:
        query += " AND is_read = 0"
    query += " ORDER BY created_at DESC LIMIT 50"
    return db.fetch_all(query, params)


def mark_read(db: Database, notification_id: str, user_id: str) -> None:
    db.execute_write(
        "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
        (notification_id, user_id),
    )


def mark_all_read(db: Database, user_id: str) -> None:
    db.execute_write(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ?",
        (user_id,),
    )
