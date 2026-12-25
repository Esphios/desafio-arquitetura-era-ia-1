# 0007. Trocar de provider em falha e usar o modelo fraco só onde a saída serve

- Status: aceita
- Data: 2026-12-24
- Nível: solução

## Contexto

Todo provider falha: erro, limite, lentidão ou conexão sem resposta. O requisito exige timeout, retry limitado e fallback para outro provider em toda capacidade, e deixa por feature a decisão de responder com um `mini` quando nenhum `large` está disponível. É uma decisão de produto: uma resposta pior vale mais que nenhuma?

Comparação de `large` e `mini` no provider simulado, sobre os 5.000 tickets de `data/tickets.jsonl` (em `suggest`, sobre 20):

| Tarefa | Universo | Divergência entre `large` e `mini` |
|---|---|---|
| `classify` | 5.000 tickets | nenhuma |
| `topics` | 34 lotes | nenhuma |
| `suggest` | 20 tickets | todos os textos mais curtos: 1.068 contra 2.427 caracteres em média |
| `extract` | 5.000 tickets | 1.533 tickets (30,7%): 717 no número do pedido e 953 no produto |

Exemplo real de erro da extração: em "Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065.", o `large` devolve `#605065` e o `mini` devolve `#530720`, o número da nota.

## Opções consideradas

1. Cadeia por capacidade no gateway: primário, equivalente `large` no outro provider e, por feature, um `mini`.
2. `mini` em todas as features. Rejeitada: a extração entregaria um número de pedido errado com cara de certo.
3. Nenhum `mini`, só o fallback técnico. Rejeitada: classificação e relatório perderiam disponibilidade sem perder nada em qualidade.
4. Fallback e retry na aplicação. Rejeitada: a aplicação voltaria a conhecer providers e destinos.

## Decisão

Cada destino tem até 2 tentativas em `429` e `5xx`, com espera entre elas, e 1 em timeout. Prazos, em segundos:

| Capacidade | Por tentativa (gateway) | Prazo total (aplicação) |
|---|---|---|
| `ticket-classification` | 4 | 13 |
| `reply-suggestion` | 4 por leitura | 13 até o primeiro trecho; depois, 13 por pausa |
| `topics-report` | 13 | 50 por lote e 55 na tarefa |
| `order-extraction` | 4 | 13 |

Onde cada mecanismo mora:

- Gateway (`gateway/config.yaml`): prazo por tentativa, retry, ordem dos destinos e a ausência de `mini` na extração.
- Aplicação: prazo total (o gateway só tem prazo por tentativa), SDK sem retry (`max_retries=0`), e a tradução do fracasso em `503`, evento `error` ou tarefa `failed`.

O cooldown está desligado. Com um destino por nome no gateway, pular um destino que acabou de falhar faria a resposta depender do histórico de outras requisições, e o comportamento abaixo deixaria de valer para cada chamada. O preço: durante uma queda, toda requisição paga de novo as falhas do primário.

### F1: classificação, com modelo fraco

`gpt-fake-large`, `claude-fake-large`, `gpt-fake-mini`. O `mini` dá a mesma saída, então é melhor que um erro. Com os dois `large` em `error_500`, `timeout` ou `slow`, a F1 responde `200` pelo `mini` (cerca de 6,3 s em `error_500` e 8,5 s nos outros dois). Sem provider algum: `503`.

### F2: sugestão, com modelo fraco

`claude-fake-large`, `gpt-fake-large`, `claude-fake-mini`. O texto do `mini` é mais curto, mas o atendente revisa antes de enviar: um rascunho curto é melhor que nenhum. Com os dois `large` em `error_500` ou `timeout`, o `mini` responde.

Limitação observada: com os dois `large` em `slow` (aceitam a conexão e passam dos 4 s sem o primeiro trecho), o gateway não chega ao `mini`, e a F2 responde `503` em cerca de 8 s.

O fallback vale até o primeiro trecho. Se o modelo cair no meio do texto, o stream termina em `event: error`: continuar com outro modelo colaria dois textos diferentes.

### F3: relatório, com modelo fraco

`claude-fake-large`, `gpt-fake-large`, `claude-fake-mini`. O `mini` dá a mesma saída. Com os dois `large` em `error_500`, `timeout` ou `slow`, o relatório termina (num lote, cerca de 30 s nos dois últimos casos). Sem provider algum, a tarefa chega a `failed` com o motivo.

### F4: extração, sem modelo fraco

`gpt-fake-large`, `claude-fake-large`, sem `mini`: ele erra 30,7% dos tickets, e um número de pedido errado abre o atendimento do pedido errado sem ninguém perceber. Sem `large`: `503`, e quem atende lê o ticket.

## Consequências

- Uma queda de provider vira lentidão, não indisponibilidade, exceto na F4 sem nenhum `large` e na F2 com os dois `large` lentos.
- Com os dois `large` fora, a F2 entrega um texto mais curto sem avisar o cliente de que veio do `mini`.
- Quando quem pediu desiste, o gateway segue a cadeia até o fim: as tentativas continuam aparecendo em `/admin/calls`, e chegam ao provider por uma resposta que ninguém lê. Isso pode acontecer com os lotes já enviados de uma tarefa da F3 que falhou; a aplicação só garante que não envia lotes novos.
- Prazos e destinos estão ligados: aumentar o prazo por tentativa sem rever o total da aplicação impede que o último destino seja alcançado.

## Evidência

Os dois `large` em erro, com as quatro features:

```bash
curl -s -X POST localhost:8090/admin/reset
for alvo in 'openai gpt-fake-large' 'anthropic claude-fake-large'; do
  set -- $alvo
  curl -s -X POST localhost:8090/admin/failures -H 'Content-Type: application/json' \
    -d "{\"provider\":\"$1\",\"model\":\"$2\",\"mode\":\"error_500\"}"; echo
done
T='{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
for rota in classification reply-suggestion extraction; do
  curl -s -w ' [%{http_code} total=%{time_total}s]\n' -X POST localhost:8000/tickets/$rota \
    -H 'Content-Type: application/json' -d "$T" | tail -n 4
done
curl -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' -d '{"start":"2026-08-01","end":"2026-08-01"}'
sleep 15
curl -s 'localhost:8090/admin/calls?last=50' | python3 -c 'import json,sys; d=json.load(sys.stdin); d=d["calls"] if isinstance(d,dict) else d; [print(c["task"], c["provider"], c["model"], c["status"]) for c in sorted(d, key=lambda c: c["ts"])]'
curl -s -X POST localhost:8090/admin/reset
```

Esperado: F1 e F2 `200`, F3 aceita com `202` e F4 `503`; em `/admin/calls`, duas tentativas em cada `large` e, menos em `extract`, o `mini`. Trocando `error_500` por `slow`, a F2 passa a `503` sem chamada ao `mini`.

O erro do `mini` na extração, direto no provider (o segundo resultado traz o número da nota):

```bash
for modelo in gpt-fake-large gpt-fake-mini; do
  curl -s localhost:8090/openai/v1/chat/completions -H 'Authorization: Bearer sk-fake-openai-0001' \
    -H 'Content-Type: application/json' \
    -d '{"model":"'$modelo'","messages":[{"role":"user","content":"TASK: extract\nTenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}]}'
  echo
done
```
