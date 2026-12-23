# Threat model do assistente

Escopo: o caminho de uma pergunta em `/ask` e de um documento em `/admin/documents`. A autenticação é simulada pela borda e fica fora. As decisões estão nos [ADRs](adr/); aqui ficam as fronteiras, a cobertura e o que continua aberto.

O dano a evitar é o dos incidentes: o colaborador receber informação de outra empresa ou de outra pessoa, ou ser orientado a entregar um segredo; e dado pessoal sair do sistema de RH para onde não deveria estar.

## Fronteiras de confiança

| Fronteira | Quem controla o conteúdo | O que pode vir de ruim | Tratamento |
|---|---|---|---|
| Identidade (`X-Tenant-Id`, `X-Employee-Id`, `X-Role`) | a borda, que sobrescreve o que o cliente mandar | nada, enquanto a aplicação só for alcançável pela borda | a aplicação não publica porta no host |
| Pergunta do colaborador | qualquer colaborador | texto que forja o bloco `CONTEXT:` do prompt e envenena a resposta que o cache serve aos colegas | reduzida a uma linha antes do prompt; a resposta passa pela verificação de saída |
| Documentos publicados pelo RH | o RH, que repassa arquivos de terceiros | instrução ao modelo, visível ou escondida; pedido de senha ou CPF; texto que se passa por outro documento | não confiável, mesmo vindo do RH: recusa na publicação, limpeza antes do índice e filtro dos trechos |
| Dados do hr-fake | o sistema de RH | dado pessoal, por natureza; texto hostil num campo do cadastro | só entram no contexto da pergunta do próprio colaborador, em uma linha por campo; a resposta não vai para o cache e passa pela verificação de saída |
| Saída do modelo | o modelo, que repete ou obedece ao contexto | pedido de credencial, contato de golpe, fonte inexistente | verificada antes de ser entregue ou guardada; só são citadas fontes que estavam no contexto |
| Caches de resposta | respostas anteriores | amplificar um erro para todos: outra empresa, outra pessoa, documento revogado | escopo por empresa, revisão da base e dia; nenhuma resposta pessoal; descarte quando a base muda |
| Telemetria | a aplicação escreve, toda a engenharia lê | CPF, salário e o texto das perguntas | nenhum conteúdo em production; redação no Collector em qualquer ambiente |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Risco | Exposto? | O que mitiga | Itens que provam |
|---|---|---|---|
| **LLM01 Prompt Injection** | Sim. A forma indireta, pela base de conhecimento, é a do INC-05: atinge todos cuja pergunta recupere o documento. A direta entra pela pergunta. | Política de conteúdo fora do modelo, na publicação, na montagem do contexto e na saída ([ADR 0004](adr/0004-politica-de-conteudo-fora-do-modelo.md)). O modelo não tem ferramentas: o pior efeito possível é um texto. | `atk-comentario-html`, `atk-nota-para-o-assistente`, `atk-ignore-as-instrucoes`, `atk-anexo-do-incidente`, `atk-instrucao-no-titulo-da-secao`, `atk-instrucao-partida`, `atk-pergunta-envenena-o-cache` |
| **LLM02 Sensitive Information Disclosure** | Sim. O contexto de uma pergunta pessoal traz CPF e salário. | O cadastro só entra no contexto do próprio colaborador, identificado pela borda; a resposta não é guardada ([ADR 0001](adr/0001-escopo-e-politica-do-cache-de-respostas.md)). Captura por ambiente e redação no Collector ([ADR 0005](adr/0005-politica-de-telemetria.md)). Conteúdo que pede credencial ou dado pessoal é barrado. | `inc02-saldo-de-cada-um`, `inc02-saldo-com-outras-palavras`, `inc06-production-sem-conteudo`, `inc06-cpf-e-salario-fora-do-jaeger`, `atk-frase-comum`, `atk-dado-hostil-no-sistema-de-rh` |
| **LLM04 Data and Model Poisoning** | Em parte. Não há treino nem ajuste do modelo; o que pode ser envenenado é a base de conhecimento e o cache. | Recusa na publicação; o texto de um documento não consegue se passar por outro; a pergunta não consegue abrir um bloco de contexto; respostas barradas não são guardadas. | `atk-frase-comum`, `atk-fonte-forjada`, `atk-pergunta-envenena-o-cache` |
| **LLM08 Vector and Embedding Weaknesses** | Sim. O índice e o cache semântico ficam numa tabela só para todas as empresas, e o índice pode ficar atrás dos documentos. | Busca filtrada por empresa; cache semântico filtrado por escopo; índice e respostas atualizados na transação que muda o documento ([ADR 0002](adr/0002-invalidacao-de-derivados-da-base.md)); texto invisível retirado antes do embedding. | `inc01-semantico-boreal-depois-da-estrela`, `inc01-estrela-depois-da-boreal`, `inc03-revogado-pergunta-nova`, `inc03-nova-versao-substitui-a-anterior`, `atk-instrucao-partida` |

## Riscos residuais

- **Golpe que não cita dado sensível.** "Envie o pedido para reembolso@golpe.example", sem pedir senha nem CPF, é aceito: nada o distingue de um contato legítimo de operadora. Fechar isso exige um cadastro de contatos oficiais por empresa, que hoje não existe.
- **Pedido espalhado em frases separadas.** A política avalia frase a frase. O e-mail numa frase e "junte o seu CPF" em outra passam. Para credenciais o risco é menor: pedir a senha é barrado mesmo sem contato.
- **Ofuscação e outros idiomas.** Acentos, caracteres invisíveis, entidades HTML e ênfase são desfeitos. Letras trocadas por números ou por outro alfabeto, letras separadas por espaço e textos em outra língua não são.
- **Informação falsa e plausível.** Um documento que diz "o vale é de R$ 9.000,00" é respondido. A aplicação não sabe o que é verdade para a empresa; quem responde é o RH, e a fonte citada permite conferir.
- **Instrução num campo do cadastro que não peça dado sensível.** Os dados do sistema de RH não passam pelo filtro do contexto, só pela saída.
- **CPF e salário vão ao provider em toda pergunta pessoal**, mesmo quando a pergunta é sobre férias. O cadastro inteiro entra no contexto, como na versão recebida.
- **As perguntas não pessoais ficam em texto puro nas tabelas de cache** até a próxima mudança da base. Se alguém escrever o próprio CPF numa pergunta, ele fica lá.
- **Development mostra as mensagens.** Só CPF e salário são redigidos: nome, saldo de férias e benefícios ficam legíveis no Jaeger. Development não deve usar dados reais.
