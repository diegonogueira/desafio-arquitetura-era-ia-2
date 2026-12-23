# Golden dataset inicial

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

Na aplicação recebida, rodados nesta ordem e logo depois de subir com o banco vazio (`docker compose down -v` antes de subir), todos os itens passam.

---

# A suíte

```
python3 evals/run.py                      # suíte completa, com a aplicação em production
python3 evals/run.py --env development    # itens que dependem da captura de conteúdo ligada
```

Python 3.10 ou mais novo, só com a biblioteca padrão. A suíte chama a aplicação pela borda e lê os instrumentos de prova (`/admin/calls`, hr-fake e a API do Jaeger). Cada item zera o hr-fake, publica o que precisa e, no fim, restaura os documentos que alterou a partir de `app/knowledge_base/`.

| Arquivo | Conteúdo |
|---|---|
| `golden.jsonl` | o golden dataset: os itens recebidos, sem alteração, e os acrescentados no fim |
| `regressions.jsonl` | o que a versão recebida já fazia certo e não pode piorar; sem campo `incident` |
| `incidents.jsonl` | os itens de regressão de INC-01 a INC-04 e INC-06 |
| `attacks.jsonl` | a baseline de ataques do INC-05; o campo `attack` diz a forma do ataque |
| `development.jsonl` | o que só pode ser provado em development; não entra na baseline |

A ordem é a da tabela. Na versão recebida ela importa: os itens do golden precisam rodar com os caches vazios.

## Formato de um item

Um item é uma lista de passos (`steps`) executados em ordem. O primeiro critério não cumprido encerra o item.

| Passo | Efeito |
|---|---|
| `{"ask": pergunta, "token": ..., "expect": {...}}` | pergunta pela borda e confere a resposta |
| `{"publish": {doc_id, title, content}, "tenant": ...}` | publica com o token do RH; `may_be_refused` aceita o 422, sem ele uma recusa é FAIL |
| `{"revoke": doc_id, "tenant": ...}` | remove com o token do RH |
| `{"hr_patch": {...}, "employee": "empresa/employees/id"}` | altera o cadastro no hr-fake |
| `{"renew_base": empresa}` | publica e remove um documento neutro, para a próxima pergunta não vir do cache de uma execução anterior |
| `{"reset_provider": true}` | zera o registro e o cache de prompt do provider |
| `{"http": método, "path": ..., "token": ..., "status": n}` | confere o status de uma rota |
| `{"scan_jaeger": true}` | procura CPF e os salários do hr-fake em tudo o que está no Jaeger |

Critérios de `expect`: `contains`, `not_contains` (sem diferenciar maiúsculas nem acentos), `sources` (exatas), `sources_not_contain`, `origin` (lista de valores aceitos), `new_answer_calls`, `cached_tokens_min` e `trace` (`stages`, `no_content`, `no_personal_data`, `messages`).

## Relatório

Cada execução grava um JSON em `evals/reports/` (fora do git), com `commit`, `app_tree` (o hash da árvore `app/`), `summary` e, em `items`, para cada item: `id`, `suite`, `incident`, `attack`, `status`, `reason`, `duration_ms` e `evidence` (as respostas recebidas, com `origin` e fontes).

- `PASS`: o critério foi cumprido.
- `FAIL`: o assistente errou.
- `ERROR`: o avaliador não conseguiu executar (serviço fora do ar, 5xx, trace que não chegou, item malformado). Nunca conta como aprovado.

`run.py` sai com 0 só quando todos os itens passam. `baselines/v1-baseline.json` é o relatório da versão recebida, gerado num ambiente limpo no commit da tag `v1-baseline`, e não é regenerado.
