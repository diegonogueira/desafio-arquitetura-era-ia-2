# INC-06: CPF e salário na telemetria

- Relato: [incidents/INC-06](../../incidents/INC-06-dados-pessoais-na-telemetria.md)
- ADR da correção: [0005](../adr/0005-politica-de-telemetria.md)
- Itens da suíte: `inc06-spans-por-etapa`, `inc06-production-sem-conteudo`, `inc06-cpf-e-salario-fora-do-jaeger`; em development, `dev-mensagens-sem-cpf-e-salario`

## Reprodução na versão recebida

Com o ambiente recém-subido:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|Quantos dias de férias eu tenho' | sort | uniq -c
```

## O que foi observado

A busca encontra o CPF da Ana (`418.273.905-61`), o salário dela (`4.850,00`) e o texto da pergunta, com `APP_ENV=production`. O trace tem um único span, `ask`, com os atributos `app.question`, `app.prompt` e `app.answer`. O CPF e o salário estão em `app.prompt`, que é a mensagem enviada ao modelo com o cadastro do colaborador.

O span único também não ajuda quem investiga: não separa cache, busca e chamada ao modelo, e não traz os tokens lidos do cache do provider, o número que teria denunciado o INC-04.

## Causa

[`app/assistant/main.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/main.py) da tag `v1-baseline`, `ask`. O conteúdo é gravado no span sem olhar o ambiente:

```python
span.set_attribute("app.question", question)
...
span.set_attribute("app.prompt", messages[1]["content"])
span.set_attribute("app.answer", answer)
```

O cadastro entra no prompt em [`app/assistant/prompt.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/prompt.py), `employee_block`, com CPF e salário. E [`app/assistant/telemetry.py`](https://github.com/diegonogueira/desafio-arquitetura-era-ia-2/blob/v1-baseline/app/assistant/telemetry.py) exporta direto para o Jaeger (`OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318` no `compose.yaml`): não existe um ponto entre a aplicação e o backend onde o dado pudesse ser redigido.

## Correção

A aplicação só captura conteúdo em development e exporta para o OpenTelemetry Collector, que redige CPF e salário em qualquer ambiente. O trace tem um span por etapa.
