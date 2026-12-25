# 0004. Adicionar o Postgres para sustentar chaves virtuais e orçamento

- Status: aceita
- Data: 2026-12-24
- Nível: solução

## Contexto

O requisito de governança pede ao menos uma chave com orçamento e uma com limite de requisições, com recusa antes de chegar ao provider, e a aplicação usando uma chave do próprio gateway. O restante do requisito pede que isso suba sem passo manual.

Orçamento só faz sentido se o gasto acumulado sobreviver a um reinício do gateway, e a troca de modelo exige justamente reiniciá-lo. Chaves, limites e gasto são, portanto, estado que precisa estar fora do processo. No LiteLLM Proxy, o caminho provado para chaves virtuais e orçamento usa Postgres. Cada serviço além de `app` e `gateway` precisa ser justificado por um requisito: este é o caso.

## Opções consideradas

1. Serviço `postgres` no compose, usado só pelo gateway, com volume próprio.
2. Gateway sem banco, só com a chave mestra. Rejeitada: a aplicação passaria a usar a credencial de administração e não haveria orçamento nem limite por chave.
3. Orçamento e limite implementados na aplicação. Rejeitada: a aplicação governaria a si mesma, e quem chamasse o gateway por fora dela não teria limite; o requisito pede a recusa no gateway.
4. Outro armazenamento para o LiteLLM. Não testado; não há ganho que justifique sair do caminho provado.

## Decisão

Um Postgres (`postgres:17-alpine`), sem porta publicada, acessível só pela rede do compose. O próprio entrypoint do gateway cria as chaves (`gateway/bootstrap.py`), sem serviço extra, e o healthcheck só passa com elas criadas.

Na prova de conceito (24/12/2026), o gateway ficou saudável em 25,57 s com banco vazio e em 23,74 s após `down` e `up` mantendo o volume.

## Consequências

- Chaves e gasto persistem entre reinícios.
- Mais um serviço, uma senha e um volume para operar, com backup e atualização de versão se isto for além do ambiente local.
- O gateway só sobe depois do banco, o que alonga a subida.
- O gasto chega ao banco cerca de 2 s depois da resposta. Quem lê ou zera o gasto precisa considerar esse atraso: um `spend: 0` enviado antes da gravação é desfeito por ela.
- Remover o volume (`docker compose down -v`) zera o gasto acumulado: quem opera o ambiente pode zerar o teto.
- Trocar o valor de uma chave no `.env` mantendo o volume revoga a antiga e cria a nova na subida, e o gasto da chave trocada recomeça do zero.
- As chaves, os valores e as rotas permitidas são decididos em [0008](0008-governar-o-gateway-com-tres-chaves-virtuais.md).

## Evidência

A chave sobrevive ao reinício do gateway:

```bash
docker compose ps postgres
docker compose restart gateway && docker compose up -d --wait
curl -s "localhost:4000/key/info?key=sk-fake-application-0001" \
  -H "Authorization: Bearer sk-fake-master-0001"
curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Quero trocar o pedido #605065"}'
curl -s "localhost:8090/admin/calls?last=1"
```

Esperado: os dados da chave `application` vindos do banco e uma chamada com status `200`.
