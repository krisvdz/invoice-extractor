# Setup Inicial — O Que Fazer Antes de Escrever a Primeira Rota

> Um bom setup poupa horas depois. Este doc explica cada ficheiro de configuração do projeto
> e o motivo de existir.

## Índice

1. [Estrutura de pastas](#1-estrutura-de-pastas)
2. [Python: pyproject, venv e dependências](#2-python-pyproject-venv-e-dependências)
3. [Lint e formatação com ruff](#3-lint-e-formatação-com-ruff)
4. [Variáveis de ambiente](#4-variáveis-de-ambiente)
5. [Alembic: migrações](#5-alembic-migrações)
6. [Frontend: Vite, proxy e Vitest](#6-frontend-vite-proxy-e-vitest)
7. [Docker e docker-compose](#7-docker-e-docker-compose)
8. [Checklist](#8-checklist)

---

## 1. Estrutura de pastas

```
invoice-extractor/
├── api/                     # Python
│   ├── app/
│   │   ├── main.py          # cria a app FastAPI (CORS, routers, /health)
│   │   ├── config.py        # definições lidas do ambiente
│   │   ├── db.py            # engine, sessão, Base
│   │   ├── models.py        # tabelas
│   │   ├── schemas.py       # contratos Pydantic
│   │   ├── routers/         # camada HTTP
│   │   └── services/        # regras e integrações (sem HTTP)
│   ├── alembic/             # migrações
│   ├── tests/
│   ├── pyproject.toml
│   └── Dockerfile
├── web/                     # React + TypeScript
├── docs/
├── docker-compose.yml
└── .env.example
```

**Monorepo:** api e web no mesmo repositório. Vantagem: uma mudança de contrato (API + ecrã) vai
num só commit/PR. Desvantagem: o CI corre jobs separados e os deploys têm de ser pensados por pasta.

**`routers/` vs `services/`:** o router traduz HTTP em chamadas; o service faz o trabalho. Se um
service importa `fastapi`, a separação falhou.

---

## 2. Python: pyproject, venv e dependências

### 2.1 Porquê `pyproject.toml`

É o ficheiro único e padrão para metadados, dependências e configuração de ferramentas
(pytest, ruff). Evita `requirements.txt` + `setup.py` + `setup.cfg` espalhados.

```toml
[project]
dependencies = ["fastapi>=0.115", "sqlalchemy>=2.0", ...]

[project.optional-dependencies]
dev = ["pytest>=8", "httpx>=0.27", "ruff>=0.6"]   # só para desenvolvimento
```

### 2.2 Ambiente virtual

```bash
python -m venv .venv                       # isola as dependências deste projeto
.venv/Scripts/python -m pip install -e ".[dev]"
```

- `-e` (editable): alterações ao código refletem-se sem reinstalar.
- `.venv/` está no `.gitignore`. Nunca se versiona.

### 2.3 Dependências de produção vs desenvolvimento

`pytest`, `httpx` e `ruff` não vão para a imagem Docker (o Dockerfile faz `pip install .` sem
`[dev]`). Imagens menores, superfície de ataque menor.

---

## 3. Lint e formatação com ruff

```bash
ruff check .          # encontra erros e más práticas
ruff format .         # formata (substitui o black)
```

Regras ativas: `E` (estilo), `F` (erros reais, ex.: imports não usados), `I` (ordem dos imports),
`B` (bugs prováveis), `UP` (sintaxe moderna).

`B008` está desativada de propósito: o FastAPI usa `Depends(...)` como valor por omissão de
argumentos, que o linter normalmente desaconselha. É um idioma do framework, não um bug.

O CI corre `ruff check` e `ruff format --check`: um PR mal formatado falha antes de qualquer
revisão humana.

---

## 4. Variáveis de ambiente

### 4.1 O princípio (12-factor)

Configuração que **muda entre ambientes** (BD, chaves) vive no ambiente, não no código.

`config.py` usa `pydantic-settings`: lê variáveis (e o `.env` em desenvolvimento), converte tipos e
falha logo no arranque se algo estiver errado.

| Variável | Para quê |
|----------|----------|
| `DATABASE_URL` | SQLite por omissão; PostgreSQL em produção |
| `LLM_PROVIDER` | `claude` (real) ou `fake` (demo/testes) |
| `ANTHROPIC_API_KEY` | Chave da API. **Segredo.** |
| `ANTHROPIC_MODEL` | Modelo a usar |
| `UPLOAD_DIR`, `MAX_UPLOAD_MB` | Onde guardar e qual o limite |

### 4.2 Segredos

- `.env` está no `.gitignore`; só o `.env.example` (sem valores reais) é versionado.
- Se uma chave for parar ao Git por engano, **revoga-a**. Apagar o commit não chega: fica no histórico.
- O frontend **nunca** recebe a chave da Anthropic. Tudo o que está no bundle do browser é público.
  É por isso que a IA é chamada pela API e não pelo React.

---

## 5. Alembic: migrações

```bash
alembic upgrade head                                   # aplica
alembic revision --autogenerate -m "add vendor table"  # gera a partir dos modelos
```

Fluxo para mudar o schema:

1. Altera `models.py`.
2. Gera a migração e **lê o ficheiro gerado** (o autogenerate engana-se com renomeações).
3. Aplica localmente, corre os testes.
4. Em produção, aplica a migração **antes** de lançar o código que a usa.

`alembic/env.py` lê `DATABASE_URL` das definições da app, para a CLI e a API usarem a mesma BD.

**Nos testes** não se usa Alembic: `Base.metadata.create_all()` numa SQLite em memória é mais
rápido. A migração é testada à parte (corre-se `upgrade head` e verifica-se a tabela).

---

## 6. Frontend: Vite, proxy e Vitest

### 6.1 Proxy em desenvolvimento

```ts
server: { proxy: { '/api': 'http://localhost:8000' } }
```

O browser só fala com `localhost:5173`; o Vite reencaminha `/api` para a API. Assim não há CORS em
desenvolvimento e o frontend usa caminhos relativos (`/api/invoices`), iguais aos de produção atrás
de um proxy. Em produção separada, define `VITE_API_URL` e configura `CORS_ORIGINS` na API.

### 6.2 Scripts do `package.json`

| Script | Faz |
|--------|-----|
| `npm run dev` | Servidor de desenvolvimento com hot reload |
| `npm run build` | `tsc -b` (verifica tipos) + build de produção |
| `npm test` | Vitest, uma execução |
| `npm run lint` | oxlint |

`build` corre o TypeScript primeiro: um erro de tipos **falha o build**, em vez de chegar a produção.

### 6.3 Vitest + Testing Library

Testes de componentes em `jsdom` (um DOM simulado). `test-setup.ts` regista os matchers do
`jest-dom` (`toBeDisabled`, `toHaveClass`) e limpa o DOM entre testes. Consulta-se o ecrã como um
utilizador (`getByRole`, `getByLabelText`), não por classes CSS.

---

## 7. Docker e docker-compose

### 7.1 Dockerfile da API

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir .
...
USER appuser           # não corre como root
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

- **`slim`:** imagem base pequena.
- **Utilizador sem privilégios:** se alguém explorar a app, não tem root no container.
- **Migrar no arranque:** simples e adequado para uma instância. Com várias réplicas, a migração
  deve ser um passo separado do deploy (duas réplicas a migrar ao mesmo tempo é um problema).

### 7.2 docker-compose

Sobe PostgreSQL + API. Pontos a notar:

- `healthcheck` no Postgres + `depends_on: condition: service_healthy`: a API só arranca quando a
  BD aceita ligações.
- Volumes nomeados (`pgdata`, `uploads`): os dados sobrevivem a `docker compose down`
  (só `down -v` os apaga).
- Dentro da rede do compose, a API chega ao Postgres por `postgres:5432` (nome do serviço), não
  por `localhost`.

> Estado atual: o Dockerfile e o compose foram escritos mas **ainda não foram testados**
> (Docker não estava instalado na máquina de desenvolvimento).

---

## 8. Checklist

- [ ] `python -m pytest` verde na pasta `api`
- [ ] `ruff check .` e `ruff format --check .` limpos
- [ ] `npm test`, `npm run lint` e `npm run build` verdes na pasta `web`
- [ ] `.env` não está no Git (`git status` não o mostra)
- [ ] `alembic upgrade head` funciona numa BD vazia
- [ ] `/health` responde `{"status": "ok"}`
