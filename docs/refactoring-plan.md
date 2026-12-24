# Plano de refatoração: da v1 acoplada à v2 atrás de um AI Gateway

## 1. Objetivo e limites

A `v2-decoupled` chama os modelos somente pelo AI Gateway, com nomes lógicos e uma chave do próprio gateway, sem as chaves dos providers. O comportamento externo não muda: mesmas rotas, mesmos modos de resposta, suíte `tests/characterization/` idêntica e verde. Um modelo `large` por capacidade.

Ficam fora desta etapa: retry, fallback, prazos, orçamento, limite de requisições, streaming e execução assíncrona.

## 2. Linha de base medida

`metrics/coupling.py` sobre a `v1-coupled` (`metrics/results/v1-coupled.csv`):

| Componente | Ca | Ce | I | A | D | Zona de dor |
|---|---|---|---|---|---|---|
| `classification` | 1 | 3 | 0,75 | 0,00 | 0,25 | não |
| `config` | 6 | 0 | 0,00 | 0,00 | 1,00 | sim |
| `extraction` | 1 | 3 | 0,75 | 0,00 | 0,25 | não |
| `llm` | 4 | 1 | 0,20 | 0,00 | 0,80 | sim |
| `main` | 0 | 5 | 1,00 | 0,00 | 0,00 | não |
| `report` | 1 | 4 | 0,80 | 0,00 | 0,20 | não |
| `schemas` | 5 | 0 | 0,00 | 0,00 | 1,00 | sim |
| `suggestion` | 1 | 3 | 0,75 | 0,00 | 0,25 | não |
| `tickets` | 1 | 1 | 0,50 | 0,00 | 0,50 | não |

Os dois problemas reais são `llm` (SDKs, URLs e formatos dos providers, usado pelas quatro features) e `config` (chaves e nomes físicos, usado por seis componentes). `schemas` é o contrato HTTP, sem dependências e sem decisão volátil.

## 3. Componentes-alvo e estratégia

| Componente | Papel | Estratégia |
|---|---|---|
| `ports` (novo) | Protocols que as features consomem: gerar texto e ler tickets por período | Aumentar A: só abstrações, muitos dependentes, nenhuma dependência |
| `adapters.gateway` (novo) | Único componente que chama o gateway, pelo SDK `openai`; implementa a porta do modelo | Inverter a dependência: o detalhe concreto depende da porta, e só `main` depende dele |
| `llm` | Deixa de existir | Inverter a dependência e reduzir Ca até zero |
| `config` | Deixa de existir | Reduzir Ca até zero: ambiente lido só em `main`, constantes de negócio na feature dona |
| `classification`, `suggestion`, `extraction`, `report` | Regra de cada feature | Compor: recebem a porta como parâmetro; não importam adaptador, SDK nem outra feature |
| `tickets` | Leitura do arquivo de tickets; implementa a porta de leitura | Inverter a dependência: `report` passa a conhecer só a porta |
| `main` | Ponto de composição: lê o ambiente, monta adaptadores e injeta nas features | Concentra o que é volátil e não tem dependentes |
| `schemas` | Tipos de entrada e saída | Sem mudança: única exceção, estável por natureza |

Os nomes lógicos são `ticket-classification`, `reply-suggestion`, `topics-report` e `order-extraction`, cada um escrito uma única vez na aplicação.

## 4. Critério de pronto

1. `python3 metrics/coupling.py app/helpdesk local --fail-on-pain --except schemas` sai com código 0.
2. `ports` com D = 0,00.
3. `adapters.gateway` e as quatro features fora da zona de dor, sem usar exceção.
4. Nenhuma feature importa `adapters.gateway`; só `main` importa. Nenhum outro componente usa SDK ou cliente HTTP.
5. Todo import entre componentes é usado de fato (porta implementada ou tipo consumido). Import criado só para mexer no número reprova.
6. `tests/architecture/`, `tests/gateway/` e `tests/characterization/` verdes, esta última sem alteração.

## 5. Piloto

O piloto é o componente `llm` (D = 0,80), o que concentra o acoplamento com o provider: SDKs, formatos e clientes das duas empresas, usados pelas quatro features. `config` tem D maior (1,00), mas só pode sair quando ninguém mais precisar das chaves e dos nomes físicos que ele guarda, ou seja, depois de `llm`. Ele é substituído pela porta em `ports` e pelo adaptador em `adapters.gateway`, e a classificação é a primeira feature a usar a inversão. A classificação foi escolhida porque é uma chamada curta, com saída de valores fixos que a suíte confere por inteiro. As outras três features continuam no caminho antigo até o piloto ser aceito.

Depois do piloto, as demais features migram uma de cada vez.

