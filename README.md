# Helpdesk com IA: da integração frágil à arquitetura resiliente

## Visão geral

O helpdesk de uma loja online usa IA em quatro pontos: classificar o ticket (F1), sugerir a resposta (F2), resumir os temas de um período (F3) e extrair pedido e produto (F4). A aplicação pede cada um por um nome lógico a um AI Gateway self-hosted (LiteLLM Proxy), com uma chave do próprio gateway: modelo físico, provider e chaves dos providers ficam só no gateway. Cada feature tem o seu modo de execução: F1 e F4 síncronas, F2 em streaming e F3 assíncrona.

Quando um provider cai, o gateway repete a chamada dentro do limite e passa para o modelo equivalente do outro provider. Sem nenhum dos dois modelos `large`, F1, F2 e F3 respondem com um modelo menor e a F4 falha de propósito; a F2 também falha se os dois só estiverem lentos. Quando nenhum modelo responde, o cliente recebe um erro explícito (`503`, evento `error` na F2 já iniciada ou estado `failed` na F3), nunca `504` da borda. Os detalhes estão na [Tabela de fallback](#tabela-de-fallback).

## Diagnóstico da v1

Esta seção descreve a aplicação como foi recebida: os trechos de `app/` citados e os comandos valem na tag `v1-coupled`, não no código atual. Medido em 25/12/2026 sobre o commit `a1aedd7`, com o provider simulado, pela borda. Os comandos supõem bash no Linux ou no WSL, na raiz do repositório, com o ambiente no ar. Antes e depois de cada cenário, `curl -s -X POST localhost:8090/admin/reset`.

### Dor 1: o relatório do mês não chega

Comando:

```bash
curl -s -w ' [%{http_code} total=%{time_total}s]\n' -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
curl -s "localhost:8090/admin/calls?last=100"   # repetir por cerca de 1 min
```

Observado:

- `504 Gateway Time-out` da borda em cerca de 30 s.
- A aplicação continua chamando o provider depois do `504`, cerca de uma chamada a cada 10 s, sem ninguém para receber o resultado:

| Tempo desde o pedido | 30 s | 42 s | 54 s | 66 s | 79 s | 91 s |
|---|---|---|---|---|---|---|
| Chamadas `topics` em `/admin/calls` | 4 | 5 | 6 | 7 | 9 | 10 |
| Custo acumulado das concluídas e das entradas enviadas (US$) | 0,096 | 0,121 | 0,146 | 0,172 | 0,222 | 0,248 |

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
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
curl -s "localhost:8090/admin/calls"
```

Observado: `200`, primeiro byte e total em cerca de 16 s, ou seja, nada aparece antes de o texto inteiro estar pronto. Em `/admin/calls`, uma chamada `suggest` com `stream: false`, 606 tokens de saída e cerca de 16 s.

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

Comando, repetido com `"provider":"anthropic"` e com `"provider":"openai","mode":"timeout"`. No caso do `timeout`, espere cerca de 10 min e leia `/admin/calls` de novo antes do `reset`, para ver as tentativas seguintes:

```bash
curl -s -X POST localhost:8090/admin/failures -H 'Content-Type: application/json' \
  -d '{"provider":"openai","mode":"error_500"}'
for rota in tickets/classification tickets/reply-suggestion tickets/extraction; do
  curl -s -o /dev/null -w "$rota %{http_code} total=%{time_total}s\n" \
    -X POST "localhost:8000/$rota" -H 'Content-Type: application/json' \
    -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
done
curl -s -o /dev/null -w 'reports/topics %{http_code} total=%{time_total}s\n' \
  -X POST localhost:8000/reports/topics -H 'Content-Type: application/json' \
  -d '{"start":"2026-08-01","end":"2026-08-02"}'
curl -s "localhost:8090/admin/calls"
```

Observado com `error_500` (F3 com o período de `2026-08-01` a `2026-08-02`):

| Provider derrubado | F1 | F2 | F3 | F4 | Tentativas por requisição que falhou |
|---|---|---|---|---|---|
| `openai` | `500` em cerca de 1,2 s | `200` em cerca de 16 s | `200` em cerca de 20 s | `500` em cerca de 1,4 s | 3 (1 chamada mais 2 retries) |
| `anthropic` | `200` em cerca de 1,1 s | `500` em cerca de 1,4 s | `500` em cerca de 1,4 s | `200` em cerca de 1,1 s | 3 (1 chamada mais 2 retries) |

Observado com `openai` em `timeout`: F1 e F4 recebem `504` da borda em cerca de 30 s; F2 (cerca de 16 s) e F3 (cerca de 20 s) respondem `200`. A aplicação segue esperando depois do `504`: em `/admin/calls`, cada requisição faz 3 tentativas, em 0 s, 300 s e 601 s. Nas duas primeiras, o que encerrou a tentativa foi o `504` do próprio provider simulado aos 300 s; o timeout de leitura do SDK (600 s) não chegou a valer. A terceira ainda estava em andamento quando a observação terminou (cerca de 10 min depois do pedido).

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
    -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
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
| Arquivo alterado para `gpt-fake-mini`, depois `restart` | `gpt-fake-large` (cerca de 1,1 s): o contêiner ainda tem o código antigo |
| `up -d --build`, que recriou o `app` (cerca de 23 s) | `gpt-fake-mini` (cerca de 0,4 s) |
| Alteração desfeita e novo `up -d --build` | `gpt-fake-large` (cerca de 1,1 s) |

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

Serviços do compose: `edge` (nginx em `localhost:8000`, que encerra com `504` após 30 s sem resposta), `app` (FastAPI na porta interna 8080), `gateway` (`localhost:4000`), `postgres` (chaves do gateway, sem porta publicada) e `provider-fake` (provider simulado em `localhost:8090`).

Os comandos deste README são de bash, na raiz do repositório. Os corpos JSON escrevem os acentos como `\u00e3`, porque o `curl` do Git Bash do Windows recodifica acentos passados em `-d` e a aplicação responde `400`. Onde aparece `python3`, no Git Bash use `python` (`alias python3=python`).

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
```

O gateway cria as chaves virtuais ao subir, sem passo manual, e só fica `healthy` depois disso. Trocar o valor de uma chave no `.env` e rodar `docker compose up -d --wait` revoga a antiga e cria a nova, mesmo mantendo o volume (o gasto acumulado da chave trocada recomeça do zero). Os valores do `.env.example` são falsos e servem só para o ambiente local. Para encerrar: `docker compose down -v`.

### Suíte de caracterização

A suíte fica em `tests/characterization/` e fixa o corpo das respostas das 4 features, observando só o HTTP pela borda. Com o ambiente no ar:

```bash
python3 -m venv .venv && . .venv/bin/activate   # no Windows: python -m venv .venv e .venv\Scripts\activate
pip install -r tests/requirements.txt
pytest tests/characterization -q
```

Leva cerca de 1 min 30 s, quase todo em sugestões e relatório (o modelo simulado tem latência real). Nas tags, a suíte fixa o contrato síncrono; na `main`, a F2 é lida como stream e a F3 pelo ciclo `202`, status e resultado, com os mesmos valores esperados. No início da sessão ela chama `POST /admin/reset` no provider simulado, para partir do modo normal.

| Variável | Padrão |
|---|---|
| `HELPDESK_URL` | `http://localhost:8000` |
| `PROVIDER_ADMIN_URL` | `http://localhost:8090` |

### Testes da documentação

`tests/docs/` confere a forma dos ADRs e deste README contra a configuração. Não precisa do ambiente.

```bash
pytest tests/docs -q
```

### Testes de arquitetura e do gateway

`tests/architecture/` só lê o código e não precisa do ambiente. `tests/gateway/` roda contra o compose no ar, usa o comando `docker compose` e chama `POST /admin/reset`.

```bash
pytest tests/architecture -q
pytest tests/gateway -q
```

Se o compose foi subido com outro nome de projeto (`-p`), informe o nome em `COMPOSE_PROJECT_NAME`. Além das variáveis da suíte de caracterização, `GATEWAY_PUBLIC_URL` (padrão `http://localhost:4000`) e `GATEWAY_APP_KEY` (padrão: o valor do `.env`).

### Testes de resiliência e de governança

`tests/resilience/` provoca as falhas no provider simulado e confere as tentativas em `/admin/calls`. `tests/governance/` confere chaves, recusas, rotas, reinício e troca de modelo (edita `gateway/config.yaml` e o restaura). Rodam contra o compose no ar, reiniciam o `gateway` algumas vezes e não podem rodar em paralelo entre si nem com as outras suítes. As rotas pass-through sem base local (Bedrock, Vertex e Langfuse) só são chamadas numa segunda cópia do gateway, em rede sem internet (`tests/compose.offline.yaml`), que o próprio teste sobe e derruba.

```bash
pytest tests/resilience -q     # cerca de 4 min
pytest tests/governance -q     # cerca de 7 min
```

### Testes dos fluxos

`tests/flows/` cobre o modo de execução de cada feature. Os unitários da tarefa e do stream usam portas falsas e não precisam do ambiente; os demais rodam contra o compose no ar, provocam as falhas no provider simulado e param o `provider-fake` e reiniciam o `gateway` em alguns cenários, por isso não podem rodar em paralelo com outras suítes que usem o ambiente.

```bash
pytest tests/flows/test_report_task.py tests/flows/test_suggestion_events.py -q   # sem ambiente
pytest tests/flows -q     # cerca de 6 min 30 s
```

### Métrica de acoplamento

O script `metrics/coupling.py` usa só a biblioteca padrão do Python 3.12 e recebe a pasta `app/helpdesk/` de qualquer checkout e o nome da medição. Ele grava `metrics/results/<nome>.csv` e `metrics/results/<nome>.svg`, ao lado do próprio script. Para medir uma tag, rode o script da sua branch sobre um checkout dela, a partir da raiz do repositório:

```bash
git worktree add ../v1 v1-coupled &&
  python3 metrics/coupling.py ../v1/app/helpdesk v1-coupled &&
  git worktree remove ../v1 &&
  git diff --exit-code -- metrics/results   # sem diferença: a medição versionada foi reproduzida
```

Com `--fail-on-pain`, o script também lista os componentes na zona de dor (A < 0,5, I < 0,5 e D ≥ 0,5) e sai com código 1 se algum deles não estiver em `--except` (nomes separados por vírgula):

```bash
python3 metrics/coupling.py app/helpdesk local --out-dir /tmp/metrica --fail-on-pain --except schemas
```

Testes da métrica, que não precisam do ambiente no ar:

```bash
python3 -m unittest discover -s tests/metrics
```

## Métrica

Os gráficos A × I ficam em `metrics/results/`, um por medição, todos feitos pelo mesmo script:

| Medição | Componentes na zona de dor | Leitura |
|---|---|---|
| [`v1-coupled`](metrics/results/v1-coupled.svg) | `config` (D=1,00), `llm` (D=0,80), `schemas` (D=1,00) | configuração e cliente dos providers são concretos e todas as features dependem deles |
| [`v2-decoupled`](metrics/results/v2-decoupled.svg) | `schemas` (D=1,00) | `config` e `llm` saíram; as features passaram a depender de `ports`, abstrato e estável (A=1,00, I=0,00) |
| [`main`](metrics/results/main.svg) | `schemas` (D=1,00) | os fluxos acrescentaram `jobs`, concreto, mas com I=0,67; `ports` ganhou as portas de streaming e de tarefas (A=0,80, D=0,09) |

`schemas` é a única exceção: são os tipos de dados do contrato HTTP e da tarefa, estáveis por natureza.

## Tabela de capacidades

A aplicação conhece só os nomes da primeira coluna. O resto está em `gateway/config.yaml`. O único componente que chama o gateway é `adapters.gateway` (`app/helpdesk/adapters/gateway.py`): as features conhecem só as portas de `app/helpdesk/ports.py`, e `app/helpdesk/main.py` monta tudo.

| Capacidade | Feature | Primário | Fallback técnico | Modelo fraco | Prazo por tentativa no gateway | Prazo na aplicação | Tentativas por destino (`429`/`5xx`, timeout) |
|---|---|---|---|---|---|---|---|
| `ticket-classification` | F1 `POST /tickets/classification` | `openai` / `gpt-fake-large` | `anthropic` / `claude-fake-large` | `openai` / `gpt-fake-mini` | 4 s | 13 s | 2 e 1 |
| `reply-suggestion` | F2 `POST /tickets/reply-suggestion` | `anthropic` / `claude-fake-large` | `openai` / `gpt-fake-large` | `anthropic` / `claude-fake-mini` | 4 s por leitura (streaming) | 13 s até o primeiro trecho e, depois, 13 s por pausa | 2 e 1 |
| `topics-report` | F3 `POST /reports/topics`, 1 chamada a cada 150 tickets | `anthropic` / `claude-fake-large` | `openai` / `gpt-fake-large` | `anthropic` / `claude-fake-mini` | 13 s | 50 s por lote e 55 s na tarefa toda | 2 e 1 |
| `order-extraction` | F4 `POST /tickets/extraction` | `openai` / `gpt-fake-large` | `anthropic` / `claude-fake-large` | nenhum | 4 s | 13 s | 2 e 1 |

Tentativas, por destino e só no gateway (o SDK da aplicação usa `max_retries=0`): até 2 em `429` e `5xx`, com espera entre elas; 1 em timeout. Não há cooldown: cada requisição volta a tentar o primário.

O gateway cria três chaves virtuais na subida, limitadas a `/chat/completions` (com ou sem `/v1`) e à listagem em `/v1/models`. Ficam fechadas as demais rotas, entre elas `/models` sem o `/v1` (que liberaria também `generateContent` e `countTokens`) e as pass-through.

| Chave (variável) | Capacidades | Limite |
|---|---|---|
| Aplicação (`GATEWAY_APP_KEY`) | as quatro | orçamento de US$ 100 por mês, sem limite de requisições |
| `demo-budget` (`GATEWAY_BUDGET_KEY`) | `ticket-classification` | orçamento de US$ 0,0002 |
| `demo-rpm` (`GATEWAY_RPM_KEY`) | `ticket-classification` | 3 requisições por minuto |

Os destinos de fallback não podem ser pedidos diretamente por chave alguma: quem os escolhe é o router do gateway.

O cliente também não escolhe credencial nem destino. Um corpo com `api_key`, ou outro campo de credencial, é recusado com `400` pelo hook `gateway/guard.py`, que inspeciona os objetos e as listas do JSON em qualquer profundidade (uma credencial escrita dentro de um valor em string passa com `200`, mas não registra destino nem é usada); `api_base` e `base_url` na raiz do corpo já são recusados pelo próprio LiteLLM, com `401`. Sem o hook, uma `api_key` no corpo registrava um destino novo no grupo, que passava a atender também a aplicação até o gateway reiniciar.

## Tabela de fallback

| Feature | Primário com falha | Os dois `large` em erro (`429`, `5xx`) | Os dois `large` em `timeout` | Os dois `large` em `slow` | Os dois providers fora |
|---|---|---|---|---|---|
| F1 | equivalente | `gpt-fake-mini` (mesma saída), cerca de 6 s (10 s com `429`) | `gpt-fake-mini`, cerca de 9 s | `gpt-fake-mini`, cerca de 9 s | `503` |
| F2 | equivalente | `claude-fake-mini` (texto mais curto, que o atendente revisa), primeiro trecho em cerca de 6 s (10 s com `429`) | `claude-fake-mini`, primeiro trecho em cerca de 9 s | `503` em cerca de 8 s, sem chegar ao mini | `503` antes do primeiro trecho; evento `error` depois dele |
| F3 | equivalente | `claude-fake-mini` (mesma saída), mês inteiro em cerca de 10 s | `claude-fake-mini`, mês inteiro em cerca de 31 s | `claude-fake-mini`, mês inteiro em cerca de 31 s | tarefa `failed`, com o motivo |
| F4 | equivalente | `503` em cerca de 5 s (10 s com `429`), sem mini: ele erra pedido ou produto em 30,7% dos 5.000 tickets | `503` em cerca de 8 s | `503` em cerca de 8 s | `503` |

As três colunas dos dois `large` foram medidas em 25/12/2026, pela borda, uma requisição por vez, com cada modelo `large` posto no modo pelo `POST /admin/failures`. Na F3, um relatório de um dia (um lote) levou cerca de 8 s com `5xx` e cerca de 30 s com `timeout` ou `slow`. O `429` demora mais porque o gateway respeita o `Retry-After` de 2 s do provider antes da segunda tentativa.

O fallback vale até o primeiro trecho da F2: se o modelo cair no meio do texto, o stream termina com `event: error`, sem continuar com outro modelo. Depois de a aplicação desistir de uma chamada, o gateway pode seguir a cadeia até o fim, e essas tentativas ainda aparecem em `/admin/calls`; a tarefa da F3 que falhou não envia lotes novos.

A exceção da F2 é o modo `slow`: os dois `large` aceitam a conexão e passam dos 4 s sem entregar o primeiro trecho, e o gateway não tenta o mini. Em `/admin/calls` ficam só as duas chamadas aos `large`.

Para ver o fallback, com o ambiente no ar:

```bash
curl -s -o /dev/null -X POST localhost:8090/admin/reset
curl -s -o /dev/null -X POST localhost:8090/admin/failures -H 'Content-Type: application/json' \
  -d '{"provider":"openai","mode":"error_500"}'
curl -s -w ' [%{http_code} total=%{time_total}s]\n' -X POST localhost:8000/tickets/classification \
  -H 'Content-Type: application/json' -d '{"ticket_id":"TK-00042","text":"Fui cobrado duas vezes"}'
curl -s localhost:8090/admin/calls | python3 -c 'import json,sys; d=json.load(sys.stdin); d=d["calls"] if isinstance(d,dict) else d; [print(c["provider"], c["model"], c["status"]) for c in sorted(d, key=lambda c: c["ts"])]'
curl -s -o /dev/null -X POST localhost:8090/admin/reset
```

Observado (25/12/2026; o tempo total fica em cerca de 4 s):

```text
{"ticket_id":"TK-00042","category":"payment","priority":"high"} [200 total=4.111762s]
openai gpt-fake-large 500
openai gpt-fake-large 500
anthropic claude-fake-large 200
```

## Fluxos

| Feature | Modo | Por quê | Limite pela borda |
|---|---|---|---|
| F1 classificar | síncrono | há alguém esperando e a resposta é curta | resposta em até 3 s no modo normal |
| F2 sugerir | streaming SSE | o texto leva cerca de 16 s e pode ser lido aos poucos | primeiro trecho em até 1,5 s |
| F3 relatório | Asynchronous Request-Reply | o mês são 34 chamadas, acima dos 30 s da borda | `202` em até 1 s |
| F4 extrair | síncrono | há alguém esperando e a resposta é curta | resposta, ou `503`, em até 15 s |

Com o ambiente no ar, pela borda:

### F1 e F4

```bash
curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
curl -s -X POST localhost:8000/tickets/extraction -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
```

### F2: streaming

```bash
curl -N -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
```

A resposta é `200` com `Content-Type: text/event-stream`, um evento por trecho e um evento final:

```text
data: {"chunk": "Olá!"}
data: ...
event: end
data: {"ticket_id": "TK-00042"}
```

Os eventos são separados por uma linha em branco. A aplicação só envia o `200` depois do primeiro trecho, então uma falha anterior é um `503` comum. Uma falha no meio termina o stream com `event: error` e `data: {"ticket_id": "TK-00042", "message": "A geração foi interrompida"}`, o que se reproduz com:

```bash
curl -s -X POST localhost:8090/admin/failures -H 'Content-Type: application/json' \
  -d '{"provider":"anthropic","model":"claude-fake-large","mode":"midstream_error"}'
curl -sN -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
curl -s -X POST localhost:8090/admin/reset
```

### F3: pedido, status e resultado

```bash
curl -s -D- -o /dev/null -X POST localhost:8000/reports/topics -H 'Content-Type: application/json' \
  -d '{"start":"2026-08-01","end":"2026-08-31"}' | tee /tmp/f3.txt      # 202, Location e Retry-After: 5
ID=$(sed -n 's|^[Ll]ocation: .*/||p' /tmp/f3.txt | tr -d '\r')
# espera: o status responde 200 enquanto pending, running ou failed
while r=$(curl -s -w ' [%{http_code}]' localhost:8000/reports/topics/status/$ID); echo "$r"
  echo "$r" | grep -qE '"(pending|running)"'
do sleep 2; done
curl -s -D- -o /dev/null localhost:8000/reports/topics/status/$ID          # 303 com Location quando pronto
curl -s localhost:8000/reports/topics/$ID                                  # o relatório
```

O status responde `{"state":"running","progress":"1800/5000"}` (tickets já resumidos sobre o total) e, em `failed`, acrescenta `reason`. Identificador desconhecido, ou resultado que ainda não existe, é `404`. A tarefa roda dentro da própria aplicação, com o estado em memória: reiniciar o `app` descarta os relatórios, e um cliente que consulta um identificador antigo recebe `404`.

## Troca de modelo

Edite a entrada da capacidade em `gateway/config.yaml` (modelo, base URL, chave e preços) e reinicie só o `gateway`. A aplicação não é reconstruída nem reiniciada. Depois do `restart`, o gateway leva de 15 a 25 s para voltar a responder; o segundo comando espera por isso, e chamadas feitas antes recebem `503`.

O exemplo troca o primário da F1 pelo mini (mantendo os preços antigos, o que basta para a demonstração) e desfaz no final com `git checkout`:

```bash
curl -s -o /dev/null -X POST localhost:8090/admin/reset
docker inspect -f 'app iniciado em {{.State.StartedAt}}' "$(docker compose ps -q app)"
sed -i '0,/model: openai\/gpt-fake-large/s//model: openai\/gpt-fake-mini/' gateway/config.yaml
docker compose restart gateway && docker compose up -d --wait --no-recreate gateway
curl -s -w ' [%{http_code}]\n' -X POST localhost:8000/tickets/classification \
  -H 'Content-Type: application/json' -d '{"ticket_id":"TK-00042","text":"Fui cobrado duas vezes"}'
curl -s 'localhost:8090/admin/calls?last=1'; echo
docker inspect -f 'app iniciado em {{.State.StartedAt}}' "$(docker compose ps -q app)"
git checkout -- gateway/config.yaml
docker compose restart gateway && docker compose up -d --wait --no-recreate gateway
```

Observado (25/12/2026), com o `app` iniciado no mesmo instante antes e depois:

```text
app iniciado em 2026-12-25T03:52:35.599417052Z
{"ticket_id":"TK-00042","category":"payment","priority":"high"} [200]
[{..., "provider":"openai","model":"gpt-fake-mini","task":"classify","status":200, ...}]
app iniciado em 2026-12-25T03:52:35.599417052Z
```

## Roteiro de governança

Recusa por orçamento e por limite de requisições, sem que a recusa chegue ao provider. Rode em bash, na raiz do repositório, com o ambiente no ar. O primeiro comando reinicia o gateway, o que zera o gasto das chaves de demonstração e a janela de um minuto: por isso o roteiro pode ser repetido.

```bash
docker compose restart gateway && docker compose up -d --wait --no-recreate gateway
set -a; eval "$(tr -d '\r' < .env)"; set +a
curl -s -o /dev/null -X POST localhost:8090/admin/reset
chamar() {
  curl -s -w ' [%{http_code}]\n' localhost:4000/chat/completions -H "Authorization: Bearer $1" \
    -H 'Content-Type: application/json' \
    -d '{"model":"ticket-classification","messages":[{"role":"user","content":"TASK: classify\nFui cobrado duas vezes"}]}' \
    | cut -c1-220
}
contar() {
  curl -s 'localhost:8090/admin/calls?last=1000' | python3 -c 'import json,sys; d=json.load(sys.stdin); print("chamadas no provider:", len(d["calls"] if isinstance(d,dict) else d))'
}

# Orçamento: duas passam, a terceira estoura
# (a pausa espera o gateway registrar o gasto da chamada anterior)
chamar "$GATEWAY_BUDGET_KEY"; sleep 3; chamar "$GATEWAY_BUDGET_KEY"; sleep 3; contar
chamar "$GATEWAY_BUDGET_KEY"; contar

# Limite: três passam, a quarta é recusada
chamar "$GATEWAY_RPM_KEY"; chamar "$GATEWAY_RPM_KEY"; chamar "$GATEWAY_RPM_KEY"; contar
chamar "$GATEWAY_RPM_KEY"; contar
```

As pausas no orçamento existem porque o LiteLLM grava o gasto de forma assíncrona, cerca de 2 s depois da resposta. Pelo mesmo motivo, um gasto zerado logo depois de uma chamada (`/key/update` com `spend: 0`) é desfeito pela gravação pendente.

O `cut` só encurta as linhas. Observado (25/12/2026), igual em duas execuções seguidas (respostas aceitas e identificadores abreviados com `...`):

```text
{"id":"chatcmpl-...","model":"ticket-classification", ...
{"id":"chatcmpl-...","model":"ticket-classification", ...
chamadas no provider: 2
{"error":{"message":"Budget has been exceeded! Key=demo-budget (sk-...0001) Current cost: 0.00027000000000000196, Max budget: 0.0002","type":"budget_exceeded","param":null,"code":"429"}} [429]
chamadas no provider: 2
{"id":"chatcmpl-...","model":"ticket-classification", ...
{"id":"chatcmpl-...","model":"ticket-classification", ...
{"id":"chatcmpl-...","model":"ticket-classification", ...
chamadas no provider: 5
{"error":{"message":"Rate limit exceeded for api_key: <hash>. Limit type: requests. Current limit: 3, Remaining: 0. Limit resets at: ..."
chamadas no provider: 5
```

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-aceitar-openai-e-anthropic-com-teto-mensal.md) | corporativa | OpenAI e Anthropic como providers, com teto de US$ 100 por mês |
| [0002](docs/adr/0002-usar-litellm-proxy-como-gateway.md) | solução | LiteLLM Proxy como único caminho da aplicação até os providers |
| [0003](docs/adr/0003-expor-uma-capacidade-logica-por-feature.md) | solução | Uma capacidade lógica por feature, com os modelos físicos mapeados no gateway |
| [0004](docs/adr/0004-adicionar-postgres-para-governanca.md) | solução | Postgres para sustentar chaves virtuais e orçamento |
| [0005](docs/adr/0005-ler-a-metrica-e-declarar-schemas-como-excecao.md) | software | `schemas` como única exceção na zona de dor |
| [0006](docs/adr/0006-escolher-o-modo-de-execucao-por-feature.md) | solução | F1 e F4 síncronas, F2 em streaming, F3 assíncrona dentro da aplicação |
| [0007](docs/adr/0007-politica-de-fallback-por-feature.md) | solução | Fallback para o outro provider; modelo fraco em F1 a F3, nunca na F4 |
| [0008](docs/adr/0008-governar-o-gateway-com-tres-chaves-virtuais.md) | solução | Três chaves virtuais com rotas restritas, sem credencial do cliente |

O plano e o registro da refatoração estão em [`docs/refactoring-plan.md`](docs/refactoring-plan.md).
