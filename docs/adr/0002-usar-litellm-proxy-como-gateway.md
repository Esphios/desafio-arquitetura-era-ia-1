# 0002. Usar o LiteLLM Proxy como único caminho da aplicação até os providers

- Status: aceita
- Data: 2026-12-24
- Nível: solução

## Contexto

Na `v1-coupled`, a aplicação dependia do que há de mais volátil: SDKs, formatos, chaves e nomes físicos de dois providers. A medição (`metrics/results/v1-coupled.csv`) mostra `llm` com D = 0,80 e `config` com D = 1,00, ambos na zona de dor. No diagnóstico (README), trocar um modelo exigiu reconstruir a aplicação (cerca de 23 s), e cada SDK fazia 3 tentativas com até 600 s de leitura, contra 30 s de paciência da borda.

O requisito pede um gateway self-hosted no compose, com nomes lógicos, credenciais fora da aplicação, troca de modelo por configuração, orçamento, limite de requisições, timeout, retry e fallback.

## Opções consideradas

1. LiteLLM Proxy como serviço `gateway`, entre a aplicação e os providers.
2. Biblioteca de abstração ou adaptador próprio dentro de `app/`. Rejeitada: as chaves continuam na aplicação e trocar o modelo continua exigindo recriá-la.
3. Gateway escrito por nós como serviço separado. Rejeitada: seria reimplementar chaves virtuais, orçamento, limite, retry e fallback, que não são o negócio do helpdesk.
4. Outro gateway self-hosted. Não avaliado em prova de conceito: exigiria repetir as medições, sem requisito que o LiteLLM tenha deixado de atender. Gateways SaaS estão fora por restrição do desafio.

## Decisão

LiteLLM Proxy, na imagem fixada `ghcr.io/berriai/litellm:v1.102.1`, com a configuração versionada em `gateway/`. A posição é `edge` -> `app` -> `gateway` -> providers: a aplicação fala só Chat Completions com o gateway, usando uma chave dele, e não conhece o formato nem a credencial de nenhum provider. O gateway traduz para o formato de cada um.

Antes da escolha, uma prova de conceito descartável contra o provider simulado (24/12/2026) mediu, nessa versão: troca de modelo reiniciando só o gateway (saudável em 15,77 s) e subida sem acesso à internet (saudável em 25,62 s).

## Consequências

Melhora: provider, modelo e credencial mudam sem tocar na aplicação, e há um só lugar para governar custo e falhas.

Piora e passa a ser operado:

- O gateway é ponto único de falha: parado, nenhuma feature alcança modelo algum.
- Há mais um salto de rede e um banco para operar (ver [0004](0004-adicionar-postgres-para-governanca.md)).
- Os preços dos modelos simulados precisam ser declarados por nós; sem isso o custo é zero e nenhum orçamento estoura.

Limitações medidas, cobertas pela aplicação e pela configuração:

- Timeout sai como `408` e erro de provider como `500`; a aplicação precisa converter para o seu contrato.
- Não há prazo total por requisição: só por tentativa. O teto total é da aplicação.
- `stream_timeout` vale para cada leitura do stream, não só até o primeiro trecho.
- Há rotas pass-through (ex.: `/anthropic/v1/messages`) que a chave virtual alcança se não forem restringidas, e o proxy aceita credencial mandada pelo cliente no corpo. As duas coisas são fechadas em [0008](0008-governar-o-gateway-com-tres-chaves-virtuais.md): as chaves virtuais alcançam só três rotas, e um hook recusa a credencial do cliente.
- O orçamento é contabilizado de forma assíncrona: o proxy reserva o custo máximo antes da chamada e grava o gasto depois dela. Perto do limite, a recusa pode vir antes da hora.

## Evidência

```bash
curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Quero trocar o pedido #605065"}'
curl -s "localhost:8090/admin/calls?last=5"
docker compose exec app env | grep -E "GATEWAY|FAKE"
```

Esperado: uma chamada `openai` / `gpt-fake-large`; no ambiente do `app`, só `GATEWAY_URL` e `GATEWAY_APP_KEY`. Com `docker compose stop gateway`, a mesma requisição recebe `503` e `/admin/calls` não cresce; religue com `docker compose up -d --wait`.
