# 0006. Escolher o modo de execução de cada feature pelo contrato

- Status: aceita
- Data: 2026-12-24
- Nível: solução

## Contexto

Uma chamada a modelo demora segundos, custa por token e chega aos poucos, e a borda desiste depois de 30 s sem receber nada. Na `v1-coupled`, as quatro features eram síncronas: o relatório do mês terminava em `504` e a sugestão só aparecia depois de cerca de 16 s (README, Diagnóstico da v1).

Os limites pela borda, com o provider em modo normal, são: F1 completa em até 3 s; primeiro trecho da F2 em até 1,5 s; aceite da F3 em até 1 s; nenhuma feature síncrona passa de 15 s com o provider travado; nenhum `504`.

## Opções consideradas

1. Um modo por feature, escolhido pelas três perguntas da árvore de decisão: síncrono, streaming (SSE) ou Asynchronous Request-Reply.
2. Tudo síncrono, como na v1. Rejeitada: a F2 não mostra nada em 1,5 s e a F3 não cabe na borda quando há fallback.
3. Tudo assíncrono. Rejeitada: F1, F4 e F2 têm alguém esperando; o cliente pagaria consultas repetidas e estado para respostas de cerca de 1 s, e a F2 continuaria sem mostrar o texto aos poucos.
4. F3 numa fila com worker e estado persistido. Rejeitada nesta versão: mais dois serviços para operar, e o requisito não cobra sobreviver a um reinício da aplicação.

## Decisão

### F1: classificação, síncrona

Contrato: entrada de um ticket, saída de dois campos curtos de valores fixos (14 tokens no exemplo), usada na hora.

- Alguém está esperando agora? Sim.
- Cabe no orçamento de latência? Sim: cerca de 1,1 s no modo normal, contra 3 s.
- É consumível aos poucos? Não: um JSON pela metade não serve.

Custo aceito: a conexão fica presa enquanto o gateway percorre a cadeia. Com os dois `large` travados, a resposta leva cerca de 8,5 s; o teto é o prazo de 13 s da aplicação.

Prova: a resposta chega em até 3 s, com uma chamada `classify` em `/admin/calls`.

### F2: sugestão de resposta, streaming

Contrato: texto longo (cerca de 600 tokens, a 40 tokens/s), lido e revisado pelo atendente.

- Alguém está esperando agora? Sim, o atendente.
- Cabe no orçamento de latência? O texto inteiro não (cerca de 16 s); o primeiro trecho sim (cerca de 0,9 s, contra 1,5 s).
- É consumível aos poucos? Sim: o atendente lê enquanto o texto chega.

Custo aceito: a conexão continua aberta por cerca de 16 s; o contrato muda para `text/event-stream`; uma falha depois do `200` só pode ser avisada por um evento `error`, e não há fallback depois do primeiro trecho.

Prova: `curl -N` mostra o primeiro `data:` em até 1,5 s; com `midstream_error` no primário, o stream termina em `event: error`.

### F3: relatório de temas, Asynchronous Request-Reply

Contrato: um relatório agregado dos tickets de um período. O mês tem 5.000 tickets, ou seja, 34 chamadas de 150.

- Alguém está esperando agora? Não: é um relatório gerencial, que pode ser buscado depois.
- Cabe no orçamento de latência? Não de forma garantida. Com as 34 chamadas em paralelo, o mês levou cerca de 11 s no modo normal, mas um único lote com os dois `large` travados leva cerca de 30 s, o que já é a paciência da borda.
- É consumível aos poucos? Não: a contagem por tema só vale com todos os lotes somados.

A tarefa roda dentro da própria aplicação (uma tarefa `asyncio`, com o estado em memória), sem fila nem worker: o trabalho é quase todo espera de rede, e um só processo dá conta dos 34 lotes. Num reinício do `app`, perdem-se os relatórios em andamento e os já prontos: o identificador antigo responde `404`, o pedido precisa ser refeito e as chamadas já feitas são pagas de novo. O estado também não seria compartilhado entre réplicas.

Custo aceito: três rotas em vez de uma, consulta repetida pelo cliente e a perda no reinício. Uma tarefa que não termina chega a `failed` com o motivo, no máximo 55 s depois do aceite.

Prova: `202` com `Location` e `Retry-After` em até 1 s; status `200` enquanto roda, `303` quando pronto; `total_tickets` 5000 e 34 chamadas `topics`.

### F4: extração de pedido e produto, síncrona

Contrato: saída curta e exata (número do pedido e produto), usada para abrir o atendimento.

- Alguém está esperando agora? Sim.
- Cabe no orçamento de latência? Sim: cerca de 1,1 s no modo normal.
- É consumível aos poucos? Não: um número de pedido pela metade é um número errado.

Custo aceito: o mesmo da F1 e, com os dois `large` fora, erro explícito em vez de resposta (ver [0007](0007-politica-de-fallback-por-feature.md)).

Prova: a resposta, ou o `503`, chega em até 15 s.

## Consequências

- Cada feature atende o limite de experiência dela, e nenhuma depende de a borda esperar mais de 30 s.
- O cliente precisa saber consumir três contratos diferentes.
- A aplicação passa a guardar estado (as tarefas da F3), que cresce até o processo reiniciar: não há expiração.
- Sair de um único processo (réplicas, ou sobreviver a reinício) exige revisar esta decisão para a F3.

## Evidência

Com o ambiente no ar:

```bash
curl -s -X POST localhost:8090/admin/reset
T='{"ticket_id":"TK-00042","text":"Meu pedido #481516 n\u00e3o chegou e j\u00e1 passou do prazo, urgente"}'
for rota in classification extraction; do
  curl -s -w ' [%{http_code} total=%{time_total}s]\n' -X POST localhost:8000/tickets/$rota \
    -H 'Content-Type: application/json' -d "$T"
done
curl -sN -w 'primeiro byte=%{time_starttransfer}s total=%{time_total}s\n' \
  -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' -d "$T" | tail -n 4
curl -s -D- -o /dev/null -w 'total=%{time_total}s\n' -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

Os `curl` de status e resultado da F3 e o do `midstream_error` estão na seção Fluxos do README. A perda no reinício se vê consultando um identificador depois de `docker compose restart app`: `404`.
