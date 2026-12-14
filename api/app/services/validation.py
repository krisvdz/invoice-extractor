"""Regras de negócio sobre os dados extraídos.

CONCEITO: o LLM pode errar (ler 1.234,50 como 1234.50, trocar campos...). Em vez de
rejeitar, geramos avisos que o utilizador vê no ecrã de revisão. A decisão final é
sempre humana ("human in the loop").
"""

from decimal import Decimal

from app.schemas import InvoiceData

TOLERANCE = Decimal("0.02")

REQUIRED_FIELDS = {
    "supplier_name": "fornecedor",
    "invoice_number": "número da fatura",
    "issue_date": "data de emissão",
    "currency": "moeda",
    "total": "total",
}


def compute_warnings(data: InvoiceData) -> list[str]:
    warnings: list[str] = []

    for field, label in REQUIRED_FIELDS.items():
        if getattr(data, field) in (None, ""):
            warnings.append(f"Campo em falta: {label}")

    if data.subtotal is not None and data.tax_total is not None and data.total is not None:
        expected = data.subtotal + data.tax_total
        if abs(expected - data.total) > TOLERANCE:
            warnings.append(f"O subtotal + impostos ({expected}) não bate com o total ({data.total})")

    line_totals = [line.total for line in data.line_items if line.total is not None]
    if data.subtotal is not None and line_totals and len(line_totals) == len(data.line_items):
        lines_sum = sum(line_totals, Decimal(0))
        if abs(lines_sum - data.subtotal) > TOLERANCE:
            warnings.append(f"A soma das linhas ({lines_sum}) não bate com o subtotal ({data.subtotal})")

    if data.issue_date and data.due_date and data.due_date < data.issue_date:
        warnings.append("A data de vencimento é anterior à data de emissão")

    return warnings
