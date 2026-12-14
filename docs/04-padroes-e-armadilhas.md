# Padrões que Sêniors Debatem — e Como Evoluir Este Projeto

> Conceitos que aparecem em entrevistas e em revisões de código, ligados a decisões concretas
> deste projeto. A parte 7 mostra como acrescentar autenticação, que a v1 não tem.

## Índice

1. [Trabalho assíncrono: BackgroundTasks vs fila](#1-trabalho-assíncrono-backgroundtasks-vs-fila)
2. [Idempotência e retries](#2-idempotência-e-retries)
3. [Máquina de estados](#3-máquina-de-estados)
4. [Polling vs WebSockets vs SSE](#4-polling-vs-websockets-vs-sse)
5. [Armazenamento de ficheiros](#5-armazenamento-de-ficheiros)
6. [Race conditions](#6-race-conditions)
7. [Como acrescentar autenticação](#7-como-acrescentar-autenticação)
8. [Observabilidade](#8-observabilidade)
9. [Armadilhas comuns](#9-armadilhas-comuns)
10. [Glossário](#10-glossário)

---

## 1. Trabalho assíncrono: BackgroundTasks vs fila

Extrair uma fatura demora segundos. Não se bloqueia o pedido HTTP: responde-se **202** e processa-se
depois.

| | `BackgroundTasks` (atual) | Fila (Celery, RQ, SQS) |
|---|---|---|
| Infraestrutura | Nenhuma | Broker + workers |
| Se a API reiniciar | Trabalho perdido | Mensagem continua na fila |
| Retries automáticos | Não | Sim |
| Escala para vários workers | Não | Sim |
| Quando usar | Protótipo, baixa carga | Produção séria |

**Armadilha atual:** se a API reiniciar com uma fatura em `processing`, ela fica presa nesse estado
para sempre. Mitigações simples: um job no arranque que marca como `failed` as que estão em
`processing` há mais de N minutos; ou migrar para uma fila.

---

## 2. Idempotência e retries

Uma operação é **idempotente** se repeti-la tem o mesmo efeito que fazê-la uma vez.

- `GET`, `PUT`, `DELETE`: idempotentes por natureza.
- `POST /invoices` (upload): **não** é. Um duplo clique cria duas faturas.
- `POST /{id}/approve`: protegida pelo estado. Aprovar uma fatura já aprovada devolve **409**.

Para tornar o upload idempotente: calcular o hash (SHA-256) do ficheiro e rejeitar/devolver a
existente se já houver um igual. Poupa também dinheiro em chamadas ao LLM.

O `retry` só aceita faturas em `failed`: repetir sobre uma `approved` seria destrutivo.

---

## 3. Máquina de estados

```
            ┌──────────────┐  falha   ┌────────┐
 upload ──► │  processing  │ ───────► │ failed │ ──retry──┐
            └──────┬───────┘          └───┬────┘          │
                   │ sucesso               │ PATCH         │
                   ▼                       ▼               │
            ┌────────────────┐ ◄──────────────────────────┘
            │ pending_review │ ──PATCH──► (volta a pending_review)
            └──────┬─────────┘
                   │ approve
                   ▼
              ┌──────────┐
              │ approved │  (final: já não se edita)
              └──────────┘
```

Porque modelar isto explicitamente:

- As regras ficam num sítio (`409` quando a transição é inválida), não espalhadas por `if`s.
- O frontend usa o estado para decidir o que mostrar (botões desativados, "Tentar de novo").
- Os testes cobrem **transições**: `test_approve_then_edit_is_blocked`.

---

## 4. Polling vs WebSockets vs SSE

O frontend pergunta ao servidor "já acabou?" de 2 em 2 segundos (`refetchInterval`).

| Técnica | Prós | Contras |
|---------|------|---------|
| **Polling** (atual) | Simples, funciona em qualquer lado | Pedidos desnecessários; atraso até 2 s |
| **SSE** | O servidor empurra eventos, simples (HTTP) | Só servidor → cliente |
| **WebSockets** | Bidirecional, baixa latência | Mais complexo de operar e escalar |

Para "avisar quando termina", polling é o suficiente e é o mais fácil de manter. Só se justifica
mudar com muitos utilizadores em simultâneo.

---

## 5. Armazenamento de ficheiros

Hoje: disco local (`UPLOAD_DIR`). Problemas quando crescer:

- Duas réplicas da API não partilham o disco.
- O disco do container desaparece num redeploy (por isso o compose usa um volume).
- Não há backups nem CDN.

**Evolução:** object storage (S3). A API guarda a chave do objeto, e serve o ficheiro por *URL
pré-assinado* (o browser descarrega direto do S3, sem passar pela API). Só `process_invoice` e
`get_invoice_file` precisam de mudar, porque o acesso ao disco está concentrado.

---

## 6. Race conditions

Duas abas, dois pedidos ao mesmo tempo: aprovar e editar a mesma fatura.

Hoje o último a escrever ganha. Duas defesas:

- **Bloqueio otimista:** o cliente envia `updated_at` (ou um número de versão) e a API recusa com
  **409** se já mudou.
- **Estado como guarda:** já temos uma versão simples: uma fatura aprovada não se edita.

No frontend, o `key={invoice.updated_at}` do formulário recria-o quando o servidor muda, o que evita
mostrar dados antigos depois de um refetch.

---

## 7. Como acrescentar autenticação

A v1 não tem login. Para um produto real, o caminho é:

### 7.1 Modelo de dados

```python
class User(Base):
    id: Mapped[str]; email: Mapped[str]; password_hash: Mapped[str]

class Invoice(Base):
    ...
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
```

Migração Alembic nova. Faturas existentes precisam de um dono por omissão.

### 7.2 Endpoints e token

- `POST /api/auth/register` e `POST /api/auth/login` → devolve um **JWT** de curta duração.
- Palavras-passe com **hash lento** (argon2 ou bcrypt), nunca em texto.
- O frontend envia `Authorization: Bearer <token>`.

### 7.3 Proteger as rotas

```python
def current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User: ...

@router.get("")
def list_invoices(user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(Invoice).where(Invoice.owner_id == user.id)
```

**O erro clássico (IDOR):** proteger a lista mas esquecer o `GET /{id}`. Todas as rotas que recebem um
id têm de verificar `invoice.owner_id == user.id` (devolver 404, não 403, para não revelar que existe).
`_get_or_404` é o sítio natural para centralizar isto.

### 7.4 Onde guardar o token no browser

| Local | Risco |
|-------|-------|
| `localStorage` | Roubável por XSS |
| Cookie `HttpOnly` + `SameSite` | Imune a XSS, mas precisa de proteção CSRF |

Para esta app, cookie `HttpOnly` é a escolha mais segura.

### 7.5 Testes a acrescentar

- Utilizador A não vê nem edita faturas do B (404).
- Sem token → 401.
- Token expirado → 401.

---

## 8. Observabilidade

Quando algo falha em produção, o que precisas de saber?

- **Logs estruturados** (JSON, com o `invoice_id`): `process_invoice` já usa `logger.exception`
  para erros inesperados. Falta formato JSON e um id de correlação por pedido.
- **Métricas:** faturas por estado, tempo médio de extração, taxa de falhas, tokens gastos.
- **Health check:** `/health` existe. Um `/ready` que verifique a BD é o passo seguinte.
- **Alertas:** sem eles, só descobres falhas quando alguém se queixa.

---

## 9. Armadilhas comuns

| Armadilha | Como evitar |
|-----------|-------------|
| Confiar no `Content-Type` do cliente | Verificar os *magic bytes* (já feito) |
| Somar dinheiro com `float` / `number` | `Decimal` no backend, string no frontend |
| Lógica de negócio no router | Pôr em `services/` |
| Chamar a IA nos testes | Falso + cliente simulado |
| Chave da API no frontend | Só no servidor |
| Migração e código no mesmo deploy sem ordem | Migrar primeiro, compatível com o código antigo |
| `except Exception: pass` | Registar sempre e mudar o estado para `failed` |
| Rota `/{id}` antes de `/export.csv` | Rotas fixas primeiro |
| CSV com texto externo sem escape | Prefixar `= + - @` (já feito) |

---

## 10. Glossário

| Termo | Significado |
|-------|-------------|
| **Idempotência** | Repetir a operação não muda o resultado |
| **202 Accepted** | Pedido aceite, processamento ainda por fazer |
| **Dead letter queue** | Fila onde vão parar mensagens que falharam repetidamente |
| **Backoff exponencial** | Esperar cada vez mais entre tentativas (1 s, 2 s, 4 s...) |
| **IDOR** | Aceder a recursos de outro utilizador alterando um id |
| **Bloqueio otimista** | Detetar conflitos comparando versões, em vez de bloquear |
| **Presigned URL** | Link temporário e assinado para aceder a um objeto no S3 |
| **CSRF** | Pedido forjado a partir de outro site, usando as cookies do utilizador |
| **SSE** | *Server-Sent Events*: stream de eventos do servidor para o browser |
