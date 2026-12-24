# Helpdesk com IA: da integração frágil à arquitetura resiliente

## Visão geral

O helpdesk de uma loja online usa IA em quatro pontos. A aplicação pede cada um por um nome lógico a um AI Gateway self-hosted (LiteLLM Proxy), com uma chave do próprio gateway. O modelo físico, o provider e as chaves dele ficam só na configuração do gateway.

| Feature | Rota | Nome lógico | Modelo por trás (em `gateway/config.yaml`) | Chamadas ao modelo |
|---|---|---|---|---|
| F1 Classificar ticket | `POST /tickets/classification` | `ticket-classification` | `openai` / `gpt-fake-large` | 1 |
| F2 Sugerir resposta | `POST /tickets/reply-suggestion` | `reply-suggestion` | `anthropic` / `claude-fake-large` | 1 |
| F3 Relatório de temas | `POST /reports/topics` | `topics-report` | `anthropic` / `claude-fake-large` | 1 a cada 150 tickets, em sequência |
| F4 Extrair dados do pedido | `POST /tickets/extraction` | `order-extraction` | `openai` / `gpt-fake-large` | 1 |

Serviços do compose: `edge` (nginx em `localhost:8000`, que encerra com `504` após 30 s sem resposta), `app` (FastAPI na porta interna 8080), `gateway` (`localhost:4000`), `postgres` (chaves do gateway, sem porta publicada) e `provider-fake` (provider simulado em `localhost:8090`).

O único componente que chama o gateway é `adapters.gateway` (`app/helpdesk/adapters/gateway.py`). As features conhecem só as portas de `app/helpdesk/ports.py`, e `app/helpdesk/main.py` monta tudo. O plano e as medições estão em `docs/refactoring-plan.md`.

Estado atual: as quatro features seguem síncronas, como na v1. Ainda não há retry, fallback nem prazos: uma falha do provider vira `500` depois de uma única tentativa, e o relatório do mês continua recebendo `504` da borda.

## Diagnóstico da v1

Esta seção descreve a aplicação como foi recebida: os trechos de `app/` citados e os comandos valem na tag `v1-coupled`, não no código atual. Medido em 24/12/2026 sobre o commit `a1aedd7`, com o provider simulado, pela borda. Os comandos supõem bash no Linux ou no WSL, na raiz do repositório, com o ambiente no ar. No Git Bash do Windows o `curl` recodifica os acentos passados em `-d`, e a aplicação responde `400`; lá, grave o JSON em um arquivo UTF-8 e use `--data-binary @arquivo`. Antes e depois de cada cenário, `curl -s -X POST localhost:8090/admin/reset`.

### Dor 1: o relatório do mês não chega

Comando:

```bash
curl -s -w ' [%{http_code} total=%{time_total}s]\n' -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
curl -s "localhost:8090/admin/calls?last=100"   # repetir por cerca de 1 min
```

Observado:

- `504 Gateway Time-out` da borda em 30,03 s.
- A aplicação continua chamando o provider depois do `504`, cerca de uma chamada a cada 10 s, sem ninguém para receber o resultado:

| Tempo desde o pedido | 30 s | 42 s | 54 s | 66 s | 79 s | 91 s |
|---|---|---|---|---|---|---|
| Chamadas `topics` em `/admin/calls` | 4 | 5 | 6 | 7 | 9 | 10 |
| Custo acumulado das concluídas e das entradas enviadas (US$) | 0,096 | 0,121 | 0,146 | 0,172 | 0,223 | 0,248 |

  O custo usa os preços do `claude-fake-large`: US$ 3 por milhão de tokens de entrada e US$ 15 por milhão de saída.

- São 5.000 tickets em lotes de 150, ou seja, 34 chamadas (número calculado a partir do código; a execução não foi acompanhada até o fim). Cada lote observado levou até 9,8 s.

Ao terminar de observar, `docker compose restart app`: sem isso, o laço segue chamando o provider e suja os próximos cenários.

Causa: `app/helpdesk/report.py`, linhas 13 a 22, chama o modelo lote a lote dentro da própria requisição, e nada interrompe o laço quando o cliente desiste. O lote é definido por `TICKETS_PER_CALL = 150` em `app/helpdesk/config.py`.

```python
for first in range(0, len(selected), config.TICKETS_PER_CALL):
    batch = selected[first:first + config.TICKETS_PER_CALL]
    content = "\n".join(f"[{t['id']}] {t['text']}" for t in batch)
    answer = llm.parse_json(llm.call_anthropic(config.REPORT_MODEL, "topics", content))
```