## 6. Aceite e rejeição

Cada passo entregue pelo agente só é aceito se os três filtros passarem:

| Filtro | Aceita | Rejeita |
|---|---|---|
| Suíte de caracterização | todos os casos verdes, sem alterar a suíte | qualquer falha: o erro é do código novo |
| Métrica | os componentes novos fora da zona de dor e nenhum componente existente piora para dentro dela | componente novo na zona, ou import sem uso para mexer no número |
| Revisão | diff restrito à unidade, sem escopo extra e sem nome físico ou chave de provider no que já migrou | o contrário |

Três tentativas sem passar param o trabalho e devolvem comando, saída e hipótese.

## 7. Piloto executado: porta e adaptador com a classificação

A classificação passou a receber um `TextModel` (porta em `ports`) montado em `main` a partir de `adapters.gateway`, com o nome lógico `ticket-classification`. As outras três features continuaram em `llm`, falando direto com os providers.

Suíte de caracterização: 23 casos verdes, sem alteração. Em `/admin/calls`, a classificação chegou a `openai` / `gpt-fake-large`.

| Componente | Antes: Ca, Ce, I, A, D | Depois: Ca, Ce, I, A, D |
|---|---|---|
| `adapters.gateway` | não existia | 1, 1, 0,50, 0,00, 0,50 |
| `classification` | 1, 3, 0,75, 0,00, 0,25 | 1, 2, 0,67, 0,00, 0,33 |
| `config` | 6, 0, 0,00, 0,00, 1,00 | 5, 0, 0,00, 0,00, 1,00 |
| `extraction` | 1, 3, 0,75, 0,00, 0,25 | 1, 3, 0,75, 0,00, 0,25 |
| `llm` | 4, 1, 0,20, 0,00, 0,80 | 3, 1, 0,25, 0,00, 0,75 |
| `main` | 0, 5, 1,00, 0,00, 0,00 | 0, 6, 1,00, 0,00, 0,00 |
| `ports` | não existia | 2, 0, 0,00, 1,00, 0,00 |
| `report` | 1, 4, 0,80, 0,00, 0,20 | 1, 4, 0,80, 0,00, 0,20 |
| `schemas` | 5, 0, 0,00, 0,00, 1,00 | 5, 0, 0,00, 0,00, 1,00 |
| `suggestion` | 1, 3, 0,75, 0,00, 0,25 | 1, 3, 0,75, 0,00, 0,25 |
| `tickets` | 1, 1, 0,50, 0,00, 0,50 | 1, 1, 0,50, 0,00, 0,50 |

Fora da suíte, com `openai` em `error_500`: a classificação (pelo gateway) fez 1 chamada ao provider e respondeu `500` em 0,05 s; a extração (caminho antigo) fez 3 chamadas e respondeu `500` em 1,50 s.

## 8. Revisão do plano depois do piloto

### 8.1. As três features restantes migram juntas, não uma de cada vez

O plano original previa migrar uma feature por vez depois do piloto. O número do piloto mostrou que isso não entrega nada intermediário: com um dos quatro consumidores migrado, `llm` só foi de D = 0,80 para 0,75 e `config` continuou em D = 1,00 (Ca de 6 para 5). Pela fórmula, com dois consumidores `llm` ainda estaria na zona (Ca 2, Ce 1, D = 0,67). Cada estado intermediário manteria dois caminhos até o modelo e as chaves dos providers no `app`, sem atender o requisito.

Mudança: o próximo passo migra `suggestion`, `report` e `extraction`, injeta o leitor de tickets e remove `llm`, `config`, o SDK `anthropic` e o `env_file` do `app` de uma vez. O aceite é sobre o estado final, pelos critérios da seção 4.

`config` também não zera só com as features: `tickets` depende dele pelo caminho do arquivo. Esse caminho passa a ser entregue por `main` na criação do leitor.

### 8.2. O adaptador fica no limite da zona de dor

`adapters.gateway` ficou com I = 0,50 e D = 0,50, fora da zona apenas porque I não é menor que 0,50. Um segundo componente que o importe leva I a 0,33 e D a 0,67. O mesmo vale para `tickets` no desenho final. Consequência: a regra "só `main` importa o adaptador" não é só organização, é o que mantém o número; e nenhum módulo auxiliar pode passar a importar o adaptador ou o leitor. O teste de arquitetura cobre isso. Os dois não entram como exceção.

### 8.3. A suíte não basta para aceitar a troca de caminho

A suíte passou, mas o piloto mudou o comportamento sob falha: de 3 tentativas (padrão do SDK) para 1. O adaptador usa `max_retries=0` e o gateway está com `num_retries: 0`, porque retry, fallback e prazos pertencem à etapa de resiliência, que define o número de tentativas em um único lugar. Até lá, a `v2-decoupled` faz uma tentativa por chamada. Além disso, os modelos `mini` e `large` dão saídas iguais na classificação e no relatório.

