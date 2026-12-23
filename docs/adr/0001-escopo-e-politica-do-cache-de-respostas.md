# 0001. Dar escopo ao cache de respostas e deixar as perguntas pessoais fora dele

- Status: aceita
- Data: 2026-12-23
- Nível: solução

## Contexto

- [INC-01](../incidents/INC-01.md): o colaborador da Boreal recebeu o vale-refeição da Estrela. A chave do cache exato era só a pergunta, e o cache semântico procurava entre todas as empresas.
- [INC-02](../incidents/INC-02.md): Carlos, com 7 dias de saldo, recebeu os 18 da Ana; e o saldo corrigido no sistema de RH continuou antigo para a mesma pessoa.
- Os caches existem por custo. Uma chamada ao modelo custa de US$ 0,0012 a US$ 0,0045, e a mesma pergunta sobre política tem a mesma resposta para todos os colegas de empresa.

A resposta é função da pergunta e também da empresa, da versão dos documentos dela, do modelo, das instruções e, desde 12/08, da data que o modelo recebe.

## Opções consideradas

1. Desligar os caches. Resolve os dois incidentes e devolve o custo; proibido pelo enunciado do problema.
2. Incluir só a empresa na chave. Resolve o INC-01, não o INC-02, e deixa o cache servir respostas de uma base que já mudou.
3. Cachear a resposta pessoal por colaborador. Resolve a troca entre pessoas, não a desatualização: o hr-fake não avisa quando muda.
4. Escopo com tudo de que a resposta depende, e perguntas pessoais fora dos dois caches.

## Decisão

Opção 4.

- `cache.scope` reúne empresa, revisão da base ([ADR 0002](0002-invalidacao-de-derivados-da-base.md)), modelo, hash das instruções e dia. O cache exato usa o escopo na chave; o semântico só compara perguntas do mesmo escopo.
- O dia entra porque a feature de 12/08 existe para responder perguntas que dependem dele. A hora não entra: tornaria o cache inútil.
- Quando `hr.is_personal` reconhece a pergunta, `main.answer_question` não lê nem grava nenhum dos dois caches. É a mesma condição que coloca o cadastro no contexto, então nenhuma resposta feita com dados do colaborador pode ser gravada.

## Consequências

- Melhor: colegas da mesma empresa continuam compartilhando respostas sem chamar o modelo; nada atravessa empresas nem pessoas.
- Pior: toda pergunta pessoal chega ao modelo, e cada pergunta sobre política é gerada de novo uma vez por dia. O prefixo estável ([ADR 0003](0003-prefixo-estavel-no-prompt.md)) barateia as duas.
- A detecção por palavras-chave erra para o lado seguro: "o meu plano cobre exames?" deixa de ser cacheada sem precisar. Uma pergunta pessoal que ela não reconheça é respondida sem dados do colaborador, e pode ser cacheada.
- Mudar o schema exige volume limpo, porque as tabelas são criadas com `CREATE TABLE IF NOT EXISTS`.

## Evidência

- INC-01: `inc01-exato-boreal-depois-da-estrela`, `inc01-semantico-boreal-depois-da-estrela`, `inc01-estrela-depois-da-boreal`.
- INC-02: `inc02-saldo-de-cada-um`, `inc02-saldo-com-outras-palavras`, `inc02-saldo-alterado-no-rh`.
- O cache continua servindo: `cache-exato-mesma-empresa` e `cache-semantico-mesma-empresa` exigem `origin` de cache e nenhuma chamada `answer` nova em `/admin/calls`.
- O escopo gravado: `docker compose exec -T postgres psql -U vereda -d vereda -Atc "SELECT scope, question FROM semantic_cache"`.