### Dor 2: a sugestão de resposta deixa o atendente olhando uma tela parada

Comando:

```bash
curl -s -o /dev/null -w '%{http_code} ttfb=%{time_starttransfer}s total=%{time_total}s\n' \
  -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
curl -s "localhost:8090/admin/calls"
```

Observado: `200`, primeiro byte em 15,97 s e total em 15,97 s, ou seja, nada aparece antes de o texto inteiro estar pronto. Em `/admin/calls`, uma chamada `suggest` com `stream: false`, 606 tokens de saída e 15.950 ms.

Causa: `app/helpdesk/llm.py`, linhas 20 a 26 (`call_anthropic`), chama `messages.create` sem `stream` e só devolve o texto completo; `app/helpdesk/suggestion.py`, linha 6, e a rota em `app/helpdesk/main.py` entregam um JSON único.

```python
response = anthropic_client.messages.create(
    model=model,
    max_tokens=config.MAX_OUTPUT_TOKENS,
    messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
)
return response.content[0].text
```

### Dor 3: com um provider fora do ar ou travado, parte do helpdesk para

Comando, repetido com `"provider":"anthropic"` e com `"provider":"openai","mode":"timeout"`. No caso do `timeout`, espere cerca de 10 min e leia `/admin/calls` de novo antes do `reset` final, para ver as tentativas seguintes:

```bash
curl -s -X POST localhost:8090/admin/failures -H 'Content-Type: application/json' \
  -d '{"provider":"openai","mode":"error_500"}'
for rota in tickets/classification tickets/reply-suggestion tickets/extraction; do
  curl -s -o /dev/null -w "$rota %{http_code} total=%{time_total}s\n" \
    -X POST "localhost:8000/$rota" -H 'Content-Type: application/json' \
    -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
done
curl -s -o /dev/null -w 'reports/topics %{http_code} total=%{time_total}s\n' \
  -X POST localhost:8000/reports/topics -H 'Content-Type: application/json' \
  -d '{"start":"2026-08-01","end":"2026-08-02"}'
curl -s "localhost:8090/admin/calls"
curl -s -X POST localhost:8090/admin/reset
```

Observado com `error_500` (F3 com o período de `2026-08-01` a `2026-08-02`):

| Provider derrubado | F1 | F2 | F3 | F4 | Tentativas por requisição que falhou |
|---|---|---|---|---|---|
| `openai` | `500` em 1,35 s | `200` em 15,96 s | `200` em 19,69 s | `500` em 1,39 s | 3 (1 chamada mais 2 retries) |
| `anthropic` | `200` em 1,09 s | `500` em 1,33 s | `500` em 1,23 s | `200` em 1,08 s | 3 (1 chamada mais 2 retries) |

Observado com `openai` em `timeout`: F1 e F4 recebem `504` da borda em 30,02 s e 30,01 s; F2 (15,97 s) e F3 (19,71 s) respondem `200`. A aplicação segue esperando depois do `504`: em `/admin/calls`, cada requisição faz 3 tentativas, em 0 s, 300 s e 601 s. Nas duas primeiras, o que encerrou a tentativa foi o `504` do próprio provider simulado aos 300 s; o timeout de leitura do SDK (600 s) não chegou a valer. A terceira ainda estava em andamento quando a observação terminou (cerca de 10 min depois do pedido).

Padrões conferidos nos SDKs instalados no contêiner (`openai` 3.19.0 e `anthropic` 1.8.0, em `_constants.py`): `DEFAULT_TIMEOUT` com `connect=5 s` e `read=600 s`, e `DEFAULT_MAX_RETRIES = 2`. São 20 vezes a paciência da borda em uma única tentativa.

Causa: `app/helpdesk/llm.py`, linhas 8 e 9, cria os clientes sem `timeout` nem `max_retries`, e cada feature chama um único provider, sem alternativa (`classification.py`, linha 11; `extraction.py`, linha 12; `suggestion.py`, linha 6; `report.py`, linha 18). A exceção do SDK não é tratada e vira `500`.

```python
openai_client = OpenAI(api_key=config.OPENAI_API_KEY, base_url=config.OPENAI_BASE_URL)
anthropic_client = Anthropic(api_key=config.ANTHROPIC_API_KEY, base_url=config.ANTHROPIC_BASE_URL)
```

### Dor 4: trocar o modelo exige mudar código e reconstruir a aplicação

