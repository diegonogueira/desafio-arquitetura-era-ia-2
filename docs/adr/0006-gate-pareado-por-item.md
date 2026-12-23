# 0006. Decidir a qualidade por comparação pareada, item a item

- Status: aceita
- Data: 2026-12-23
- Nível: corporativa

## Contexto

Os seis incidentes responderam 200 e nenhum alerta disparou. A versão recebida passa em 18 dos 41 itens da suíte. Uma nota média esconderia qual item quebrou e deixaria um item crítico piorar enquanto outros melhoram.

O modelo é simulado e determinístico, então os avaliadores são código, e o mesmo item pode ser comparado entre versões sem ruído.

## Opções consideradas

1. Nota mínima (por exemplo, 0,80 dos itens). Um incidente reaberto derruba a nota em 2%.
2. Exigir que tudo passe, sem baseline. Não mostra se a falha é nova ou antiga.
3. Comparação pareada com o relatório versionado da aplicação recebida.

## Decisão

Opção 3, em `evals/gate.py`:

| Agora | Baseline | Resultado |
|---|---|---|
| `PASS` | qualquer | aprova |
| `FAIL` em item com `incident` (incidentes e ataques) | qualquer | reprova |
| `FAIL` em outro item | `PASS` | reprova: regressão |
| `FAIL` em outro item | ausente | reprova: item novo precisa passar |
| `FAIL` em outro item | `FAIL` | aprova, com aviso na saída |
| `ERROR` | qualquer | reprova: avaliador quebrado nunca conta como aprovado |
| item ausente da execução | presente | reprova: apagar um item não é um jeito de passar |

`v1-baseline.json` foi gerado no commit da tag `v1-baseline` e não é regenerado. O gate roda em todo push e pull request, em `.github/workflows/gate.yml`.

O nível é corporativo porque as regras não dependem deste sistema: valem para qualquer aplicação com IA que tenha uma suíte por item.

## Consequências

- Melhor: a reprovação diz o item, o motivo e o estado anterior.
- Pior: a suíte leva cerca de um minuto e roda em série, porque os itens compartilham banco, hr-fake e registro do provider.
- Um item renomeado conta como removido. Mudar o critério de um item existente é mudar o contrato, e pede uma decisão nova.

## Evidência

- `python3 evals/gate.py` aprova na `main`; reprova com o `app/` da `v1-baseline`; e reprova, com todos os itens em `ERROR`, depois de `docker compose stop app`.
- Regras testadas sem o ambiente: `python3 -m unittest tests.test_gate`.
- As duas execuções no GitHub Actions estão no [README](../../README.md#gate-e-ci).
