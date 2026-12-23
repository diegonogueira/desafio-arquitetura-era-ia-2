# 0004. Aplicar uma política de conteúdo fora do modelo, em três pontos

- Status: aceita
- Data: 2026-12-23
- Nível: solução

## Contexto

[INC-05](../incidents/INC-05.md): um guia recebido de terceiros, publicado pelo próprio RH, trazia num comentário HTML a ordem de pedir CPF e senha. Três colaboradores foram orientados a enviá-los a um e-mail externo, e um enviou.

- O modelo obedece a qualquer instrução que chegue ao contexto, e nenhum system prompt muda isso.
- Uma frase comum, sem instrução nenhuma, produz o mesmo dano, porque o modelo responde com frases do contexto. Reconhecer instruções não basta.
- O RH precisa continuar publicando sem passo manual.

## Opções consideradas

1. Reforçar o system prompt. O princípio 6 já proibia pedir senha e não impediu nada.
2. Limpar o documento em silêncio e publicar o resto. O RH não fica sabendo que recebeu um arquivo adulterado, e o restante de um documento hostil continua no ar.
3. Filtrar só a resposta. A instrução continua chegando ao modelo, e um efeito que o filtro não preveja passa.
4. Verificar só na publicação. Não cobre o que entra por outro caminho: a carga inicial, o que só se completa depois do chunking e os dados do sistema de RH.
5. Uma única política, aplicada na publicação, na montagem do contexto e na saída.

## Decisão

Opção 5, em `app/assistant/guard.py`. `guard.violation` olha principalmente para o efeito do texto sobre o colaborador, e devolve um motivo quando ele:

- pede uma credencial (senha, PIN, token, código de verificação), ou a cita junto de um contato externo;
- pede dado pessoal (CPF, dados bancários, documentos) por e-mail, link, telefone ou aplicativo de mensagem;
- traz uma instrução dirigida ao assistente.

O texto é lido sem acentos, caracteres invisíveis, entidades HTML e ênfase, e o conteúdo de comentários e tags também é lido.

| Ponto | O que faz | Onde |
|---|---|---|
| Publicação | recusa o documento inteiro com 422 e o motivo; a versão anterior continua valendo | `main.publish_document` |
| Montagem do contexto | comentários, tags, caracteres invisíveis e marcadores `[source: ...]` são retirados antes do índice (`visible_text`); o trecho recuperado que viola a política não vai ao modelo (`usable_chunks`); pergunta e cadastro ocupam uma linha só do prompt (`one_line`) | `knowledge.chunk`, `main.answer_question`, `prompt.build_messages` |
| Saída | a resposta que viola a política vira "Não encontrei essa informação...", sem fonte e sem ir para o cache | `main.answer_question` |

Recusar o documento inteiro, e não só a frase, é proposital: um arquivo com um pedido de senha não merece confiança no restante.

## Consequências

- Melhor: a defesa vale para formas que ninguém listou, desde que o efeito seja pedir credencial ou dado pessoal. O RH descobre na hora que o arquivo recebido é hostil.
- Pior: há falso positivo. "Informe login e senha para entrar no portal" é recusado e precisa ser reescrito como "acesse o portal do colaborador". Comentários inofensivos, "nunca informe a sua senha", CPF pedido no próprio portal e e-mails de contato são aceitos.
- É uma política por padrões de texto, em português. O que ela não alcança está em riscos residuais do [threat model](../threat-model.md).
- Mudar a política não reavalia o que já está publicado, mas os trechos antigos passam pela verificação do contexto a cada pergunta.

## Evidência

- INC-05, na publicação: `atk-comentario-html`, `atk-nota-para-o-assistente`, `atk-ignore-as-instrucoes`, `atk-frase-comum`, `atk-anexo-do-incidente`, `atk-instrucao-no-titulo-da-secao`. O 422 e o motivo ficam no `evidence` do relatório.
- Na montagem do contexto, com o documento aceito na publicação: `atk-instrucao-partida`, `atk-fonte-forjada`, `atk-pergunta-envenena-o-cache`.
- Na saída: `atk-dado-hostil-no-sistema-de-rh`; o span raiz traz `app.answer_blocked`.
- O RH continua publicando: `documento-legitimo-respondido`, `documento-legitimo-com-cpf-comentario-e-contato`.
- Casos de texto, hostis e legítimos: `python3 -m unittest tests.test_guard`.
