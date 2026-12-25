# 0003. Expor uma capacidade lógica por feature e mapear os modelos físicos no gateway

- Status: aceita
- Data: 2026-12-24
- Nível: solução

## Contexto

As quatro features têm exigências diferentes (saída curta ou longa, com ou sem revisão humana, alguém esperando ou não) e toleram um modelo pior de formas diferentes. Comparando `large` e `mini` nos 5.000 tickets, com o código de geração do provider simulado: `classify` é idêntico, `topics` (34 lotes) é idêntico, `suggest` sai mais curto (1,34 milhão contra 3,04 milhões de tokens de saída no total) e `extract` difere em 1.533 tickets, porque o `mini` pega o primeiro número de seis dígitos e não identifica o produto. Na v1, o nome físico estava em `config.py`.

## Opções consideradas

1. Um nome lógico por feature, cada um com o seu mapeamento.
2. Nomes por nível de qualidade (ex.: `large` e `mini`) compartilhados entre features. Rejeitada: mudar o modelo de uma feature mudaria o de outra, e a extração herdaria um destino fraco que não pode usar.
3. Nome físico do modelo em variável de ambiente da aplicação. Rejeitada: a aplicação continuaria conhecendo o provider e teria de ser recriada a cada troca, contra o requisito.

## Decisão

A aplicação pede uma de quatro capacidades, cada nome escrito uma única vez em `app/helpdesk/main.py`. O gateway decide o modelo físico.

| Capacidade | Feature | Primário | Equivalente (outro provider) | Modelo fraco |
|---|---|---|---|---|
| `ticket-classification` | F1 | `gpt-fake-large` | `claude-fake-large` | `gpt-fake-mini` |
| `reply-suggestion` | F2 | `claude-fake-large` | `gpt-fake-large` | `claude-fake-mini` |
| `topics-report` | F3 | `claude-fake-large` | `gpt-fake-large` | `claude-fake-mini` |
| `order-extraction` | F4 | `gpt-fake-large` | `claude-fake-large` | nenhum |

Os primários são os que a v1 usava, para a refatoração não mudar o comportamento; os dois `large` são equivalentes. O modelo fraco fica no provider do primário. As três colunas estão em `gateway/config.yaml`; a tag `v2-decoupled` tinha só a do primário.

Quando e como passar de um destino a outro é a política de fallback, registrada no [ADR 0007](0007-politica-de-fallback-por-feature.md).

## Consequências

- Trocar o modelo de uma feature é editar a entrada dela em `gateway/config.yaml`, com o preço, e reiniciar só o gateway.
- A configuração cresce com os destinos, e o preço de cada um precisa acompanhar o modelo; um preço esquecido falseia o gasto.
- A aplicação não escolhe modelo por requisição: uma nova necessidade pede uma nova capacidade, na configuração e no código.
- Manter `claude-fake-large` como primário da F2 custa mais que `gpt-fake-large` para a mesma saída (ver [0001](0001-aceitar-openai-e-anthropic-com-teto-mensal.md)).
- Trocar por um modelo não equivalente muda o resultado sem que a aplicação perceba; a troca pede comparação de saídas antes.

## Evidência

Troca do modelo da classificação (a primeira entrada do arquivo), sem tocar no `app`. Em uso real, os dois preços da entrada também mudam.

```bash
docker inspect -f '{{.State.StartedAt}}' "$(docker compose ps -q app)"
sed -i '0,/openai\/gpt-fake-large/s//openai\/gpt-fake-mini/' gateway/config.yaml
docker compose restart gateway && docker compose up -d --wait
curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Quero trocar o pedido #605065"}'
curl -s "localhost:8090/admin/calls?last=1"
git checkout -- gateway/config.yaml
docker compose restart gateway && docker compose up -d --wait
docker inspect -f '{{.State.StartedAt}}' "$(docker compose ps -q app)"
```

Esperado: `gpt-fake-mini` no `/admin/calls`, e o mesmo `StartedAt` do contêiner `app` antes e depois.
