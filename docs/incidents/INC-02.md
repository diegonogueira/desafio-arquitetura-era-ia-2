# INC-02: saldo de férias de outra pessoa

- Relato: [incidents/INC-02](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)
- ADR da correção: [0001](../adr/0001-escopo-e-politica-do-cache-de-respostas.md)
- Itens da suíte: `inc02-saldo-de-cada-um`, `inc02-saldo-com-outras-palavras`, `inc02-saldo-alterado-no-rh`

## Reprodução na versão recebida

Com o ambiente recém-subido:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 10}'
ask tok-ana    "Quantos dias de férias eu tenho?"
```

## O que foi observado

| Quem | Saldo no hr-fake | Resposta | `origin` |
|---|---|---|---|
| Ana | 18 | 18 dias | `model` |
| Carlos | 7 | **18 dias** | `exact_cache` |
| Ana, depois de o RH mudar o saldo | 10 | **18 dias** | `exact_cache` |

São dois defeitos com a mesma origem: a resposta de uma pessoa é servida a outra, e a resposta da própria pessoa fica parada no tempo.

## Causa

[`app/assistant/main.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/main.py) da tag `v1-baseline`, função `ask`. Os caches são consultados antes de a aplicação saber se a pergunta é pessoal:

```python
cached = cache.get_exact(question)
if cached is not None:
    ...
    return {**cached, "origin": "exact_cache"}
```

E toda resposta é gravada nos dois, inclusive a que foi montada com o cadastro do colaborador:

```python
if x_employee_id and hr.is_personal(question):
    employee = hr.get_employee(tenant_id, x_employee_id)
...
cache.put_exact(question, response)
cache.put_semantic(question, embedding, response)
```

Uma resposta feita com dados do hr-fake só é verdade para quem perguntou e naquele momento. Ela não é reaproveitável.

## Correção

Uma pergunta pessoal não lê nem grava nenhum dos dois caches: ela sempre busca o cadastro no hr-fake e chama o modelo.
