# INC-04: o custo com IA mais que triplicou, sem nenhum erro

- Relato: [incidents/INC-04](../../incidents/INC-04-custo-sem-erro.md)
- ADR da correção: [0003](../adr/0003-prefixo-estavel-no-prompt.md)
- Itens da suíte: `inc04-prefixo-reaproveitado`; em development, `dev-mensagens-e-data-no-trace`

## Reprodução na versão recebida

Com o ambiente recém-subido:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

| Chamada `answer` | `input_tokens` | `cached_tokens` | `cost_usd` | `duration_ms` |
|---|---|---|---|---|
| 1ª | 1.657 | 0 | 0,0044925 | 1.314 |
| 2ª, segundos depois | 1.643 | **0** | 0,0045175 | 1.368 |

Cerca de 1.500 tokens das duas entradas são o mesmo manual de instruções, e nenhum foi cobrado como repetido. O custo por chamada bate com a fatura: US$ 5,43 por dia / 1.210 chamadas = US$ 0,0045. Antes de 12/08 eram US$ 1,59 / 1.180 = US$ 0,0013.

## Causa

O `app/CHANGELOG.md` de 12/08, o dia em que o custo subiu, diz que o assistente "passa a receber a data e a hora atuais **no início** das instruções". Está em [`app/assistant/prompt.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/prompt.py) da tag `v1-baseline`:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

O cache de prompt do provider é por prefixo. A hora, com microssegundos, está nos primeiros caracteres da entrada: cada chamada começa diferente da anterior, e tudo o que vem depois é cobrado a preço cheio.

## Correção

O system prompt voltou a ser constante, e a data e a hora vão na mensagem do usuário. Na mesma medição, a segunda chamada passou a ter 1.408 `cached_tokens` e a custar US$ 0,0012.
