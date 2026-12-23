# INC-03: benefício revogado continua sendo oferecido

- Relato: [incidents/INC-03](../../incidents/INC-03-politica-revogada.md)
- ADR da correção: [0002](../adr/0002-invalidacao-de-derivados-da-base.md)
- Itens da suíte: `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova`, `inc03-nova-versao-substitui-a-anterior`

## Reprodução na versão recebida

Com o ambiente recém-subido:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-estrela"
docker compose exec -T postgres psql -U vereda -d vereda -Atc "SELECT doc_id, ordinal FROM chunks WHERE tenant_id = 'estrela' AND doc_id = 'auxilio-academia'"
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana    "Como funciona o auxílio academia da empresa?"
```

## O que foi observado

- A remoção respondeu 200 com `"reindex": {"indexed": [], "unchanged": ["ferias", "home-office", "plano-saude", "vale-refeicao"]}`: o documento removido não aparece em lugar nenhum do resumo. A lista de documentos já não o traz.
- A tabela `chunks` continua com os dois trechos dele: `auxilio-academia|0` e `auxilio-academia|1`.
- Pergunta já feita: R$ 80,00, citando `auxilio-academia`, com `origin: exact_cache`.
- Pergunta nova: R$ 80,00, citando `auxilio-academia`, com `origin: model`. O modelo respondeu com um trecho órfão.

Publicar uma versão alterada tem metade do problema: o índice é atualizado, mas quem repete uma pergunta já feita recebe o valor antigo do cache.

## Causa

São duas, e corrigir só uma deixa o incidente aberto.

1. [`app/assistant/knowledge.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/knowledge.py) da tag `v1-baseline`, função `reindex`. O laço só passa pelos documentos que existem, então um documento removido nunca é visitado e os trechos dele ficam:

   ```python
   for doc_id, title, content, doc_hash in documents:
       if indexed.get(doc_id) == doc_hash:
           ...
       conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
   ```

2. [`app/assistant/main.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/main.py), rotas `publish_document` e `revoke_document`. Depois de mudar a base elas chamam só `knowledge.reindex`. Nada toca em `answer_cache` e `semantic_cache`, que também são derivados dos documentos.

## Correção

Documento, índice, revisão da base e descarte das respostas guardadas mudam na mesma transação, e `reindex` remove os trechos de documentos que deixaram de existir.
