# 0005. Declarar `schemas` como única exceção na zona de dor

- Status: aceita
- Data: 2026-12-24
- Nível: software

## Contexto

A régua é fixa: por módulo, I = Ce / (Ce + Ca), A = classes abstratas / classes, D = |A + I - 1|. Zona de dor é A < 0,5, I < 0,5 e D >= 0,5. Medidas com `metrics/coupling.py`:

| Componente | `v1-coupled`: D | `v2-decoupled`: Ca, Ce, I, A, D |
|---|---|---|
| `llm` | 0,80 | removido |
| `config` | 1,00 | removido |
| `schemas` | 1,00 | 5, 0, 0,00, 0,00, 1,00 |
| `ports` | não existia | 6, 0, 0,00, 1,00, 0,00 |
| `adapters.gateway` | não existia | 1, 1, 0,50, 0,00, 0,50 |
| `tickets` | 0,50 | 1, 1, 0,50, 0,00, 0,50 |
| `classification`, `suggestion`, `extraction`, `report` | 0,20 a 0,25 | 1, 2, 0,67, 0,00, 0,33 |

A fórmula não distingue um módulo concreto que muda o tempo todo de um que quase nunca muda.

Na `main`, depois dos fluxos (`metrics/results/main.csv`):

| Componente | Ca | Ce | I | A | D |
|---|---|---|---|---|---|
| `schemas` | 7 | 0 | 0,00 | 0,00 | 1,00 |
| `ports` | 8 | 1 | 0,11 | 0,80 | 0,09 |
| `jobs` (novo, as tarefas da F3) | 1 | 2 | 0,67 | 0,00 | 0,33 |
| `adapters.gateway`, `tickets` | 1 | 1 | 0,50 | 0,00 | 0,50 |
| `classification`, `suggestion`, `extraction`, `report` | 1 | 2 | 0,67 | 0,00 | 0,33 |
| `main` | 0 | 9 | 1,00 | 0,00 | 0,00 |

`schemas` continua o único na zona de dor. Além dos tipos do contrato HTTP, ele guarda o da tarefa de relatório.

## Opções consideradas

1. Declarar `schemas` estável por natureza e exigir que todo o resto fique fora da zona.
2. Tornar os tipos de `schemas` abstratos (`Protocol` ou `ABC`). Rejeitada: tipos de dados não têm implementações alternativas; seria abstração só para o número.
3. Dar a `schemas` um import para elevar o I. Rejeitada: é desenhar em função da fórmula.
4. Distribuir os tipos pelas features. Rejeitada: `TicketInput` é usado por três delas; ficaria duplicado ou criaria outro módulo concreto compartilhado, com o mesmo problema.

## Decisão

`schemas` é a única exceção. Ele só define os tipos de dados do contrato HTTP e da tarefa de relatório, sem dependências e sem decisão volátil: os campos das quatro features são fixados pelo negócio. A dor que a métrica aponta (muitos dependentes em algo concreto) só se manifesta se o contrato mudar, e aí os dependentes precisam mesmo mudar. Se `schemas` passar a conter regra, configuração ou nome de provider, a exceção cai.

`adapters.gateway` e as features **não** são exceção: o adaptador carrega o detalhe volátil (SDK e gateway) e as features, a regra de negócio. O enunciado também os exclui.

O adaptador está no limite: I = 0,50 o deixa fora apenas porque a zona exige I < 0,5. Um segundo componente que o importe leva I a 0,33 e D a 0,67. A regra que protege o número, e a inversão de dependência, é: **só `main` importa `adapters.gateway`**. O mesmo limite vale para `tickets`: nenhum módulo auxiliar pode passar a importá-lo.

## Consequências

O que melhorou além do número:

- As features recebem a porta como parâmetro e não sabem que existe SDK, gateway ou provider; dá para exercitá-las com uma implementação de teste.
- Um único componente conhece o SDK; o `anthropic` saiu das dependências.
- O ambiente é lido só em `main`, que concentra o volátil e não tem dependentes.
- `report` conhece a porta de leitura, não o arquivo de tickets.

O que piora ou exige vigilância:

- O D das features subiu de 0,20 ou 0,25 para 0,33: dependem de menos componentes e não ganharam abstrações próprias.
- `adapters.gateway` e `tickets` não têm margem: um import a mais os derruba.
- `ports` precisa continuar abstrato: uma classe concreta ali baixa o A.
- A exceção é um julgamento e precisa ser revista quando `schemas` mudar.

## Evidência

Medição e regras de estrutura (Python 3.12, sem provider; dependências de teste em `tests/requirements.txt`):

```bash
python3 metrics/coupling.py app/helpdesk local --out-dir /tmp/metrica --fail-on-pain --except schemas
pytest tests/architecture -q
```

Esperado: saída 0, com `schemas` como único componente na zona de dor, e testes verdes (entre eles, que só `main` importa o adaptador).
