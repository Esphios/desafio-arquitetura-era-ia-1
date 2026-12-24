# 0001. Aceitar OpenAI e Anthropic como providers, com teto mensal de US$ 50

- Status: proposta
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

1. Aceitar OpenAI e Anthropic, só através do gateway, com teto de US$ 50 por mês.
2. Aceitar um único provider. Rejeitada: não há destino equivalente quando ele cai, e o requisito de resiliência exige fallback para outro provider.
3. Não fixar teto e apenas acompanhar o gasto. Rejeitada: um laço sem controle, como o do relatório da v1, só apareceria na fatura.
4. Teto de US$ 75 (cerca de 1,5 vez o mês de referência, suficiente para um relatório do mês por dia: US$ 74,04). Não adotada nesta proposta: o cenário não traz a demanda que justificaria essa folga. É a alternativa a avaliar na aprovação.

## Decisão

Os providers aceitos são OpenAI e Anthropic. As credenciais deles vivem só no gateway, e um novo provider exige revisar este ADR.

O teto é de US$ 50 por mês na chave da aplicação. **A conta não dá folga a esse valor:** sobram US$ 0,58 (1,2%) sobre o mês de referência. Por isso o status é `proposta`. Qualquer um destes desvios estoura o teto:

- um segundo relatório do mês (US$ 0,85);
- o mês inteiro com a OpenAI fora e F1 e F4 atendidas pelo `claude-fake-large` (US$ 50,24);
- cerca de 1,2% a mais de sugestões (retrabalho ou volume).

Quase todo o gasto é a F2. Com `gpt-fake-large` como primário dela, o mesmo mês custaria US$ 34,11; os dois `large` são equivalentes. Trocar o primário é a primeira saída antes de elevar o teto.

## Consequências

- O gasto tem um limite verificável, e a recusa acontece no gateway, antes do provider.
- Estourado o teto, a chave da aplicação é recusada e as quatro features ficam sem IA até a renovação do período ou uma mudança no gateway. Com 1,2% de folga, isso é provável, não excepcional.
- O gasto precisa ser acompanhado durante o mês, e o teto revisto quando o volume ou os preços mudarem.
- O teto vale sobre o custo calculado com os preços declarados em `gateway/config.yaml`; preço errado ali é teto errado.
- Na `v2-decoupled`, a chave ainda não tem teto, e as rotas pass-through do gateway não estão bloqueadas para ela. O teto, o período mensal e a restrição de rotas dependem da etapa de governança. <!-- CONFERIR-U4 -->

## Evidência

Providers e custo de uma chamada real (o `/admin/calls` traz provider, modelo e tokens):

```bash
curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Quero trocar o pedido #605065"}'
curl -s "localhost:8090/admin/calls?last=5"
```

Esperado: uma chamada `anthropic` / `claude-fake-large`; custo = `input_tokens` x 3 / 1.000.000 + `output_tokens` x 15 / 1.000.000.

Teto configurado na chave da aplicação (esperado: `max_budget` 50):

```bash
curl -s "localhost:4000/key/info?key=sk-fake-application-0001" \
  -H "Authorization: Bearer sk-fake-master-0001"
```

<!-- CONFERIR-U4 -->
