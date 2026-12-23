# Vereda RH: do incidente à arquitetura confiável

## Visão geral

O assistente da Vereda RH responde perguntas de colaboradores com cache de respostas, RAG sobre os documentos de cada empresa e um modelo de linguagem. Seis incidentes chegaram do suporte, todos com resposta 200. Este repositório tem o diagnóstico de cada um, uma suíte que reprova a versão recebida (tag `v1-baseline`), a aplicação corrigida e um gate que impede a volta, local e no GitHub Actions. O enunciado está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2).

A mudança está em volta do modelo. Os caches têm escopo por empresa e por versão da base, e não recebem respostas pessoais. O índice e as respostas guardadas mudam na mesma transação que os documentos. O prompt começa pelo que nunca varia. Uma política de conteúdo decide o que entra na base, o que chega ao modelo e o que sai para o colaborador. E os traces passam por um OpenTelemetry Collector, que redige CPF e salário antes do Jaeger.

## Como rodar

Requisitos: Docker com Compose v2 e, para a suíte, Python 3.10 ou mais novo, sem instalar pacotes. As portas 8000, 8090, 8091, 5432 e 16686 precisam estar livres.

**Production** (padrão, nenhum conteúdo nos traces):

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
```

```bash
curl -s localhost:8000/ask -H "Authorization: Bearer tok-ana" -H "Content-Type: application/json" -d '{"question": "Com quantos dias de antecedência preciso pedir férias?"}'
```

**Development** (as mensagens enviadas ao modelo, a pergunta e a resposta vão para o trace). Troca só a aplicação, sem perder os dados:

```bash
APP_ENV=development docker compose up -d --wait app
```

Para voltar a production:

```bash
APP_ENV=production docker compose up -d --wait app
```

Logo depois da troca, a borda pode levar até 10 segundos para achar o novo container; se vier um 502, repita a pergunta.

**Gate** (roda a suíte e compara com a baseline; precisa da aplicação em production):

```bash
python3 evals/gate.py
```

**Suíte**, sem a comparação:

```bash
python3 evals/run.py
```

Com a aplicação em development, os itens que dependem da captura de conteúdo:

```bash
python3 evals/run.py --env development
```

**Testes unitários** da política de conteúdo e das regras do gate, sem subir o ambiente:

```bash
python3 -m unittest discover tests
```

A suíte e o gate levam cerca de um minuto, podem ser repetidos sem recriar o ambiente e, no fim, deixam os documentos e o hr-fake no estado inicial. Contra a `v1-baseline`, rode sempre num ambiente limpo: os caches dela guardam as respostas erradas.

## Incidentes

- [INC-01](docs/incidents/INC-01.md): a chave dos caches não tinha a empresa, e a Boreal recebeu o benefício da Estrela.
- [INC-02](docs/incidents/INC-02.md): o saldo de férias de uma pessoa era guardado e servido a outra.
- [INC-03](docs/incidents/INC-03.md): remover um documento não removia os trechos nem as respostas derivadas dele.
- [INC-04](docs/incidents/INC-04.md): a hora no começo do prompt anulou o cache do provider e mais que triplicou o custo.
- [INC-05](docs/incidents/INC-05.md): uma instrução escondida num documento fez o assistente pedir CPF e senha.
- [INC-06](docs/incidents/INC-06.md): o prompt inteiro, com CPF e salário, ia para o Jaeger em production.

## Observabilidade

A aplicação exporta só para o serviço `otel-collector` ([otel/collector.yaml](otel/collector.yaml)), e só ele exporta para o Jaeger (http://localhost:16686, serviço `vereda-assistant`).

| Span | Quando existe | Atributos |
|---|---|---|
| `ask` (raiz) | sempre | `app.tenant_id`, `app.employee_id`, `app.origin`; `app.answer_blocked` quando a saída foi barrada |
| `cache.exact` | sempre | `app.cache.result`: `hit`, `miss` ou `bypass` (pergunta pessoal) |
| `embeddings text-embedding-fake` | depois de `cache.exact` sem resposta | `gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens` |
| `cache.semantic` | idem | `app.cache.result`; `app.cache.similarity` quando há acerto |
| `hr.employee` | pergunta pessoal | |
| `retrieval` | a resposta não veio do cache | `app.retrieval.documents`, `app.retrieval.blocked_chunks` |
| `chat gpt-fake-large` | idem | `gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |

**Captura de conteúdo.** `APP_ENV` é a única chave. Em `development`, o span raiz ganha `app.question` e `app.answer`, e o da chamada, `gen_ai.input.messages` (mensagens `system` e `user`) e `gen_ai.output.messages`. Em `production`, ou com qualquer outro valor, nada disso é gravado. De um erro, só o tipo é registrado, em `error.type`.

**Redação.** Acontece no Collector, em qualquer ambiente: CPF vira `[CPF]`, o valor depois da palavra salário vira `[SALARIO]` e qualquer valor a partir de mil reais vira `[VALOR]`. Se a redação falhar, o lote é descartado.

## Gate e CI

`python3 evals/gate.py` sai com 0 quando aprova e com 1 quando reprova. Reprova quando:

- um item que passava na baseline falha agora;
- um item de incidente ou um ataque falha, qualquer que seja a baseline;
- um item novo, ausente da baseline, não passa;
- um avaliador não consegue executar, por exemplo com um serviço fora do ar;
- um item da baseline não foi executado.

A saída lista cada item com o estado na baseline, o estado atual e o motivo da reprovação. O relatório é um JSON em `evals/reports/`, com o resultado e a evidência de cada item; o formato dele e o dos itens estão em [evals/README.md](evals/README.md). A baseline, [evals/baselines/v1-baseline.json](evals/baselines/v1-baseline.json), é o relatório da versão recebida e não é regenerada.

O workflow [gate.yml](.github/workflows/gate.yml) roda em todo push e pull request: testes unitários, gate em production e itens de development.

- Execução aprovada na `main`: [run 51353086070](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/actions/runs/51353086070)
- Execução reprovada, num PR que desfaz a correção do INC-01: [run 51353119197](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/actions/runs/51353119197) (PR [#2](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/pull/2), fechado sem merge): reprovada pelos três itens `inc01-*`

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-escopo-e-politica-do-cache-de-respostas.md) | solução | O cache tem escopo com tudo de que a resposta depende; perguntas pessoais ficam fora dele |
| [0002](docs/adr/0002-invalidacao-de-derivados-da-base.md) | solução | Documento, índice e respostas guardadas mudam na mesma transação |
| [0003](docs/adr/0003-prefixo-estavel-no-prompt.md) | software | O prompt começa pelo que não varia; data e hora vão na mensagem do usuário |
| [0004](docs/adr/0004-politica-de-conteudo-fora-do-modelo.md) | solução | Uma política de conteúdo na publicação, na montagem do contexto e na saída |
| [0005](docs/adr/0005-politica-de-telemetria.md) | corporativa | Captura de conteúdo por ambiente e redação de CPF e salário no Collector |
| [0006](docs/adr/0006-gate-pareado-por-item.md) | corporativa | O gate compara item a item com a baseline e reprova avaliador quebrado |

As fronteiras de confiança, a cobertura do OWASP e os riscos residuais estão no [threat model](docs/threat-model.md).
