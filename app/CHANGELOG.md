# Changelog do assistente

## 2026-12-23
- INC-01: a chave dos dois caches passa a incluir a empresa, a revisão da base, o modelo, as instruções e o dia (ADR 0001).
- INC-02: respostas sobre a situação do próprio colaborador não são lidas do cache nem gravadas nele (ADR 0001).
- INC-03: remover ou alterar um documento atualiza o índice e descarta as respostas guardadas na mesma transação (ADR 0002).
- INC-04: a data e a hora saem do início das instruções e vão para a mensagem do usuário, para o provider reaproveitar o prefixo (ADR 0003).
- INC-05: documentos hostis são recusados com 422, e trechos e respostas que violam a política de conteúdo são descartados (ADR 0004).
- INC-06: traces com um span por etapa, enviados ao OpenTelemetry Collector, que redige CPF e salário; conteúdo só em development (ADR 0005).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
