"""Product tour. Superuser builds a tour per role; everyone else just reads theirs."""
from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.dependencies import get_current_user, is_superuser, require_superuser
from app.models.tour import TourConfigIn, TourConfigOut, TourMine, TourPreferenceIn, TourRole
from app.repositories import tour_repo

router = APIRouter(tags=["tour"])

ROLES = ("admin", "manager", "employee")


def _config(db: Database, role: str) -> TourConfigOut:
    return TourConfigOut(
        role=role,
        enabled=tour_repo.role_enabled(db, role),
        steps=tour_repo.list_steps(db, role),
        updated_at=tour_repo.config_updated_at(db, role),
    )


@router.get("/tour/me", response_model=TourMine)
def my_tour(
    replay: bool = Query(default=False, description="Ignore the user's own off switch (they asked to see the tour again)."),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    role = current_user["role"]
    mine = tour_repo.user_enabled(db, current_user["id"])
    if is_superuser(current_user) or role not in ROLES:
        return TourMine(show=False, user_enabled=mine, role=role, steps=[])
    steps = tour_repo.list_steps(db, role, only_enabled=True)
    show = (mine or replay) and tour_repo.role_enabled(db, role) and len(steps) > 0
    return TourMine(show=show, user_enabled=mine, role=role, steps=steps if show else [])


@router.put("/tour/me", response_model=TourMine)
def set_my_tour(body: TourPreferenceIn, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    tour_repo.set_user_enabled(db, current_user["id"], body.enabled)
    return my_tour(replay=False, current_user=current_user, db=db)


@router.get("/tour/config", response_model=list[TourConfigOut])
def all_configs(_: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return [_config(db, r) for r in ROLES]


@router.put("/tour/config/{role}", response_model=TourConfigOut)
def save_config(role: TourRole, body: TourConfigIn, _: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    # Text is already screened for scripts/SQL by the input-guard middleware.
    steps = [{"target": s.target, "title": s.title, "message": s.message, "enabled": s.enabled, "page": s.page, "selector": s.selector} for s in body.steps]
    tour_repo.save_config(db, role, body.enabled, steps)
    return _config(db, role)
