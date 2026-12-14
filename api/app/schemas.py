"""Schemas Pydantic: o contrato entre a API, o LLM e o frontend.

CONCEITO: o mesmo `InvoiceData` serve para três coisas:
  1. descrever ao LLM o JSON que ele deve devolver (via JSON Schema);
  2. validar o que o LLM devolveu (nunca confiar cegamente na resposta);
  3. validar o que o utilizador edita no ecrã de revisão.

Dinheiro usa Decimal, nunca float: 0.1 + 0.2 != 0.3 em vírgula flutuante.
"""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import InvoiceStatus


class LineItem(BaseModel):
    description: str = Field(description="Descrição da linha, como aparece na fatura")
    quantity: Decimal | None = Field(default=None, description="Quantidade, se indicada")
    unit_price: Decimal | None = Field(default=None, description="Preço unitário, se indicado")
    total: Decimal | None = Field(default=None, description="Total da linha, se indicado")


class InvoiceData(BaseModel):
    supplier_name: str | None = Field(default=None, description="Nome do fornecedor/emissor")
    supplier_tax_id: str | None = Field(default=None, description="NIF/VAT do fornecedor")
    invoice_number: str | None = Field(default=None, description="Número da fatura")
    issue_date: date | None = Field(default=None, description="Data de emissão (AAAA-MM-DD)")
    due_date: date | None = Field(default=None, description="Data de vencimento (AAAA-MM-DD)")
    currency: str | None = Field(default=None, min_length=3, max_length=3, description="Moeda ISO 4217, ex.: EUR")
    subtotal: Decimal | None = Field(default=None, description="Total sem impostos")
    tax_total: Decimal | None = Field(default=None, description="Total de impostos (IVA)")
    total: Decimal | None = Field(default=None, description="Total a pagar")
    line_items: list[LineItem] = Field(default_factory=list)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    content_type: str
    status: InvoiceStatus
    data: InvoiceData | None
    warnings: list[str]
    error: str | None
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None


class InvoiceUpdate(BaseModel):
    data: InvoiceData
