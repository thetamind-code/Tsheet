"""Invoice endpoints. See app/services/invoice_service.py. Managers see their projects' invoices; admins all."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.db.database import Database, get_db
from app.dependencies import require_roles, require_feature
from app.models.invoice import InvoiceCreate, InvoiceDetail, InvoiceSummary, MarkPaid
from app.services import invoice_service

router = APIRouter(prefix="/invoices", tags=["invoices"], dependencies=[Depends(require_feature("invoices"))])
_who = require_roles("manager", "admin")


@router.get("", response_model=list[InvoiceSummary])
def list_invoices(status: Optional[str] = Query(default=None, pattern="^(issued|paid|void)$"),
                  project_id: Optional[str] = Query(default=None), user: dict = Depends(_who), db: Database = Depends(get_db)):
    return invoice_service.list_invoices(db, user, status, project_id)


@router.post("", response_model=InvoiceDetail, status_code=201)
def create_invoice(payload: InvoiceCreate, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return invoice_service.create_invoice(db, user, payload)


@router.get("/{invoice_id}", response_model=InvoiceDetail)
def get_invoice(invoice_id: str, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return invoice_service.get_invoice(db, user, invoice_id)


@router.post("/{invoice_id}/paid", response_model=InvoiceDetail)
def mark_paid(invoice_id: str, payload: MarkPaid = MarkPaid(), user: dict = Depends(_who), db: Database = Depends(get_db)):
    return invoice_service.mark_paid(db, user, invoice_id, payload)


@router.post("/{invoice_id}/void", response_model=InvoiceDetail)
def void_invoice(invoice_id: str, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return invoice_service.void_invoice(db, user, invoice_id)


@router.get("/{invoice_id}/export")
def export_invoice(invoice_id: str, format: str = Query(default="xlsx", pattern="^(csv|xlsx)$"),
                   user: dict = Depends(_who), db: Database = Depends(get_db)):
    detail = invoice_service.get_invoice(db, user, invoice_id)
    if format == "csv":
        return Response(content=invoice_service.export_csv(detail), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{detail.invoice_number}.csv"'})
    return Response(
        content=invoice_service.export_xlsx(detail),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{detail.invoice_number}.xlsx"'},
    )