A conferência em `/admin/calls` de provider e modelo das quatro features já estava no critério de pronto (`tests/gateway/`), e o piloto confirmou que ela é necessária. O que faltava era contar tentativas: a diferença de 3 para 1 só apareceu porque foi observada à mão, sem teste que a cubra.

Mudança: a contagem de tentativas por destino em `/admin/calls` passa a ser critério de aceite da etapa de resiliência, com teste automatizado.

## 9. Resultado final da `v2-decoupled`

`metrics/results/v2-decoupled.csv` e `metrics/results/v2-decoupled.svg`:

| Componente | `v1-coupled`: D | `v2-decoupled`: Ca, Ce, I, A, D | Zona de dor |
|---|---|---|---|
| `adapters.gateway` | não existia | 1, 1, 0,50, 0,00, 0,50 | não |
| `classification` | 0,25 | 1, 2, 0,67, 0,00, 0,33 | não |
| `config` | 1,00 | removido | |
| `extraction` | 0,25 | 1, 2, 0,67, 0,00, 0,33 | não |
| `llm` | 0,80 | removido | |
| `main` | 0,00 | 0, 7, 1,00, 0,00, 0,00 | não |
| `ports` | não existia | 6, 0, 0,00, 1,00, 0,00 | não |
| `report` | 0,20 | 1, 2, 0,67, 0,00, 0,33 | não |
| `schemas` | 1,00 | 5, 0, 0,00, 0,00, 1,00 | sim, exceção declarada |
| `suggestion` | 0,25 | 1, 2, 0,67, 0,00, 0,33 | não |
| `tickets` | 0,50 | 1, 1, 0,50, 0,00, 0,50 | não |

O D das features subiu um pouco (de 0,20 ou 0,25 para 0,33): elas dependem de menos componentes, o que baixa o I, sem ganhar abstrações próprias. Continuam fora da zona de dor.

O script de métrica recebeu um ajuste de arredondamento (o do `round()` do Python) enquanto esta etapa estava em andamento. A linha de base, o piloto (seção 7) e o resultado final foram medidos de novo com o script atualizado, sem nenhuma mudança nos números.

Os seis critérios da seção 4 foram atendidos. O comportamento sob falha descrito em 8.3 continua valendo, assim como o `504` do relatório do mês pela borda, que esta etapa não se propõe a resolver.

## 10. Handoff para o agente de IA

A refatoração foi feita por um agente de IA, a partir de um despacho escrito.

**O que o agente recebeu.** O objetivo (aplicação atrás do gateway, comportamento externo idêntico), os requisitos 3, 4 e 5 do enunciado e suas restrições, este desenho (porta em `ports`, adaptador em `adapters.gateway`, composição em `main`, os quatro nomes lógicos, SDK `openai` 3.19.0 sem retry, `pydantic` 2.14.4), a ordem dos passos com um commit para cada um e as proibições: não alterar a suíte de caracterização, `provider-fake/`, `edge/`, `data/`, a métrica nem a medição da v1. Também avisos das etapas anteriores: o script não conta nome reexportado por `__init__.py`, e a suíte não distingue `mini` de `large` na classificação e no relatório.

**Rodadas e aceite.**

| Rodada | Entrega | O que os testes e a métrica disseram |
|---|---|---|
| 1 | Plano com a linha de base | Medição refeita sobre o código recebido, igual ao CSV da v1 |
| 2 | Testes de arquitetura e do gateway, antes do código | 15 falhas e 6 aprovações. As aprovações fixam o que já valia: roteamento das quatro features, `__init__.py` vazios e nenhuma feature importando outra ou um adaptador |
| 3 | Gateway mínimo | Capacidades, chave obrigatória e Postgres sem porta: aprovados, inclusive depois de reiniciar o gateway. Os dois testes sobre o ambiente do `app` seguiram falhando, como esperado |
| 4 | Piloto na classificação | Suíte verde. Métrica ainda reprovando `llm` e `config` |
| 5 | Revisão do plano | Seção 8 |
| 6 | Demais features, remoção de `llm` e `config` | Suíte, arquitetura e gateway verdes; só `schemas` na zona de dor |

**O que foi rejeitado e corrigido.** Nenhuma entrega de código foi reprovada pela suíte de caracterização. O que o número rejeitou foi a ordem do plano original (migrar uma feature por vez), corrigida na seção 8.1; a conferência em `/admin/calls` mostrou uma mudança de tentativas que a suíte não vê (seção 8.3).
