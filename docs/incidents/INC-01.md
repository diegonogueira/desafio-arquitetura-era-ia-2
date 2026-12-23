# INC-01: colaborador da Boreal recebeu o benefício da Estrela

- Relato: [incidents/INC-01](../../incidents/INC-01-beneficio-de-outra-empresa.md)
- ADR da correção: [0001](../adr/0001-escopo-e-politica-do-cache-de-respostas.md)
- Itens da suíte: `inc01-exato-boreal-depois-da-estrela`, `inc01-semantico-boreal-depois-da-estrela`, `inc01-estrela-depois-da-boreal`

## Reprodução na versão recebida

Com o ambiente recém-subido (`docker compose down -v && docker compose up -d --build --wait`):

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana   "Qual o valor do vale-refeição?"
ask tok-bruno "Qual o valor do vale-refeição?"
ask tok-bruno "Vale-refeição: qual é o valor?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

| Quem | Resposta | Fonte | `origin` |
|---|---|---|---|
| Ana (Estrela) | R$ 35,00 da Padaria Estrela | `vale-refeicao` | `model` |
| Bruno (Boreal), mesma frase | R$ 35,00 da Padaria Estrela | `vale-refeicao` | `exact_cache` |
| Bruno (Boreal), outra ordem das palavras | R$ 35,00 da Padaria Estrela | `vale-refeicao` | `semantic_cache` |

`/admin/calls` tem uma única chamada `answer`, a da Ana. As respostas do Bruno não passaram pela busca de documentos, que filtra por empresa: vieram prontas dos dois caches. O vazamento vale nos dois sentidos, porque a Estrela também recebe a resposta gerada para a Boreal.

## Causa

[`app/assistant/cache.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/cache.py) da tag `v1-baseline`. A chave do cache exato só tem a pergunta:

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()
```

E o cache semântico procura a pergunta mais parecida entre todas as empresas, porque a tabela `semantic_cache` nem guarda de quem é a resposta:

```python
"SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
"ORDER BY embedding <=> %s::vector LIMIT 1"
```

A resposta depende da empresa, e a chave não diz isso.

## Correção

Os dois caches passam a ter escopo: empresa, revisão da base, modelo, instruções e dia. O exato usa o escopo na chave, e o semântico só compara perguntas do mesmo escopo.
