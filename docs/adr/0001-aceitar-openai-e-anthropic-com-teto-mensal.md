# 0001. Aceitar OpenAI e Anthropic como providers, com teto mensal de US$ 100

- Status: aceita
- Data: 2026-12-24
- Nível: corporativa

## Contexto

A empresa paga por token e precisa decidir com quem pode falar e quanto pode gastar. Na `v1-coupled`, com o provider em falha ou travado, parte do helpdesk parava (Diagnóstico da v1, dor 3), e o relatório do mês continuava gastando depois do `504`, sem ninguém para receber o resultado (dor 1).

Custo por uso, calculado sobre os 5.000 tickets de `data/tickets.jsonl` com o gerador de respostas e os preços do provider simulado (tokens = `ceil(caracteres / 4)`, incluída a linha `TASK:`), nos modelos primários desta versão:

| Feature | Primário | Custo médio | 5.000 tickets de agosto |
|---|---|---|---|
| F1 classificação | `gpt-fake-large` | US$ 0,000235 por ticket | US$ 1,18 |
| F4 extração | `gpt-fake-large` | US$ 0,000226 por ticket | US$ 1,13 |
| F2 sugestão | `claude-fake-large` | US$ 0,009254 por ticket | US$ 46,27 |
| F3 relatório do mês (34 lotes) | `claude-fake-large` | US$ 0,85 por relatório | US$ 0,85 |

Premissas, que não são fatos do cenário: o volume mensal se mantém em 5.000 tickets (o de agosto de 2026); cada ticket é classificado, extraído e recebe uma sugestão, uma vez; há um relatório do mês por mês; tentativas que falham não são cobradas.

Com essas premissas, o mês custa US$ 49,42.

## Opções consideradas

1. Aceitar OpenAI e Anthropic, só através do gateway, com teto de US$ 100 por mês, cerca do dobro do mês de referência.
2. Aceitar um único provider. Rejeitada: não há destino equivalente quando ele cai, e o requisito de resiliência exige fallback para outro provider.
3. Não fixar teto e apenas acompanhar o gasto. Rejeitada: um laço sem controle, como o do relatório da v1, só apareceria na fatura.
4. Teto de US$ 50, rente ao mês de referência. Rejeitada: sobrariam US$ 0,58 (1,2%), e um segundo relatório do mês ou F1 e F4 atendidas o mês todo pelo `claude-fake-large` (US$ 50,24) já derrubariam a IA do helpdesk por uso legítimo.

## Decisão

Os providers aceitos são OpenAI e Anthropic. As credenciais deles vivem só no gateway, e um novo provider exige revisar este ADR.

O teto é de US$ 100 por mês na chave da aplicação. Ele existe para conter gasto anormal, não para racionar o uso normal: cobre o mês de referência (US$ 49,42) e também um relatório do mês por dia (US$ 74,04), e ainda assim barra um laço sem controle.

Quase todo o gasto é a F2. Com `gpt-fake-large` como primário dela, o mesmo mês custaria US$ 34,11; os dois `large` são equivalentes. Se o gasto se aproximar do teto, trocar esse primário, só na configuração do gateway, vem antes de elevar o valor.

## Consequências

- O gasto tem um limite verificável, e a recusa acontece no gateway, antes do provider.
- Estourado o teto, a chave da aplicação é recusada e as quatro features ficam sem IA até a renovação do período ou uma mudança no gateway.
- O gasto precisa ser acompanhado durante o mês, e o teto revisto quando o volume ou os preços mudarem.
- O teto vale sobre o custo calculado com os preços declarados em `gateway/config.yaml`; preço errado ali é teto errado.
- O teto e o período mensal estão na chave da aplicação, que também não alcança as rotas pass-through do gateway (ver [0008](0008-governar-o-gateway-com-tres-chaves-virtuais.md)). Na tag `v2-decoupled`, anterior à governança, nada disso existia.

## Evidência

Providers e custo de uma chamada real (o `/admin/calls` traz provider, modelo e tokens):

```bash
curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Quero trocar o pedido #605065"}'
curl -s "localhost:8090/admin/calls?last=5"
```

Esperado: uma chamada `anthropic` / `claude-fake-large`; custo = `input_tokens` x 3 / 1.000.000 + `output_tokens` x 15 / 1.000.000.

Teto configurado na chave da aplicação (esperado: `max_budget` 100 e `budget_duration` `1mo`):

```bash
curl -s "localhost:4000/key/info?key=sk-fake-application-0001" \
  -H "Authorization: Bearer sk-fake-master-0001"
```
