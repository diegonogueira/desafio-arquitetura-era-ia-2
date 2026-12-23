# 0005. Capturar conteúdo por ambiente e redigir dado pessoal no Collector

- Status: aceita
- Data: 2026-12-23
- Nível: corporativa

## Contexto

[INC-06](../incidents/INC-06.md): CPF e salário nos traces de production, com acesso de toda a engenharia e retenção de semanas. O suporte precisa ver o que o assistente recebeu; o encarregado de dados precisa que o dado pessoal não se espalhe. Além disso, o trace tinha um span só, sem os tokens lidos do cache, e por isso o INC-04 passou despercebido.

## Opções consideradas

1. Nunca capturar conteúdo. Atende o encarregado de dados e deixa o suporte sem investigação.
2. Capturar sempre e redigir. Uma pergunta em texto livre pode trazer dado pessoal que nenhum padrão reconhece.
3. Redigir só na aplicação. Cada sistema repete a regra, e basta um atributo novo esquecido para o dado vazar.
4. A aplicação decide o que capturar, pelo ambiente; o Collector redige o que passar, em qualquer ambiente.

## Decisão

Opção 4.

- **Captura:** `config.CAPTURE_CONTENT` é verdadeira só com `APP_ENV=development`. Qualquer outro valor, inclusive um erro de digitação, não captura. Pergunta, mensagens e resposta passam por `telemetry.capture`. De uma exceção, só o tipo é registrado.
- **Redação:** `otel/collector.yaml` troca por `[CPF]` os CPFs, com ou sem pontuação; por `[SALARIO]` o valor escrito logo depois da palavra salário; e por `[VALOR]` qualquer valor a partir de mil reais. Vale para atributos do recurso, dos spans e dos eventos, e para o nome e a mensagem de status do span. `error_mode: propagate` descarta o lote se a redação falhar.
- **Caminho único:** a aplicação só conhece o endereço do Collector; só ele exporta para o Jaeger. Trocar de backend é mudar `otel/collector.yaml`.
- **Spans por etapa:** a chamada ao modelo segue as GenAI semantic conventions, com `gen_ai.usage.cache_read.input_tokens`.

O nível é corporativo porque a regra (captura por ambiente, redação no Collector, convenção de atributos) serve a qualquer sistema da plataforma que mande traces.

## Consequências

- Melhor: em production sobram etapas, tempos, tokens, empresa, origem e documentos usados, o que basta para localizar a etapa que falhou. Para ver mensagens, o suporte reproduz o caso em development.
- Pior: benefícios a partir de mil reais também aparecem como `[VALOR]`. Um salário abaixo de mil, sem o rótulo por perto, não seria reconhecido.
- `app.employee_id` continua no trace: é um identificador interno, necessário para investigar casos como o INC-02.
- Se o Collector cair, os traces se perdem e o assistente continua respondendo.

## Evidência

- INC-06: `inc06-spans-por-etapa`, `inc06-production-sem-conteudo`, `inc06-cpf-e-salario-fora-do-jaeger`.
- Em development, com as mensagens capturadas: `dev-mensagens-sem-cpf-e-salario`.
- A redação não depende da aplicação: com o `app/` da `v1-baseline`, que grava o prompt inteiro, e o Collector da `main`, a busca por CPF e salário no Jaeger dá zero.
