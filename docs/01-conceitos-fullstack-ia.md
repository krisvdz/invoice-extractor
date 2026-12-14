# Conceitos Fullstack com IA — Do Upload ao CSV

> Mapa mental do que importa neste projeto. Cada conceito aponta para o código onde aparece.
> Stack: React + TypeScript + Vite / FastAPI + Pydantic + SQLAlchemy / PostgreSQL / Claude.

---

## Índice

1. [O problema e o fluxo](#1-o-problema-e-o-fluxo)
2. [O ciclo completo de um pedido](#2-o-ciclo-completo-de-um-pedido)
3. [Frontend em profundidade](#3-frontend-em-profundidade)
4. [Backend em profundidade](#4-backend-em-profundidade)
5. [Base de dados](#5-base-de-dados)
6. [Segurança essencial](#6-segurança-essencial)
7. [Testes](#7-testes)
8. [Onde a IA entra (e onde não deve entrar)](#8-onde-a-ia-entra-e-onde-não-deve-entrar)

---

## 1. O problema e o fluxo

Uma fatura é um documento **não estruturado** (PDF ou foto). Uma folha de cálculo ou um sistema
de contabilidade precisa de dados **estruturados** (fornecedor, número, datas, totais).

```
Upload ──► guardar ficheiro ──► IA extrai JSON ──► validar ──► humano revê ──► aprovar ──► CSV
 (web)         (API)            (background)      (Pydantic     (web)         (API)     (API)
                                                  + regras)
```

Duas ideias guiam o desenho:

- **A IA propõe, o humano decide.** O modelo pode errar. O ecrã de revisão existe para isso.
- **Nunca confiar em dados que vêm de fora.** Nem do utilizador, nem do ficheiro, nem do modelo.

### 1.1 Trade-offs — nenhuma solução é universalmente correta

Cada decisão do projeto tem um custo, e os custos estão escritos no README e nos comentários:

| Decisão | Ganho | Custo |
|---------|-------|-------|
| Dados extraídos em JSONB | Flexível, uma tabela | Sem consultas SQL por campo |
| Ficheiros em disco local | Simples | Não escala para várias instâncias |
| `BackgroundTasks` do FastAPI | Zero infraestrutura | Perde-se o trabalho se a API reiniciar |
| Sem login na v1 | Foco em 3 ecrãs | Qualquer pessoa vê todas as faturas |

Um sénior não diz "a melhor solução é X". Diz "dado este contexto, X faz sentido porque...".

### 1.2 YAGNI e "make it work, make it right, make it fast"

Não há filas, cache, microserviços nem multi-tenant. Quando houver um problema medido, resolve-se.
A ordem é: **funcionar** (fluxo completo) → **fazer certo** (validação, testes) → **fazer rápido**
(só com métricas).

---

## 2. O ciclo completo de um pedido

O que acontece quando clicas em "Escolher ficheiros" e envias `fatura.pdf`?

### 2.1 Browser → servidor

```
1. UploadBox valida tipo e tamanho (lib/files.ts)  → feedback imediato, sem rede
2. fetch POST /api/invoices  (multipart/form-data)  → api.ts
3. Vite (dev) reencaminha /api para localhost:8000  → vite.config.ts (proxy)
4. FastAPI recebe o UploadFile                      → routers/invoices.py
```

### 2.2 Dentro da API

```
upload_invoice()
  ├─ tipo MIME permitido?            → 415 se não
  ├─ tamanho <= limite?              → 413 se não
  ├─ "magic bytes" batem com o tipo? → 415 se não
  ├─ grava no disco com nome gerado (uuid)
  ├─ cria registo (status = processing) e responde 202 Accepted
  └─ agenda process_invoice() em background
```

**202 Accepted** significa "recebi e vou tratar", não "está feito". O cliente consulta o estado
depois (polling). É o código HTTP certo para trabalho assíncrono.

### 2.3 Em background

```
process_invoice()
  ├─ lê o ficheiro
  ├─ extractor.extract() → Claude devolve JSON (ver doc 03)
  ├─ compute_warnings()  → regras de negócio (totais, datas, campos em falta)
  └─ status = pending_review   (ou failed, com a mensagem de erro)
```

### 2.4 De volta ao browser

O `InvoicesPage` usa TanStack Query com `refetchInterval`: enquanto existir uma fatura em
`processing`, pergunta à API de 2 em 2 segundos. Quando já não há, para sozinho.

---

## 3. Frontend em profundidade

### 3.1 Estado do servidor ≠ estado da UI

- **Estado do servidor** (faturas, estados): vem da API, pode ficar desatualizado → **TanStack Query**
  (cache, refetch, invalidação).
- **Estado da UI** (o que o utilizador está a escrever no formulário): vive no componente → `useState`.

Misturar os dois é a fonte clássica de bugs. No `ReviewPage`, o formulário é inicializado com os dados
do servidor e recriado (via `key={invoice.updated_at}`) quando o servidor muda.

### 3.2 Mutations e invalidação de cache

Depois de guardar ou aprovar, a lista tem de refletir a mudança. Em vez de a atualizar à mão,
chamamos `invalidateQueries(['invoices'])` e o TanStack Query volta a buscar. Uma única fonte de verdade.

### 3.3 Dinheiro como string

A API devolve `"123.00"`, não `123`. JavaScript só tem `number` (vírgula flutuante), e
`0.1 + 0.2 !== 0.3`. O frontend trata valores monetários como texto e deixa a aritmética para o
backend (`Decimal`). Nunca somes dinheiro com `number`.

### 3.4 Acessibilidade básica que já está no projeto

- Cada `<input>` tem rótulo (`<label>` ou `aria-label`).
- Erros usam `role="alert"`, para os leitores de ecrã os anunciarem.
- Foco visível com `:focus-visible`.
- O botão de upload é um `<button>` real (e não um `<div>` clicável).

---

## 4. Backend em profundidade

### 4.1 Camadas

```
routers/   → HTTP: validar entrada, devolver códigos de estado
services/  → regras e integrações (extração, validação, CSV), sem saber de HTTP
models.py  → tabelas
schemas.py → contratos (entrada/saída/IA)
```

Regra: **os routers são finos**. Se uma regra de negócio vive num router, não dá para a testar
sem HTTP nem reutilizar.

### 4.2 Injeção de dependências

O FastAPI resolve `Depends(...)` por pedido. Usamos para a sessão de BD (`get_db`), as definições
(`get_settings`) e o extrator (`get_extractor`). Nos testes substituímos qualquer um por um falso
com `app.dependency_overrides`, sem tocar no código de produção.

### 4.3 Códigos HTTP usados e porquê

| Código | Quando |
|--------|--------|
| 202 | Upload aceite, processamento em curso |
| 204 | Apagado com sucesso (sem corpo) |
| 404 | Fatura não existe |
| 409 | Estado não permite a operação (ex.: editar uma fatura aprovada) |
| 413 | Ficheiro demasiado grande |
| 415 | Tipo de ficheiro não suportado ou conteúdo não bate com o tipo |
| 422 | Dados inválidos (Pydantic, automático) |
| 503 | IA não configurada (falta a chave) |

### 4.4 Ordem das rotas

`GET /export.csv` está declarada **antes** de `GET /{invoice_id}`. Se fosse depois, o FastAPI leria
`"export.csv"` como um id. Rotas fixas primeiro, parametrizadas depois.

---

## 5. Base de dados

### 5.1 Migrações (Alembic)

O schema da BD evolui com o código. Cada mudança é um ficheiro em `api/alembic/versions/`, versionado
no Git e aplicado por ordem. Nunca alteres tabelas à mão em produção.

```bash
alembic upgrade head      # aplica tudo o que falta
alembic downgrade -1      # desfaz a última
```

### 5.2 JSON numa coluna: quando sim, quando não

`data` é JSONB. Bom quando o conteúdo é lido e escrito **como um todo** e o formato varia.
Mau quando precisas de filtrar ou agregar por campo (`WHERE total > 1000`). Nesse caso promove-se o
campo a coluna com índice. O JSONB do PostgreSQL também permite índices, mas é outra conversa.

### 5.3 Índices

`status` tem índice porque a lista filtra por ele. Índices aceleram leituras e custam nas escritas:
só se criam onde há consultas reais.

---

## 6. Segurança essencial

| Ameaça | Onde está tratada |
|--------|-------------------|
| Ficheiro que finge ser PDF | Verificação dos *magic bytes* (`%PDF`, PNG, JPEG) |
| Nome de ficheiro malicioso (`../../x`) | O nome no disco é um UUID gerado pela API |
| Upload gigante | Lê-se no máximo `limite + 1` bytes e rejeita-se |
| Fórmulas no Excel (CSV injection) | `export.py` prefixa células que começam por `= + - @` |
| Segredos no Git | `.env` ignorado; só `.env.example` é versionado |
| Resposta da IA maliciosa ou errada | Validação com Pydantic; texto nunca é executado nem injetado como HTML |
| XSS | React escapa texto por omissão; não há `dangerouslySetInnerHTML` |

O que **não** está tratado (e devia estar antes de uso real): autenticação, autorização por
utilizador, rate limiting e antivírus nos uploads. Ver doc 04.

---

## 7. Testes

### 7.1 A pirâmide, aplicada aqui

- **Muitos testes rápidos** de lógica pura: `compute_warnings`, `validateFile`, escape do CSV.
- **Testes de integração da API** com `TestClient` e SQLite em memória: o fluxo completo sem rede.
- **Poucos testes de componentes** no frontend (UploadBox, StatusBadge).
- O que não existe ainda: testes end-to-end com browser (Playwright), por serem lentos e frágeis.

### 7.2 Nunca chamar a IA real nos testes

Seria lento, caro, não determinístico e exigiria uma chave no CI. Usamos:

- `FakeExtractor` para o fluxo da API;
- um cliente Anthropic simulado para provar que `ClaudeExtractor` monta o pedido certo
  (PDF como `document`, imagem como `image`, `tool_choice` forçado) e trata erros.

### 7.3 O que um bom teste verifica

Comportamento observável, não implementação. `test_approve_then_edit_is_blocked` diz *"depois de
aprovada, a fatura não se edita"*. Se refatorares o código por dentro, o teste continua válido.

---

## 8. Onde a IA entra (e onde não deve entrar)

A IA faz **uma** coisa: ler um documento e propor campos. Tudo o resto é código determinístico:

| Tarefa | Quem faz | Porquê |
|--------|----------|--------|
| Ler o PDF e propor campos | LLM | Formatos variam muito; regras fixas não escalam |
| Validar tipos e formatos | Pydantic | Determinístico, barato, testável |
| Verificar subtotal + imposto = total | Código | Aritmética não é para o LLM |
| Decidir se a fatura é aceite | Humano | Responsabilidade final |

Regra de ouro: **usa o LLM para o que é ambíguo e código para o que é exato.** O doc 03 desenvolve.
