"""Exportação para CSV.

SEGURANÇA: "CSV injection". Se uma célula começar por = + - ou @, o Excel trata-a
como fórmula. Como o texto vem de um documento externo (e de um LLM), prefixamos
essas células com uma apóstrofe.
"""

import csv
import io
from collections.abc import Iterable

from app.models import Invoice
from app.schemas import InvoiceData

COLUMNS = [
    "invoice_number",
    "supplier_name",
    "supplier_tax_id",
    "issue_date",
    "due_date",
    "currency",
    "subtotal",
    "tax_total",
    "total",
]

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def _safe(value: object) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_DANGEROUS) else text


def invoices_to_csv(invoices: Iterable[Invoice]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    for invoice in invoices:
        if invoice.data is None:
            continue
        data = InvoiceData.model_validate(invoice.data).model_dump(mode="json")
        writer.writerow([_safe(data.get(col)) for col in COLUMNS])
    return buffer.getvalue()
