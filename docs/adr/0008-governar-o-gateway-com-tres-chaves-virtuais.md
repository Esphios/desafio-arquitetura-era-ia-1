# 0008. Governar o gateway com três chaves virtuais de rotas restritas

- Status: aceita
- Data: 2026-12-24
- Nível: solução

## Contexto

O requisito pede ao menos uma chave com orçamento e uma com limite de requisições, recusa antes do provider e a aplicação usando uma chave do próprio gateway. O teto da empresa é de US$ 100 por mês (ver [0001](0001-aceitar-openai-e-anthropic-com-teto-mensal.md)).

A chave virtual do LiteLLM, sozinha, não basta. Ela alcança rotas pass-through se não for restringida. E o proxy aceita que o cliente mande a própria credencial no corpo (`api_key`): o router registra essa credencial como mais um destino do grupo, que passa a atender também a aplicação, até o gateway reiniciar. Uma chave de demonstração conseguiria, assim, derrubar as features.

## Opções consideradas

1. Três chaves virtuais (a da aplicação e duas de demonstração), criadas na subida, com rotas restritas e um hook de pré-chamada que recusa credencial do cliente.
2. A aplicação com a chave mestra. Rejeitada: sem orçamento e com acesso à administração do gateway.
3. Impor o limite de demonstração na própria chave da aplicação. Rejeitada: demonstrar a recusa derrubaria as features, e um limite de requisições baixo quebraria o relatório, que manda 34 chamadas de uma vez.
4. Só a restrição de rotas, sem o hook. Rejeitada: a credencial vai no corpo de uma rota permitida.

## Decisão

| Chave (variável) | Capacidades | Limite | Por quê |
|---|---|---|---|
| Aplicação (`GATEWAY_APP_KEY`) | as quatro | US$ 100 por mês; sem limite de requisições | teto do ADR 0001; a F3 envia 34 chamadas em paralelo |
| `demo-budget` (`GATEWAY_BUDGET_KEY`) | `ticket-classification` | US$ 0,0002 | duas classificações, espaçadas, passam e a terceira é recusada |
| `demo-rpm` (`GATEWAY_RPM_KEY`) | `ticket-classification` | 3 requisições por minuto | a quarta chamada é recusada |

- As três só alcançam `/chat/completions`, `/v1/chat/completions` e `/v1/models`. Rotas de administração e pass-through ficam fechadas. `/models` sem o `/v1` também: a comparação é por prefixo, e ela liberaria `generateContent` e `countTokens`.
- Os destinos de fallback não podem ser pedidos diretamente: só o router os escolhe.
- O hook `gateway/guard.py` recusa com `400` o corpo que traga credencial ou destino, em qualquer nível. `api_base` e `base_url` na raiz o próprio LiteLLM já recusa com `401`, antes do hook.
- As chaves virtuais não são entregues ao `provider-fake`: ele recebe só as chaves dos providers.
- `gateway/bootstrap.py` cria e atualiza as chaves a cada subida. As de demonstração voltam com gasto zero; a da aplicação mantém o gasto.

Orçamento da aplicação esgotado: o gateway recusa a chave antes do provider, e o cliente vê o mesmo erro de indisponibilidade. F1, F2 e F4 respondem `503`; a F3 aceita o pedido com `202` e a tarefa chega a `failed` com o motivo.

## Consequências

- Gasto e abuso têm limite verificável no gateway, sem chegar ao provider.
- O cliente não distingue orçamento esgotado de provider fora: quem opera precisa olhar o log do `app`, que traz a causa.
- Estourado o teto, as quatro features param até o período renovar ou o valor mudar; a saúde do `app` continua `200`, então o alerta precisa olhar o gasto.
- O hook é código nosso dentro do gateway: a cada atualização do LiteLLM é preciso conferir se os campos que ele recusa continuam cobrindo o que o proxy aceita.
- Os valores de demonstração dependem dos preços em `gateway/config.yaml`.
- A contabilização é assíncrona. Antes de cada chamada o LiteLLM reserva o custo máximo possível e só o troca pelo real depois de responder, e o gasto leva cerca de 2 s para chegar ao banco. Um cliente com pouco saldo pode ser recusado antes da hora (por isso o roteiro espera 3 s entre as chamadas), e a chave da aplicação perto do teto também, sobretudo com as 34 chamadas paralelas da F3.

## Evidência

Recusa por orçamento e por limite, sem chamada ao provider: Roteiro de governança do README.

Credencial do cliente e rota fora da lista (esperado, nesta ordem: `400` pelo hook; `401` do próprio LiteLLM para `api_base` na raiz; `403` na rota pass-through; nenhuma chamada em `/admin/calls`):

```bash
set -a; eval "$(tr -d '\r' < .env)"; set +a
curl -s -X POST localhost:8090/admin/reset
curl -s -w ' [%{http_code}]\n' localhost:4000/chat/completions \
  -H "Authorization: Bearer $GATEWAY_APP_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"ticket-classification","api_key":"x0","messages":[{"role":"user","content":"TASK: classify\nFui cobrado duas vezes"}]}'
curl -s -w ' [%{http_code}]\n' localhost:4000/chat/completions \
  -H "Authorization: Bearer $GATEWAY_APP_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"ticket-classification","api_base":"http://provider-fake:8090/openai/v1","messages":[]}'
curl -s -w ' [%{http_code}]\n' localhost:4000/anthropic/v1/messages \
  -H "Authorization: Bearer $GATEWAY_APP_KEY" -H 'Content-Type: application/json' -d '{}'
curl -s 'localhost:8090/admin/calls?last=5'; echo
```

Orçamento da aplicação esgotado (o reinício do gateway devolve o teto de US$ 100):

```bash
set -a; eval "$(tr -d '\r' < .env)"; set +a
chamar() {
  curl -s -w ' [%{http_code}]\n' -X POST localhost:8000/tickets/classification \
    -H 'Content-Type: application/json' -d '{"ticket_id":"TK-00042","text":"Fui cobrado duas vezes"}'
}
chamar    # garante que já há gasto
curl -s -o /dev/null -w '%{http_code}\n' localhost:4000/key/update -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
  -H 'Content-Type: application/json' -d "{\"key\":\"$GATEWAY_APP_KEY\",\"max_budget\":0.000001}"
sleep 3
curl -s -X POST localhost:8090/admin/reset
chamar
curl -s 'localhost:8090/admin/calls?last=5'; echo
docker compose restart gateway && docker compose up -d --wait --no-recreate gateway
chamar
```

Esperado: `503` com o teto reduzido, lista de chamadas vazia e `200` depois do reinício.
