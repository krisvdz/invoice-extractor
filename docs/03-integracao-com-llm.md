# Integração com LLM — Extração Estruturada de Documentos

> Como transformar um modelo de linguagem num componente fiável de um sistema.
> Código principal: `api/app/services/extraction.py`, `schemas.py` e `validation.py`.

## Índice

1. [O problema: texto livre não é uma API](#1-o-problema-texto-livre-não-é-uma-api)
2. [Tool use para obter JSON fiável](#2-tool-use-para-obter-json-fiável)
3. [O schema como contrato](#3-o-schema-como-contrato)
4. [Documentos e imagens como entrada](#4-documentos-e-imagens-como-entrada)
5. [O prompt de sistema](#5-o-prompt-de-sistema)
6. [Validar o que o modelo devolve](#6-validar-o-que-o-modelo-devolve)
7. [Human in the loop](#7-human-in-the-loop)
8. [Testar código que usa um LLM](#8-testar-código-que-usa-um-llm)
9. [Falhas, custos e limites](#9-falhas-custos-e-limites)
10. [Glossário](#10-glossário)

---

## 1. O problema: texto livre não é uma API

Se pedires "extrai os dados desta fatura em JSON", o modelo responde bem... quase sempre. Às
vezes acrescenta "Aqui está o JSON:", às vezes envolve em markdown, às vezes troca um nome de campo.
Código a jusante que faz `json.loads(resposta)` parte-se nesses dias.

Queremos **uma saída com forma garantida**. Há três níveis, do mais frágil ao mais robusto:

| Nível | Como | Fiabilidade |
|-------|------|-------------|
| 1 | "Responde só com JSON" no prompt | Baixa |
| 2 | Pedir JSON e validar/repetir se falhar | Média |
| 3 | **Tool use com schema** + validação | Alta (o que usamos) |

---

## 2. Tool use para obter JSON fiável

"Tool use" foi pensado para o modelo chamar funções, mas serve para extração: declaramos uma
"ferramenta" `record_invoice` cujo **input é exatamente a estrutura que queremos**, e forçamos o
modelo a chamá-la.

```python
response = client.messages.create(
    model=self._model,
    tools=[{
        "name": "record_invoice",
        "description": "Regista os dados extraídos da fatura.",
        "input_schema": InvoiceData.model_json_schema(),   # o schema vem do Pydantic
    }],
    tool_choice={"type": "tool", "name": "record_invoice"},  # obriga a chamar esta ferramenta
    messages=[...],
)
tool_input = next(b.input for b in response.content if b.type == "tool_use")
```

- Não há "texto à volta": a resposta útil está no bloco `tool_use`, já como dicionário.
- `tool_choice` forçado evita que o modelo responda em prosa.
- Não executamos nenhuma função; usamos o mecanismo só para obter dados estruturados.

---

## 3. O schema como contrato

`InvoiceData` (Pydantic) cumpre **três papéis** com um só código:

1. **Descreve** ao modelo o que deve devolver (`model_json_schema()`).
2. **Valida** o que o modelo devolveu.
3. **Valida** o que o utilizador edita no ecrã de revisão.

As `description` dos campos (`Field(description="Data de emissão (AAAA-MM-DD)")`) **fazem parte do
prompt**: o modelo lê-as. Escrevê-las bem melhora a extração sem tocar no prompt.

### Campos opcionais

Quase tudo é `| None`. Se um campo fosse obrigatório e a fatura não o tivesse, o modelo seria
incentivado a **inventar** um valor. Permitir `null` é a forma de dizer "se não estiver lá, diz que
não está". Os campos realmente necessários são verificados depois, por `compute_warnings`.

### Dinheiro

`Decimal`, nunca `float`. Serializado como string (`"123.00"`) para não perder precisão no JSON.

---

## 4. Documentos e imagens como entrada

Os modelos Claude leem PDFs e imagens diretamente. Não precisamos de OCR nem de extrair texto antes.

```python
block_type = "document" if content_type == "application/pdf" else "image"
{"type": block_type, "source": {"type": "base64", "media_type": content_type, "data": b64}}
```

**Vantagens:** lê faturas digitalizadas e fotos; vê tabelas e layout (um extrator de texto perde a
posição das colunas).
**Custos:** cada página/imagem consome tokens (custo e latência); há limites de tamanho e de
páginas, por isso a API limita o upload a 10 MB.
**Alternativa mais barata:** extrair o texto do PDF em Python (`pdfplumber`) e enviar só texto.
Mais económico, mas falha em PDFs digitalizados. Boa evolução se o custo importar.

---

## 5. O prompt de sistema

```text
És um assistente que extrai dados de faturas. [...] Regras: copia os valores exatamente como
aparecem; usa null quando um campo não existir ou não for legível; nunca inventes valores; datas
em AAAA-MM-DD; valores numéricos sem símbolos de moeda nem separadores de milhares, com ponto decimal.
```

Princípios que se aplicam aqui:

- **Diz o que fazer quando não sabe** ("usa null"). Sem isso, o modelo preenche lacunas.
- **Define formatos** (datas, decimais). Evita "1.234,50" vs "1234.50".
- **Curto e concreto.** Prompts longos e vagos pioram, não melhoram.
- **O prompt é código**: vive no repositório, é revisto e versionado.

---

## 6. Validar o que o modelo devolve

Mesmo com tool use, **nunca confies**. Duas camadas:

### 6.1 Validação estrutural (Pydantic)

```python
try:
    return InvoiceData.model_validate(tool_input)
except ValidationError as exc:
    raise ExtractionError(...)
```

Apanha tipos errados, moeda com 4 letras, datas impossíveis. Falhou → a fatura fica `failed` e o
utilizador pode "Tentar de novo".

### 6.2 Validação de negócio (`compute_warnings`)

O modelo pode devolver um JSON válido mas **errado**. Verificamos coerência:

- subtotal + impostos ≈ total (tolerância de 0,02 por arredondamentos);
- soma das linhas ≈ subtotal;
- vencimento não anterior à emissão;
- campos essenciais presentes.

Não rejeitamos: **avisamos**. O humano decide. Um aviso falso custa um clique; rejeitar uma fatura
boa custa confiança.

> Lição: o que pode ser calculado por código **não se pede ao LLM**. Somar é para o Python.

---

## 7. Human in the loop

O estado `pending_review` existe porque **a automação total não é o objetivo**. O ecrã de revisão
mostra o original ao lado dos campos, destaca avisos e deixa corrigir antes de aprovar.

Isto é uma decisão de produto e de risco: dados financeiros errados custam caro. À medida que a
confiança sobe (métricas de quantas faturas são aprovadas sem edição), pode-se auto-aprovar as que
não têm avisos. Mas começa-se com revisão sempre.

---

## 8. Testar código que usa um LLM

Não se testa o LLM, testa-se **o teu código à volta dele**.

### 8.1 O padrão: interface + falso

`Extractor` é um `Protocol` (uma "interface" estrutural). Há duas implementações:

- `ClaudeExtractor`: produção.
- `FakeExtractor`: devolve uma fatura fixa. Usado nos testes da API e em demos (`LLM_PROVIDER=fake`).

### 8.2 Testar o adaptador sem rede

`test_services.py` injeta um cliente Anthropic simulado e verifica:

- PDF vai como bloco `document`, imagem como `image`;
- o `tool_choice` está forçado;
- resposta inválida → `ExtractionError`;
- resposta sem `tool_use` → `ExtractionError`;
- erro de rede → `ExtractionError` (e não uma exceção solta).

### 8.3 O que fica por testar

A **qualidade** da extração (acerta nos valores?) só se mede com faturas reais. O caminho é um
pequeno conjunto de faturas de referência com a resposta esperada e um script que mede a taxa de
acerto por campo (uma "eval"). Ainda não existe.

---

## 9. Falhas, custos e limites

| Risco | Mitigação no projeto |
|-------|----------------------|
| API indisponível / limite de pedidos | `ExtractionError` → estado `failed` + botão "Tentar de novo" |
| Resposta inválida | Validação Pydantic |
| Valor alucinado | Avisos de coerência + revisão humana |
| Documento enorme | Limite de 10 MB no upload |
| Custo | Tokens por documento; uma fatura = um pedido; sem chamadas repetidas |
| Dados sensíveis | Faturas vão para um fornecedor externo: ver política de privacidade antes de usar dados reais |
| Chave exposta | Só no servidor, em variável de ambiente |

**Melhorias possíveis:** fila com *retries* e *backoff*; guardar tokens usados por fatura; cache por
hash do ficheiro (a mesma fatura não é paga duas vezes); modelo mais barato para casos simples.

---

## 10. Glossário

| Termo | Significado |
|-------|-------------|
| **LLM** | Modelo de linguagem de grande escala |
| **Tool use** | O modelo "chama" uma função declarada por nós, com argumentos estruturados |
| **JSON Schema** | Formato que descreve a forma de um JSON; o Pydantic gera-o |
| **Prompt de sistema** | Instruções fixas que definem o papel e as regras do modelo |
| **Alucinação** | Resposta plausível mas inventada |
| **Human in the loop** | Um humano valida antes de a decisão ter efeito |
| **Eval** | Teste que mede a qualidade das respostas do modelo num conjunto de exemplos |
| **Token** | Unidade de texto que o modelo processa; custo e limites contam-se em tokens |
