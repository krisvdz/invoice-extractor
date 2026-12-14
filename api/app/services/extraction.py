"""Extração de dados de faturas com um LLM.

CONCEITO: "tool use" para obter JSON fiável. Em vez de pedir "responde em JSON" e
rezar, declaramos uma ferramenta `record_invoice` cujo `input_schema` é o JSON
Schema do nosso modelo Pydantic e forçamos o modelo a chamá-la. A resposta vem já
estruturada; depois validamos com Pydantic na mesma.

CONCEITO: injeção de dependência. O resto da app só conhece o protocolo `Extractor`.
Em produção usa-se `ClaudeExtractor`; nos testes e em demos, `FakeExtractor`.
"""

import base64
from datetime import date
from decimal import Decimal
from typing import Protocol

import anthropic
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.schemas import InvoiceData, LineItem

TOOL_NAME = "record_invoice"

SYSTEM_PROMPT = (
    "És um assistente que extrai dados de faturas. Lê o documento e regista os dados "
    "chamando a ferramenta. Regras: copia os valores exatamente como aparecem; usa null "
    "quando um campo não existir ou não for legível; nunca inventes valores; datas em "
    "AAAA-MM-DD; valores numéricos sem símbolos de moeda nem separadores de milhares, "
    "com ponto decimal."
)


class ExtractionError(Exception):
    """A extração falhou (API indisponível, resposta inválida...)."""


class Extractor(Protocol):
    def extract(self, content: bytes, content_type: str) -> InvoiceData: ...


class ClaudeExtractor:
    def __init__(self, client: anthropic.Anthropic, model: str):
        self._client = client
        self._model = model

    def extract(self, content: bytes, content_type: str) -> InvoiceData:
        try:
            response = self._client.messages.create(
                model=self._model,
                max_tokens=2048,
                system=SYSTEM_PROMPT,
                tools=[
                    {
                        "name": TOOL_NAME,
                        "description": "Regista os dados extraídos da fatura.",
                        "input_schema": InvoiceData.model_json_schema(),
                    }
                ],
                tool_choice={"type": "tool", "name": TOOL_NAME},
                messages=[
                    {
                        "role": "user",
                        "content": [
                            self._file_block(content, content_type),
                            {"type": "text", "text": "Extrai os dados desta fatura."},
                        ],
                    }
                ],
            )
        except anthropic.APIError as exc:
            raise ExtractionError(f"Falha ao contactar o modelo: {exc}") from exc

        tool_input = next((b.input for b in response.content if getattr(b, "type", "") == "tool_use"), None)
        if tool_input is None:
            raise ExtractionError("O modelo não devolveu dados estruturados")

        try:
            return InvoiceData.model_validate(tool_input)
        except ValidationError as exc:
            raise ExtractionError(f"Resposta do modelo inválida: {exc.error_count()} erro(s)") from exc

    @staticmethod
    def _file_block(content: bytes, content_type: str) -> dict:
        data = base64.standard_b64encode(content).decode("ascii")
        block_type = "document" if content_type == "application/pdf" else "image"
        return {
            "type": block_type,
            "source": {"type": "base64", "media_type": content_type, "data": data},
        }


class FakeExtractor:
    """Devolve sempre a mesma fatura. Útil em testes e para demonstrar sem chave de API."""

    def extract(self, content: bytes, content_type: str) -> InvoiceData:
        return InvoiceData(
            supplier_name="Papelaria Central, Lda",
            supplier_tax_id="PT501234567",
            invoice_number="FT 2026/0142",
            issue_date=date(2026, 11, 3),
            due_date=date(2026, 12, 3),
            currency="EUR",
            subtotal=Decimal("100.00"),
            tax_total=Decimal("23.00"),
            total=Decimal("123.00"),
            line_items=[
                LineItem(
                    description="Papel A4 (caixa)",
                    quantity=Decimal(4),
                    unit_price=Decimal("20.00"),
                    total=Decimal("80.00"),
                ),
                LineItem(
                    description="Toner preto", quantity=Decimal(1), unit_price=Decimal("20.00"), total=Decimal("20.00")
                ),
            ],
        )


def build_extractor(settings: Settings | None = None) -> Extractor:
    settings = settings or get_settings()
    if settings.llm_provider == "fake":
        return FakeExtractor()
    if not settings.anthropic_api_key:
        raise ExtractionError("ANTHROPIC_API_KEY não está definida (ou usa LLM_PROVIDER=fake)")
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    return ClaudeExtractor(client, settings.anthropic_model)
