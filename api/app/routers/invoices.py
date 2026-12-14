"""Endpoints de faturas.

Fluxo: upload -> (background) extração com LLM -> revisão humana -> aprovação -> CSV.
"""

import logging
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db import get_db
from app.models import Invoice, InvoiceStatus
from app.schemas import InvoiceOut, InvoiceUpdate
from app.services.export import invoices_to_csv
from app.services.extraction import ExtractionError, Extractor, build_extractor
from app.services.validation import compute_warnings

logger = logging.getLogger("invoice_extractor")
router = APIRouter(prefix="/api/invoices", tags=["invoices"])

# tipo MIME -> (extensão, assinatura "magic bytes" do início do ficheiro)
ALLOWED_TYPES: dict[str, tuple[str, tuple[bytes, ...]]] = {
    "application/pdf": (".pdf", (b"%PDF",)),
    "image/png": (".png", (b"\x89PNG\r\n\x1a\n",)),
    "image/jpeg": (".jpg", (b"\xff\xd8\xff",)),
}


def get_extractor() -> Extractor:
    try:
        return build_extractor()
    except ExtractionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _get_or_404(db: Session, invoice_id: str) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Fatura não encontrada")
    return invoice


def process_invoice(invoice_id: str, session_factory: sessionmaker, extractor: Extractor) -> None:
    """Corre fora do pedido HTTP, por isso abre a sua própria sessão."""
    with session_factory() as db:
        invoice = db.get(Invoice, invoice_id)
        if invoice is None:
            return
        try:
            content = Path(invoice.stored_path).read_bytes()
            data = extractor.extract(content, invoice.content_type)
            invoice.data = data.model_dump(mode="json")
            invoice.warnings = compute_warnings(data)
            invoice.status = InvoiceStatus.PENDING_REVIEW
            invoice.error = None
        except ExtractionError as exc:
            invoice.status = InvoiceStatus.FAILED
            invoice.error = str(exc)
        except Exception:  # noqa: BLE001 - nunca deixar a fatura presa em "processing"
            logger.exception("Erro inesperado ao processar a fatura %s", invoice_id)
            invoice.status = InvoiceStatus.FAILED
            invoice.error = "Erro inesperado ao processar a fatura"
        db.commit()


@router.post("", response_model=InvoiceOut, status_code=202)
def upload_invoice(
    file: UploadFile,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    extractor: Extractor = Depends(get_extractor),
    settings: Settings = Depends(get_settings),
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="Tipo não suportado. Usa PDF, PNG ou JPEG")

    limit = settings.max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=413, detail=f"Ficheiro maior que {settings.max_upload_mb} MB")

    extension, signatures = ALLOWED_TYPES[file.content_type]
    # Não confiar no Content-Type enviado pelo cliente: confirmar pelo conteúdo.
    if not content.startswith(signatures):
        raise HTTPException(status_code=415, detail="O conteúdo não corresponde ao tipo indicado")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    # Nome no disco gerado por nós: evita path traversal com nomes como "../../x".
    stored_path = upload_dir / f"{uuid4()}{extension}"
    stored_path.write_bytes(content)

    invoice = Invoice(
        filename=(file.filename or "fatura")[:255],
        content_type=file.content_type,
        stored_path=str(stored_path),
    )
    db.add(invoice)
    db.commit()

    background_tasks.add_task(process_invoice, invoice.id, sessionmaker(bind=db.get_bind()), extractor)
    return invoice


@router.get("", response_model=list[InvoiceOut])
def list_invoices(
    status: InvoiceStatus | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = select(Invoice).order_by(Invoice.created_at.desc()).limit(limit).offset(offset)
    if status:
        query = query.where(Invoice.status == status)
    return db.scalars(query).all()


# Rota fixa ANTES de "/{invoice_id}", senão "export.csv" seria lido como um id.
@router.get("/export.csv")
def export_csv(db: Session = Depends(get_db)):
    approved = db.scalars(
        select(Invoice).where(Invoice.status == InvoiceStatus.APPROVED).order_by(Invoice.approved_at)
    ).all()
    return Response(
        content=invoices_to_csv(approved),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="invoices.csv"'},
    )


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: str, db: Session = Depends(get_db)):
    return _get_or_404(db, invoice_id)


@router.get("/{invoice_id}/file")
def get_invoice_file(invoice_id: str, db: Session = Depends(get_db)):
    invoice = _get_or_404(db, invoice_id)
    path = Path(invoice.stored_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Ficheiro não encontrado")
    return FileResponse(path, media_type=invoice.content_type)


@router.patch("/{invoice_id}", response_model=InvoiceOut)
def update_invoice(invoice_id: str, body: InvoiceUpdate, db: Session = Depends(get_db)):
    invoice = _get_or_404(db, invoice_id)
    if invoice.status in (InvoiceStatus.PROCESSING, InvoiceStatus.APPROVED):
        raise HTTPException(status_code=409, detail="Esta fatura já não pode ser editada")
    invoice.data = body.data.model_dump(mode="json")
    invoice.warnings = compute_warnings(body.data)
    # Uma fatura que falhou volta a ser revisável quando o utilizador preenche os dados.
    invoice.status = InvoiceStatus.PENDING_REVIEW
    invoice.error = None
    db.commit()
    return invoice


@router.post("/{invoice_id}/approve", response_model=InvoiceOut)
def approve_invoice(invoice_id: str, db: Session = Depends(get_db)):
    invoice = _get_or_404(db, invoice_id)
    if invoice.status != InvoiceStatus.PENDING_REVIEW or invoice.data is None:
        raise HTTPException(status_code=409, detail="Só é possível aprovar faturas em revisão")
    invoice.status = InvoiceStatus.APPROVED
    invoice.approved_at = datetime.now(UTC)
    db.commit()
    return invoice


@router.post("/{invoice_id}/retry", response_model=InvoiceOut, status_code=202)
def retry_invoice(
    invoice_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    extractor: Extractor = Depends(get_extractor),
):
    invoice = _get_or_404(db, invoice_id)
    if invoice.status != InvoiceStatus.FAILED:
        raise HTTPException(status_code=409, detail="Só é possível repetir faturas que falharam")
    invoice.status = InvoiceStatus.PROCESSING
    invoice.error = None
    db.commit()
    background_tasks.add_task(process_invoice, invoice.id, sessionmaker(bind=db.get_bind()), extractor)
    return invoice


@router.delete("/{invoice_id}", status_code=204)
def delete_invoice(invoice_id: str, db: Session = Depends(get_db)):
    invoice = _get_or_404(db, invoice_id)
    Path(invoice.stored_path).unlink(missing_ok=True)
    db.delete(invoice)
    db.commit()