Comando (alteração temporária, desfeita ao final):

```bash
chamar_f1() {
  curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' \
    -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
  curl -s "localhost:8090/admin/calls?last=1"   # o campo "model" mostra quem respondeu
}
sed -i 's/^CLASSIFICATION_MODEL = .*/CLASSIFICATION_MODEL = "gpt-fake-mini"/' app/helpdesk/config.py
docker compose restart app && docker compose up -d --wait
chamar_f1
docker compose up -d --build --wait
chamar_f1
git checkout -- app/helpdesk/config.py && docker compose up -d --build --wait
chamar_f1
```

Observado: 

| Passo | Modelo em `/admin/calls` após chamar F1 |
|---|---|
| Arquivo alterado para `gpt-fake-mini`, depois `restart` | `gpt-fake-large` (1,12 s): o contêiner ainda tem o código antigo |
| `up -d --build`, que recriou o `app` (cerca de 23 s) | `gpt-fake-mini` (0,42 s) |
| Alteração desfeita e novo `up -d --build` | `gpt-fake-large` (1,12 s) |

Ao final, `git diff a1aedd7 -- app/` não mostra diferença.

Causa: `app/helpdesk/config.py`, linhas 10 a 13, fixa o modelo físico de cada feature no código, e `app/Dockerfile` copia o código para a imagem (`COPY helpdesk ./helpdesk`).

```python
CLASSIFICATION_MODEL = "gpt-fake-large"
EXTRACTION_MODEL = "gpt-fake-large"
SUGGESTION_MODEL = "claude-fake-large"
REPORT_MODEL = "claude-fake-large"
```

## Como rodar

Requisitos: Docker com Compose v2 e, para os testes, Python 3.12 ou mais novo. As portas 8000, 8090 e 4000 precisam estar livres.

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
```

O gateway cria a chave da aplicação ao subir, sem passo manual. Os valores do `.env.example` são falsos e servem só para o ambiente local. Para encerrar: `docker compose down -v`.

### Suíte de caracterização

A suíte fica em `tests/characterization/` e fixa o corpo das respostas das 4 features, observando só o HTTP pela borda. Com o ambiente no ar:

```bash
python3 -m venv .venv && . .venv/bin/activate   # no Windows: python -m venv .venv e .venv\Scripts\activate
pip install -r tests/requirements.txt
pytest tests/characterization -q
```

Leva cerca de 1 min 30 s, quase todo em sugestões e relatório (o modelo simulado tem latência real). No início da sessão ela chama `POST /admin/reset` no provider simulado, para partir do modo normal.

| Variável | Padrão |
|---|---|
| `HELPDESK_URL` | `http://localhost:8000` |
| `PROVIDER_ADMIN_URL` | `http://localhost:8090` |

### Testes de arquitetura e do gateway

`tests/architecture/` só lê o código e não precisa do ambiente. `tests/gateway/` roda contra o compose no ar, usa o comando `docker compose` e chama `POST /admin/reset`.

```bash
pytest tests/architecture -q
pytest tests/gateway -q
```

Se o compose foi subido com outro nome de projeto (`-p`), informe o nome em `COMPOSE_PROJECT_NAME`. Além das variáveis da suíte de caracterização, `GATEWAY_PUBLIC_URL` (padrão `http://localhost:4000`) e `GATEWAY_APP_KEY` (padrão: o valor do `.env`).

### Métrica de acoplamento

O script `metrics/coupling.py` usa só a biblioteca padrão do Python 3.12 e recebe a pasta `app/helpdesk/` de qualquer checkout e o nome da medição. Ele grava `metrics/results/<nome>.csv` e `metrics/results/<nome>.svg`, ao lado do próprio script. Para medir uma tag, rode o script da sua branch sobre um checkout dela, a partir da raiz do repositório:

```bash
git worktree add ../v1 v1-coupled
python3 metrics/coupling.py ../v1/app/helpdesk v1-coupled
git worktree remove ../v1
git diff --exit-code -- metrics/results   # sem diferença: a medição versionada foi reproduzida
```

Com `--fail-on-pain`, o script também lista os componentes na zona de dor (A < 0,5, I < 0,5 e D ≥ 0,5) e sai com código 1 se algum deles não estiver em `--except` (nomes separados por vírgula):

```bash
python3 metrics/coupling.py app/helpdesk local --fail-on-pain --except schemas
```

Testes da métrica, que não precisam do ambiente no ar:

```bash
python3 -m unittest discover -s tests/metrics
```
