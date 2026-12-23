# 0003. Montar o prompt do que é estável para o que varia

- Status: aceita
- Data: 2026-12-23
- Nível: software

## Contexto

[INC-04](../incidents/INC-04.md): o custo diário foi de US$ 1,59 para US$ 5,43 em 12/08, com o mesmo volume. Naquele dia a data e a hora, com microssegundos, passaram a ser a primeira linha do system prompt. O cache do provider é por prefixo, exige 1.024 tokens em comum e cobra 10% pelo trecho repetido. O manual tem cerca de 1.500 tokens e é igual em toda chamada, mas vinha depois da única parte que nunca se repete.

A data e a hora precisam continuar chegando ao modelo em toda chamada.

## Opções consideradas

1. Remover a data. Resolve o custo e quebra a feature de 12/08.
2. Arredondar a data para o dia, no mesmo lugar. O prefixo se repete durante o dia, mas o modelo perde a hora.
3. Pôr a data no fim do system prompt. Funciona, mas mistura o que varia com o texto que precisa ficar estável, e o próximo acréscimo pode repetir o erro.
4. System prompt constante; a data e a hora vão na mensagem do usuário, com a pergunta e o contexto.

## Decisão

Opção 4, em `prompt.build_messages`: a mensagem `system` é a constante `MANUAL`, sem interpolação; a mensagem `user` traz pergunta, data e hora, empresa e trechos.

## Consequências

- Melhor: medido em duas perguntas seguidas da Boreal, a segunda chamada passou de 0 para 1.408 tokens lidos do cache, de US$ 0,0045 para US$ 0,0012 e de 1,3 s para 0,6 s.
- O prefixo é compartilhado entre as empresas, porque a mensagem `system` não traz nada delas.
- A vigiar: qualquer valor variável dentro de `MANUAL` reabre o incidente, sem nenhum erro. O item da suíte é o alarme.
- A primeira chamada depois de 5 minutos sem uso paga o preço cheio.

## Evidência

- INC-04: `inc04-prefixo-reaproveitado` exige `cached_tokens` de pelo menos 1.024 na segunda chamada `answer` de `/admin/calls`.
- A data continua chegando: `dev-mensagens-e-data-no-trace`, em development, exige a data e a hora atuais nas mensagens do trace.
