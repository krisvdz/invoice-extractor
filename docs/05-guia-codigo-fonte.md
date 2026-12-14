# Guia do Código-Fonte — Ficheiro a Ficheiro

> Para ler o projeto pela primeira vez (ou voltar a ele daqui a meses). Segue a ordem em que um
> pedido percorre o código.

## Índice

1. [Mapa rápido](#1-mapa-rápido)
2. [Backend (api/app)](#2-backend-apiapp)
3. [Testes da API](#3-testes-da-api)
4. [Frontend (web/src)](#4-frontend-websrc)
5. [CI](#5-ci)
6. [Exercícios para aprender mexendo](#6-exercícios-para-aprender-mexendo)

---

## 1. Mapa rápido

```
Browser ── web/src ──► /api/invoices ──► routers/invoices.py ──► services/* ──► models.py ──► BD
                                              │                      │
                                              │                      └─► extraction.py ──► Claude
                                              └─► schemas.py (valida entrada e saída)
```

Ordem sugerida de leitura: `schemas.py` → `models.py` → `services/validation.py` →
`services/extraction.py` → `routers/invoices.py` → testes → frontend.

---

## 2. Backend (api/app)

### `config.py`
Classe `Settings` (pydantic-settings). `get_settings()` tem `@lru_cache`: lê o ambiente uma vez.
Em testes, substitui-se com `dependency_overrides`.

### `db.py`
Cria o `engine`, a `SessionLocal` e `get_db()` (uma sessão por pedido, fechada no `finally`).
Para SQLite acrescenta `check_same_thread=False`, porque o FastAPI usa várias threads.

### `models.py`
- `InvoiceStatus`: os 4 estados (`processing`, `pending_review`, `approved`, `failed`).
- `Invoice`: `id` (UUID em texto), ficheiro, estado, `data` (JSON/JSONB), `warnings`, `error`, datas.
- `JsonType = JSON().with_variant(JSONB(), "postgresql")`: JSON genérico, JSONB no Postgres.

### `schemas.py`
- `InvoiceData` / `LineItem`: o contrato da extração (ver doc 03). Dinheiro em `Decimal`.
- `InvoiceOut`: o que a API devolve (`from_attributes=True` lê direto do modelo SQLAlchemy).
- `InvoiceUpdate`: o corpo do `PATCH`.

### `services/validation.py`
`compute_warnings(data)` devolve uma lista de textos. Funções puras: fáceis de testar.
`TOLERANCE = 0.02` absorve arredondamentos.

### `services/extraction.py`
- `Extractor` (`Protocol`): o contrato `extract(content, content_type) -> InvoiceData`.
- `ClaudeExtractor`: monta o pedido (documento/imagem + ferramenta forçada), lê o `tool_use`, valida.
- `FakeExtractor`: fatura fixa para testes e demos.
- `build_extractor(settings)`: escolhe a implementação por `LLM_PROVIDER`.
- `ExtractionError`: **um só tipo de erro** para tudo o que pode falhar na extração, assim o chamador
  só precisa de apanhar este.

### `services/export.py`
`invoices_to_csv(...)`: `csv.writer` + `_safe()` contra CSV injection.

### `routers/invoices.py`
Do topo para baixo:

| Função | Notas |
|--------|-------|
| `ALLOWED_TYPES` | tipo → (extensão, magic bytes) |
| `get_extractor` | dependência; converte `ExtractionError` em 503 |
| `_get_or_404` | centraliza o 404 (sítio ideal para checks de dono, ver doc 04) |
| `process_invoice` | corre em background; **abre a sua própria sessão** (a do pedido já fechou) |
| `upload_invoice` | valida → grava → cria registo → agenda tarefa → 202 |
| `list_invoices` | filtro por estado + paginação (`limit`, `offset`) |
| `export_csv` | **declarada antes** de `/{invoice_id}` |
| `update_invoice` | 409 se `processing`/`approved`; recalcula avisos |
| `approve_invoice` | só a partir de `pending_review` |
| `retry_invoice` | só a partir de `failed` |
| `delete_invoice` | apaga o ficheiro e o registo |

`sessionmaker(bind=db.get_bind())` cria, a partir da ligação do pedido, a fábrica de sessões
que a tarefa em background usa. Nos testes isto aponta para a BD em memória automaticamente.

### `main.py`
`create_app()` (função fábrica, útil em testes): CORS, router, `/health`.

### `alembic/`
`env.py` liga as migrações à `DATABASE_URL` da app. `versions/0001_create_invoices.py` cria a tabela
e o índice em `status`.

---

## 3. Testes da API

### `tests/conftest.py`
- `make_client(extractor=None)`: monta uma app com **SQLite em memória** (`StaticPool` para todas as
  conexões partilharem a mesma BD), uploads numa pasta temporária e limite de 1 MB.
- Substitui `get_db`, `get_extractor` e `get_settings` via `dependency_overrides`.
- `upload(client, ...)`: helper para enviar um ficheiro.

### `tests/test_invoices.py`
Fluxo e regras HTTP: upload, rejeições (415/413), nome de ficheiro malicioso, falha + retry, edição
com avisos, transições de estado, filtro, apagar, download, CSV.
O `TestClient` executa as tarefas em background antes de devolver a resposta, por isso depois do
upload a fatura já está em `pending_review`.

### `tests/test_services.py`
Unidades: `compute_warnings`, escape do CSV e `ClaudeExtractor` com cliente simulado.

```bash
cd api && .venv/Scripts/python -m pytest -k approve   # só os testes com "approve" no nome
```

---

## 4. Frontend (web/src)

| Ficheiro | Papel |
|----------|-------|
| `main.tsx` | `QueryClientProvider` + `BrowserRouter` |
| `App.tsx` | Topo + rotas (`/` e `/invoices/:id`) |
| `types.ts` | Tipos espelhando a API; `STATUS_LABEL` |
| `api.ts` | Único sítio com `fetch`. `ApiError` com a mensagem do servidor |
| `lib/files.ts` | `validateFile` (tipo e tamanho), testado |
| `components/UploadBox.tsx` | Arrastar/escolher; mostra erros por ficheiro |
| `components/StatusBadge.tsx` | Etiqueta colorida do estado |
| `pages/InvoicesPage.tsx` | Upload + filtro + tabela + exportação; polling enquanto há `processing` |
| `pages/ReviewPage.tsx` | Original ao lado do formulário; guardar, aprovar, repetir, apagar |
| `index.css` | Estilos (variáveis CSS, grelha responsiva) |

### Pontos a estudar em `ReviewPage`

- `ReviewPage` carrega; `ReviewForm` (recriado por `key`) tem o estado do formulário.
- `cleanData` converte `""` em `null` e põe a moeda em maiúsculas antes de enviar.
- "Guardar e aprovar" **guarda primeiro** e só depois aprova, para aprovar o que está no ecrã.
- Um único bloco de erro mostra a mensagem da primeira mutação que falhou.

---

## 5. CI

`.github/workflows/ci.yml` tem dois jobs independentes:

- **api:** `ruff check`, `ruff format --check`, `pytest`.
- **web:** `npm ci`, `lint`, `test`, `build`.

`npm ci` (e não `install`) instala exatamente o que está no lockfile: reprodutível.

---

## 6. Exercícios para aprender mexendo

1. **Novo aviso:** avisa se o `tax_total` for superior a 30 % do `subtotal`. Escreve primeiro o teste.
2. **Novo campo:** acrescenta `payment_terms` ao `InvoiceData`. O que muda em API, frontend e CSV?
3. **Idempotência:** rejeita o upload de um ficheiro com o mesmo SHA-256 (doc 04, secção 2).
4. **Estado preso:** no arranque, marca como `failed` as faturas em `processing` há mais de 10 min.
5. **Autenticação:** segue o doc 04, secção 7. Começa pelos testes de isolamento entre utilizadores.
6. **Eval:** cria 5 faturas de exemplo com a resposta esperada e um script que mede o acerto por campo.
7. **Paginação no frontend:** a API já aceita `limit` e `offset`. Acrescenta "carregar mais".
