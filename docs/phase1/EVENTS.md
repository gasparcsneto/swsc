# Ordem normativa dos eventos

Contrato proposto para aceitação no PR #2. A semântica abaixo refina a [especificação v0.1](SIMULATOR.md). Os tempos são ciclos inteiros abstratos.

## Identificadores e agenda

- Ordenar tiles por `(y,x)`. Portas de rede seguem N, E, S, W, com y crescendo ao sul. Portas locais seguem injeção de pedidos, injeção de respostas e ejeção, quando aplicáveis. Contextos e escopos usam IDs inteiros únicos da configuração validada. Rejeitar IDs duplicados e comandos de controle ambíguos na leitura. A posição no traço, iniciada em zero, é o ID estável de uma tentativa externa, mesmo quando seu conteúdo lógico é duplicado. Uma resposta usa um ID no espaço reservado a respostas, derivado do ID da tentativa que a originou.
- Ordenar eventos por `(ciclo, fase, alvo, origem, id, sequência)`, com os componentes comparados lexicograficamente. `alvo` e `origem` são IDs tipados ordenados por espécie e índice. Em eventos sem o componente, usar um marcador anterior aos demais valores. Eventos de controle usam como ID a posição no traço de controle. A sequência global é atribuída na ordem normativa de criação, com incremento verificado. A sequência serve apenas de desempate final. Ordem de iteração de mapas, relógio do host e ordem de threads ficam fora do contrato.
- Cada fase observa o estado consolidado da anterior. Agendamento no mesmo ciclo é permitido apenas para uma fase posterior, exceto as transições internas definidas abaixo. Uma tentativa inicial pode solicitar o primeiro salto no mesmo ciclo em que entra na fila. Um pacote recém-chegado por enlace pode solicitar ejeção no mesmo ciclo, porém só pode disputar outro enlace a partir do próximo. Entrega local ocorre a partir do ciclo seguinte à admissão.

## Fases por ciclo

| Fase | Transição e ordem |
| --- | --- |
| 0 Controle | Em ordem: reset, restauração autenticada, atualização ou revogação. Cada classe segue a chave da agenda. Um reset fecha o contexto afetado antes de qualquer efeito, invalida a geração e tem precedência sobre restauração ou atualização do mesmo contexto nesse ciclo. Exigir restauração em ciclo posterior. Topologia e rotas ficam fixas durante a execução. |
| 1 Chegadas de enlace | Converter cada reserva em ocupação exatamente uma vez. As filas preservam a ordem das chegadas pela chave. Reset invalida contexto, sem apagar filas, reservas ou efeitos já comprometidos. Pacotes antigos seguem para o desfecho explícito de geração inválida. Tentativas pendentes no estágio de admissão são reavaliadas antes de admitir. |
| 2 Serviço e ejeção | Por tile, em ordem de ID, (a) concluir o serviço de destino já devido, (b) ejetar até um pacote pronto para a fila de recepção se houver espaço, pelo mesmo round-robin definido para as saídas, e (c) transferir a cabeça da recepção se o estágio de serviço de um slot estiver livre. Com atraso zero ela pode concluir nessa fase. Com atraso positivo mantém o estágio até o ciclo devido. A capacidade disponível em (b) inclui liberações anteriores, mas não a transferência de (c). No commit, revalidar o contexto, a autorização, a época e o replay, e aplicar marca e efeito juntos. Resposta recém-criada entra em sua fila dedicada se houver espaço, elegível a partir do próximo ciclo. Entrega de resposta não gera outra resposta. |
| 3 Ingresso | Concluir validações pendentes de admissão e, em seguida, processar as novas tentativas na ordem da chave. Atraso zero avalia e admite na própria fase se houver espaço. Com atraso positivo, uma tentativa pendente usa estágio de admissão de um slot por tile, permanece fora do total admitido e é reavaliada antes de receber fila. Capacidade indisponível tem classificação explícita. |
| 4 Arbitragem de enlaces | Em cada tile, examinar saídas N, E, S, W usando o estado de capacidade congelado no início da fase; entre cabeças elegíveis, round-robin a partir da posição seguinte ao último vencedor. Inicializar o cursor para que a primeira seleção comece na primeira porta ordenada. Uma entrada só vence uma saída. Só atualizar cursor com concessão. Aplicar as concessões juntas: reservar entrada remota, remover da origem e iniciar trânsito. Liberações nesta fase só criam novas oportunidades no ciclo seguinte. |
| 5 Contabilidade | Registrar estados, reservas e contadores após todas as transições. Uma parada por horizonte preserva pendências e respectivos IDs. |

Para B bytes/ciclo, pacote de S bytes e L ciclos de latência fixa, iniciar em t implica concluir em `t + ceil(S/B) + L - 1`, com `B,S,L ≥ 1`. O enlace fica livre para novo início a partir de `t + ceil(S/B)`. Calcular o teto por quociente e resto, sem somar `B-1` ao numerador. Toda soma de ciclo, identificador, índice ou contador usa aritmética verificada. Erro de representação termina a execução com diagnóstico e preserva o resultado anterior.

A fila de resposta é uma fila de injeção no roteador, separada da admissão de pedidos. O serviço de destino termina sem aguardar espaço nela. Se cheia, registrar descarte da resposta oferecida antes da admissão e liberar o serviço. Uma resposta enfileirada é admitida uma única vez. O solicitante observa confirmação somente depois de aceitar uma resposta correlacionada e válida. Consultar o [contrato HSF](HSF.md) para a época e o reset.

## Casos de fechamento da condição 1

1. A mesma entrada com permutação da ordem de construção de mapas produz bytes idênticos no traço canônico. A posição no traço de estímulos é preservada.
2. Reset e commit no mesmo ciclo impedem efeito antigo. Revogação e commit no mesmo ciclo usam a política ativa nova. Comandos contraditórios são rejeitados conforme a validação de controle.
3. Chegada, ejeção e disputa de enlace simultâneas respeitam a elegibilidade da fase. Dois candidatos continuamente elegíveis alternam concessões sob round-robin, com cursor imóvel quando nenhum vence.
4. Recalcular V02. Com B=8 e L=2, saídas nos ciclos 0, 3 e 6 entregam o pacote de 8 bytes no ciclo 8. Saídas nos ciclos 0, 4 e 8 entregam o pacote de 16 bytes no ciclo 11.
5. Comparar o motor principal com o modelo independente ciclo a ciclo nos casos de empate, reserva, reset e revogação, incluindo IDs e razões terminais.
