import base64
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import anthropic
import pytest

from app.models import Invoice
from app.schemas import InvoiceData, LineItem
from app.services.export import invoices_to_csv
from app.services.extraction import ClaudeExtractor, ExtractionError
from app.services.validation import compute_warnings


def valid_data(**overrides) -> InvoiceData:
    base = dict(
        supplier_name="ACME",
        invoice_number="1",
        issue_date=date(2026, 1, 10),
        currency="EUR",
        subtotal=Decimal("100"),
        tax_total=Decimal("23"),
        total=Decimal("123"),
    )
    return InvoiceData(**{**base, **overrides})


# ---------- validação ----------


def test_consistent_invoice_has_no_warnings():
    assert compute_warnings(valid_data()) == []


def test_reports_missing_required_fields():
    warnings = compute_warnings(valid_data(supplier_name=None, total=None))
    assert "Campo em falta: fornecedor" in warnings
    assert "Campo em falta: total" in warnings


def test_detects_total_mismatch_beyond_tolerance_only():
    assert compute_warnings(valid_data(total=Decimal("123.01"))) == []
    assert any("não bate com o total" in w for w in compute_warnings(valid_data(total=Decimal("130"))))


def test_detects_line_items_not_matching_subtotal():
    data = valid_data(line_items=[LineItem(description="x", total=Decimal("40"))])
    assert any("soma das linhas" in w for w in compute_warnings(data))


def test_detects_due_date_before_issue_date():
    data = valid_data(due_date=date(2026, 1, 1))
    assert any("anterior" in w for w in compute_warnings(data))


# ---------- CSV ----------


def test_csv_escapes_formula_injection():
    invoice = Invoice(data=valid_data(supplier_name='=HYPERLINK("http://evil")').model_dump(mode="json"))
    line = invoices_to_csv([invoice]).splitlines()[1]
    assert "'=HYPERLINK" in line


# ---------- ClaudeExtractor (com cliente falso, sem rede) ----------


class FakeAnthropic:
    def __init__(self, response=None, error=None):
        self.calls = []
        self._response = response
        self._error = error
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return self._response


def tool_response(payload):
    return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=payload)])


def test_claude_extractor_sends_pdf_as_document_and_forces_tool():
    client = FakeAnthropic(tool_response({"supplier_name": "ACME", "total": "10.50", "currency": "EUR"}))

    data = ClaudeExtractor(client, "modelo-x").extract(b"%PDF-1.4", "application/pdf")

    call = client.calls[0]
    assert call["model"] == "modelo-x"
    assert call["tool_choice"] == {"type": "tool", "name": "record_invoice"}
    block = call["messages"][0]["content"][0]
    assert block["type"] == "document"
    assert base64.b64decode(block["source"]["data"]) == b"%PDF-1.4"
    assert data.total == Decimal("10.50")


def test_claude_extractor_sends_images_as_image_block():
    client = FakeAnthropic(tool_response({}))
    ClaudeExtractor(client, "m").extract(b"\x89PNG", "image/png")
    assert client.calls[0]["messages"][0]["content"][0]["type"] == "image"


def test_claude_extractor_rejects_invalid_model_output():
    client = FakeAnthropic(tool_response({"currency": "EURO"}))
    with pytest.raises(ExtractionError, match="inválida"):
        ClaudeExtractor(client, "m").extract(b"%PDF", "application/pdf")


def test_claude_extractor_fails_when_model_returns_no_tool_call():
    client = FakeAnthropic(SimpleNamespace(content=[SimpleNamespace(type="text", text="olá")]))
    with pytest.raises(ExtractionError, match="estruturados"):
        ClaudeExtractor(client, "m").extract(b"%PDF", "application/pdf")


def test_claude_extractor_wraps_api_errors():
    error = anthropic.APIConnectionError(request=SimpleNamespace())
    with pytest.raises(ExtractionError, match="Falha ao contactar"):
        ClaudeExtractor(FakeAnthropic(error=error), "m").extract(b"%PDF", "application/pdf")
