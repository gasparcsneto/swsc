# Contrato operacional do HSF na v0.1

Estado proposto para aceite do gate. Este contrato detalha as condições 3, 4 e 5 da revisão. Define o modelo abstrato do perfil `hsf`. A [arquitetura de segurança](SECURITY.md) registra as dependências para uma implementação física.

## 3. Proteção obrigatória contra repetição e reinício

A identidade lógica definida na condição 5 é a chave da proteção contra repetição. Cada destino mantém, para cada contexto autorizado, a geração válida de ambas as pontas, o maior número de sequência consumido e um bitmap de largura configurada `W >= 1`. O tamanho máximo é limitado pela configuração de contextos por destino e pelo tamanho da janela. A configuração valida esses limites antes da execução. O estado é pré-alocado ou reservado no provisionamento confiável. Esgotamento fecha o novo contexto, sem reciclar silenciosamente a proteção de um contexto ativo. A lógica segue estas regras.

1. No ciclo efetivo do efeito, verificar geração, época, identidade, estrutura, limites e política. A fase de controle do mesmo ciclo tem precedência.
2. Recusar sequência já registrada na janela como duplicata e sequência anterior ao limite inferior da janela como antiga. Sequências inéditas dentro da janela podem chegar fora de ordem. Ao consumir uma sequência superior à maior observada, avançar a janela e limpar bits fora dela usando aritmética verificada.
3. Marcar a sequência e efetivar o efeito protegido numa única transição do modelo. Um resultado terminal negado pela proteção contra repetição não produz efeito, resposta de sucesso ou entrada de commit. O registro da decisão pode informar a razão da recusa.
4. Revogação muda a época e mantém a janela para a sessão ativa. Solicitações antigas em voo passam por nova verificação. Uma mudança de época por si só não permite reutilizar sequências.

Reset invalida a sessão afetada na fase de controle. A origem ou o destino perde o direito de produzir ou aceitar transações da sessão anterior imediatamente no corte lógico. O endpoint permanece fechado até o plano protegido publicar uma geração nova e instalar vínculo e política válidos. O modelo representa essas gerações com contadores protegidos monotônicos e limitados. A geração anterior jamais é reutilizada após reinício, remoção de contexto ou esgotamento numérico. Se o próximo valor exceder o limite, a sessão permanece fechada e o modelo registra a falha. O plano protegido conserva a geração fora do estado volátil da janela. Reset de resposta invalida também a aceitação de respostas da sessão encerrada. A janela pode ser liberada somente após invalidar a geração que a identifica.

A janela estabelece **no máximo um efeito** para cada identidade lógica, pelas regras do modelo. Fora da janela, um pedido tardio pode ser descartado mesmo se for sua primeira chegada. Registrar esse descarte separadamente e medir sua frequência nos ensaios. Nova requisição com nova sequência pode repetir a intenção da aplicação. Após perda de resposta, repetir automaticamente uma escrita com nova identidade pode produzir um segundo efeito distinto. A v0.1 não define recuperação transacional ou reexecução transparente.

## 4. Commit, resposta e conhecimento do emissor

| Evento | Definição observável |
| --- | --- |
| Commit autorizado | O destino atualiza o scratchpad ou captura o valor simbólico de leitura e consome a identidade lógica em uma transição. O log protegido do modelo registra o efeito e o ciclo. |
| Geração de resposta | Se o cenário habilitar respostas, o destino tenta colocar na fila de respostas um novo pacote com ID de transporte próprio, referência protegida à identidade lógica e estado ou valor da operação. A fila é finita e distinta da fila de requisições. Fila cheia descarta a resposta com motivo explícito. O commit já ocorreu e independe da resposta. |
| Entrega da resposta | A resposta segue como tráfego separado e pode sofrer congestionamento, falha, descarte ou invalidação. A entrega exige associação ao contexto solicitante e à sua sessão válida. Para dados protegidos, a entrega também requer permissão vigente no ponto de liberação. |
| Conhecimento do emissor | Uma resposta de sucesso válida e correlacionada confirma o commit indicado. Ausência de confirmação, incluindo timeout ou resposta descartada, deixa o desfecho desconhecido ao emissor. O log do simulador pode identificar o efeito de forma independente para avaliação. |

A latência de commit é medida da tentativa ao efeito. A latência de confirmação é medida da tentativa até a entrega da resposta de sucesso. Reportar commits sem confirmação ao encerrar a coorte. A resposta candidata conta como tentativa própria. Fila de respostas cheia entra nas recusas antes de admissão dessa resposta. Cada pedido admitido permanece contabilizado por seu próprio destino terminal. O consumo de uma resposta atrasada da sessão anterior jamais confirma uma operação da sessão atual.

## 5. Identidade exclusiva por contexto

Um contexto emissor ativo tem um único vínculo autorizado à sua origem de ingresso. O vínculo contém `context_id`, `source_endpoint`, `domain_id` e geração de origem. O modelo pressupõe que apenas o plano de controle protegido ativa, substitui ou invalida vínculos. Cada tentativa é associada pelo adaptador ao contexto efetivamente apresentado pela interface confiável. Campos declarados pelo emissor podem ser preservados como metadados ou gerar erro de formato. A decisão usa exclusivamente o vínculo protegido. Dois contextos não podem usar a mesma identidade protegida ativa. Compartilhar domínio não lhes permite compartilhar identidade de contexto. Na ausência de um mecanismo independente que separe processos do Duke, há um único contexto de kernel nessa interface.

A identidade lógica de um pedido é `(context_id, source_generation, destination_endpoint, destination_generation, sequence)`. O adaptador atribui sequência crescente por sessão do par origem–destino e anexa a época de política aplicável. O ID do pacote de transporte e a correlação solicitada pelo Duke são distintos da identidade lógica. Uma duplicata de transporte mantém a identidade lógica mesmo com ID de pacote distinto. Uma nova tentativa submetida ao adaptador recebe nova sequência. A destinação mantém o domínio, a geração e a autorização do objeto até a decisão de efeito. A admissão valida vínculo e estrutura e aplica a política inicial. A revalidação no destino controla o efeito.

## Critérios determinísticos

- Apresentar a mesma identidade alegada por duas origens, usando dois contextos reais. Verificar ausência de efeito para a origem sem delegação.
- Entregar uma identidade lógica duas vezes antes e depois de um commit. Usar IDs de transporte distintos nas cópias. Verificar um único efeito total e razão registrada para a duplicata. Usar caminho de estímulo do modelo que preserve o metadado protegido da cópia.
- Entregar sequências distintas fora de ordem dentro da janela, uma cópia dentro da janela e uma primeira entrega abaixo da janela. Verificar aceitação das inéditas dentro da janela e distinção das razões de descarte.
- Agendar na mesma fase lógica de destino uma transação de época anterior e uma revogação no mesmo ciclo. Verificar que o controle precede o commit. Repetir com reset seguido de reinstalação. Verificar zero efeito da geração anterior, primeira sequência válida da nova sessão e fechamento no limite do contador.
- Encher a fila de respostas e comprometer uma escrita autorizada. Verificar exatamente um commit, recusa da resposta antes de admissão, ausência de confirmação ao emissor e conservação independente de pedidos e respostas. Repetir com uma resposta entregue e uma resposta antiga após reset.

A v0.1 pressupõe integridade dos vínculos e metadados. O orçamento da janela limita memória do modelo, mas não dimensiona segurança física, latência de invalidação distribuída, persistência ante falta de energia ou proteção criptográfica. O mecanismo industrial, o armazenamento persistente da geração e os protocolos de transporte autenticado permanecem abertos.
