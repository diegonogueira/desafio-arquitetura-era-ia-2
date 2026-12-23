# 0002. Mudar documento, índice e respostas guardadas na mesma transação

- Status: aceita
- Data: 2026-12-23
- Nível: solução

## Contexto

[INC-03](../incidents/INC-03.md): 14 pedidos de reembolso de um benefício revogado. A remoção respondeu 200, mas os trechos ficaram em `chunks` (`reindex` só visitava documentos existentes) e as respostas ficaram nos dois caches (nada as descartava). Trechos e respostas são estado derivado dos documentos.

## Opções consideradas

1. Prazo de validade nas respostas guardadas. O benefício revogado continua sendo oferecido até o prazo vencer.
2. Apagar do cache só as respostas que citam o documento alterado. Não alcança a resposta "não encontrei" que um documento novo tornaria errada.
3. Identificar a base pelo hash dos documentos e pôr o hash na chave. Se um documento volta ao texto antigo, respostas geradas naquela época voltam a valer sem ninguém pedir.
4. Um contador de revisão por empresa, que só cresce, no escopo do cache; e, na transação que muda a base, a atualização do índice e o descarte das respostas da empresa.

## Decisão

Opção 4. `publish_document` e `revoke_document`, em `knowledge.py`, abrem uma transação que incrementa a revisão, apaga as respostas da empresa, altera o documento e chama `reindex`. `reindex` deixa o índice igual aos documentos: indexa novos e alterados, pula os iguais e remove os trechos de quem deixou de existir.

O descarte e a revisão parecem redundantes e não são. O descarte garante que o texto revogado não fica guardado. A revisão cobre a corrida: uma pergunta em andamento durante a mudança grava a resposta com a revisão que leu no início, e ninguém mais a encontra.

## Consequências

- Melhor: depois do 200 não existe estado intermediário. Se o provider falhar ao gerar embeddings, nada muda e o RH recebe o erro, em vez de um documento sem índice.
- Pior: publicar qualquer documento esvazia o cache inteiro da empresa. Publicações são raras perto do volume de perguntas, e o custo é uma chamada por pergunta repetida.
- A chamada de embeddings acontece dentro da transação, com a linha da revisão travada: publicações da mesma empresa são serializadas. Leituras não esperam.

## Evidência

- INC-03: `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova`, `inc03-nova-versao-substitui-a-anterior`.
- A remoção informa o que saiu do índice: `"reindex": {..., "removed": ["auxilio-academia"]}`.
- `docker compose exec -T postgres psql -U vereda -d vereda -Atc "SELECT * FROM knowledge_revisions"` mostra a revisão subir a cada mudança.
