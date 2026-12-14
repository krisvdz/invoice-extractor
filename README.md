# Invoice Extractor

Aplicação full stack que extrai dados estruturados de faturas (PDF ou imagem) com um LLM,
deixa o utilizador rever e corrigir o resultado e exporta as faturas aprovadas para CSV.

Projeto de estudo e portfólio: pequeno, mas com as práticas que se esperam de um projeto real
(validação, testes, migrações, Docker, CI) e documentação que explica o porquê de cada decisão.

## Fluxo

```
Upload (PDF/PNG/JPEG)
   -> API guarda o ficheiro e responde 202
   -> tarefa em background: Claude lê o documento e devolve JSON (tool use)
   -> Pydantic valida + regras de negócio geram avisos (totais, datas, campos em falta)
   -> utilizador revê/edita no ecrã -> aprova
   -> exportação CSV só das faturas aprovadas
```

## Stack

| Camada | Tecnologia |
|--------|------------|
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| IA | Claude (Anthropic SDK, tool use com JSON Schema) |
| Base de dados | PostgreSQL (JSONB); SQLite nos testes |
| Frontend | React 19, TypeScript, Vite, TanStack Query, React Router, Vitest |
| Qualidade | pytest, ruff, GitHub Actions |
| Infra | Docker, docker-compose |

## Estado

- [x] Fase 1: API (upload, extração, revisão, aprovação, CSV), migração, 27 testes
- [x] Fase 2: frontend React (upload, lista com filtro e exportação, revisão lado a lado), 6 testes
- [x] CI do frontend
- [ ] Fase 3: Docker de ponta a ponta (escrito, ainda não testado) e extração com uma fatura real
- [x] Fase 4: documentação numerada (`docs/01` a `docs/05`)

## Documentação

| Doc | Tema |
|-----|------|
| [01](docs/01-conceitos-fullstack-ia.md) | Conceitos fullstack: do upload ao CSV |
| [02](docs/02-configuracao-inicial-projeto.md) | Setup: pyproject, ruff, env, Alembic, Vite, Docker |
| [03](docs/03-integracao-com-llm.md) | Integração com LLM: tool use, validação, testes |
| [04](docs/04-padroes-e-armadilhas.md) | Padrões, armadilhas e como acrescentar autenticação |
| [05](docs/05-guia-codigo-fonte.md) | Guia do código ficheiro a ficheiro + exercícios |

## Como correr a API (sem Docker, sem chave)

```bash
cd api
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # Linux/macOS: .venv/bin/python
.venv/Scripts/alembic upgrade head                   # cria a tabela (SQLite por omissão)
LLM_PROVIDER=fake .venv/Scripts/uvicorn app.main:app --reload
# documentação interativa: http://localhost:8000/docs
```

Com a API real do Claude: define `LLM_PROVIDER=claude` e `ANTHROPIC_API_KEY` (ver `.env.example`).

## Como correr o frontend

```bash
cd web
npm install
npm run dev      # http://localhost:5173 (o Vite reencaminha /api para :8000)
```

## Testes

```bash
cd api && .venv/Scripts/python -m pytest   # API
cd web && npm test                          # frontend
```

Os testes não chamam a rede nem precisam de chave: usam um extrator falso e um cliente
Anthropic simulado que verifica o formato do pedido.

## Endpoints

| Método | Rota | O que faz |
|--------|------|-----------|
| POST | `/api/invoices` | Upload; devolve 202 e processa em background |
| GET | `/api/invoices?status=` | Lista (paginada) |
| GET | `/api/invoices/{id}` | Detalhe com dados e avisos |
| PATCH | `/api/invoices/{id}` | Corrige os dados (revalida e recalcula avisos) |
| POST | `/api/invoices/{id}/approve` | Aprova |
| POST | `/api/invoices/{id}/retry` | Repete uma extração falhada |
| GET | `/api/invoices/{id}/file` | Ficheiro original |
| DELETE | `/api/invoices/{id}` | Apaga registo e ficheiro |
| GET | `/api/invoices/export.csv` | CSV das aprovadas |

## Decisões e limites conhecidos

- **Sem login na v1**: qualquer pessoa com acesso à API vê todas as faturas. O doc 04 explica como
  acrescentar autenticação.
- **Ficheiros no disco local**: simples, mas não escala para várias instâncias; em produção iria para S3.
- **Background tasks do FastAPI**: bastam para esta escala; se a API reiniciar a meio, a fatura fica em
  `processing` (o endpoint `retry` cobre só as que falharam). Uma fila (Celery/RQ) resolveria.
- **Dados extraídos em JSONB**: flexível, mas sem consultas SQL por campo.
