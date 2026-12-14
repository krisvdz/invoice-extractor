"""Modelo de dados.

DECISÃO: os campos extraídos ficam numa coluna JSON (JSONB no PostgreSQL) em vez
de várias tabelas. A estrutura da fatura é lida e editada sempre como um todo, e
o formato varia entre fornecedores. O custo é perder consultas SQL por campo
(ex.: "total > 1000"); se isso for preciso, promove-se esses campos a colunas.
"""

import enum
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, Enum, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")


def _now() -> datetime:
    return datetime.now(UTC)


class InvoiceStatus(enum.StrEnum):
    PROCESSING = "processing"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    FAILED = "failed"


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(50))
    stored_path: Mapped[str] = mapped_column(String(500))
    status: Mapped[InvoiceStatus] = mapped_column(
        Enum(InvoiceStatus, native_enum=False, length=20, values_callable=lambda e: [x.value for x in e]),
        default=InvoiceStatus.PROCESSING,
        index=True,
    )
    data: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    warnings: Mapped[list] = mapped_column(JsonType, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
