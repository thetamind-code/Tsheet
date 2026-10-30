"""Conversational insights: describe a chart in plain language, get the chart's data back."""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.db.database import Database, get_db
from app.dependencies import require_admin, require_feature
from app.services import insights_service

router = APIRouter(prefix="/insights", tags=["insights"], dependencies=[Depends(require_feature("advanced_insights"))])


class ChartRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)
    # The spec of the chart currently shown, so "make it a pie chart" can change it instead of starting over.
    previous_spec: Optional[dict] = None


@router.post("/chart")
def build_chart(payload: ChartRequest, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return insights_service.build_chart(db, current_user, payload.prompt, payload.previous_spec)


@router.get("/status")
def model_status(current_user: dict = Depends(require_admin)):
    """Whether the AI model endpoint is configured and answering."""
    return insights_service.status()
