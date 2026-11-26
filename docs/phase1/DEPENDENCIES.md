# Condição 2 — Dependências de recursos e respostas

**Estado:** proposta de fechamento documental. A Fase 2 implementará e executará os testes do contrato. A revisão independente deve conferir as hipóteses, as transições e a construção do grafo.

## Modelo de recursos da primeira bancada

O perfil padrão executa pedidos unidirecionais até um desfecho no destino. O commit é observável no trace. No modo unidirecional o commit é observável pelo instrumento de verificação. Apenas resposta válida entregue confirma o resultado ao solicitante. [Contrato HSF](HSF.md)

Considere os recursos abaixo como classes de capacidade com instâncias por tile ou enlace. Cada instância de fila agrega seus slots. A seta `A → B` indica que uma transação retém capacidade em A enquanto pode esperar por B.

| Recurso | Quando se ocupa e libera | Próxima espera permitida |
| --- | --- | --- |
| Estágio de admissão | Ocupa ao aceitar uma tentativa para validação. Libera ao recusar ou transferir à fila de injeção. Saturação na oferta segue a regra de recusa contabilizada. | Fila de injeção após serviço finito. |
| Fila de injeção | Ocupa ao admitir. Libera ao conceder o primeiro salto ou aceitar a ejeção local. | Primeiro enlace e entrada remota, reservados atomicamente na concessão. Para autoenvio, fila de recepção local. |
| Entrada por enlace dirigido | A reserva ocupa capacidade antes da transmissão e vira ocupação ao chegar. Libera ao conceder outro salto ou aceitar a ejeção. | Enlace e entrada remota do próximo salto, reservados atomicamente, ou fila de recepção no destino. |
| Enlace em serialização | Ocupa junto com a reserva remota. Libera na data de término da serialização, mesmo se a propagação continuar. | Nenhuma após a concessão. A chegada tem reserva garantida. |
| Fila de recepção | Ocupa ao ejetar. Libera ao transferir ao estágio de serviço ou, se a recepção e o serviço forem fundidos, ao produzir o desfecho. | Estágio de serviço. |
| Estágio de serviço do destino | Ocupa ao receber o pedido para processamento. Libera no commit autorizado ou descarte contabilizado. | Nenhuma no perfil padrão. Serviço e validação têm duração finita, e o desfecho prescinde de fila de resposta ou consumidor externo. |

Recepção e serviço têm capacidade própria e seguem a [ordem de eventos](EVENTS.md). A arbitragem mantém a cabeça da FIFO quando fracassa uma concessão. As reservas só se realizam em concessões completas. Nenhuma concessão parcial retém um enlace enquanto espera por espaço. Os eventos de liberação e chegada são finitos após a concessão; uma política nova pode mudar o desfecho no destino, mas não tornar a chegada dependente de nova disponibilidade. Eventos terminais de trace e auditoria pertencem à instrumentação e não atrasam o modelo de rede. Erro de escrita do artefato invalida a execução.

## Construção e interpretação do grafo

Para cada cenário, use as rotas efetivamente emitidas e os recursos da tabela. Inclua vértices de admissão e injeção, um por entrada dirigida, um por enlace serializador, recepção e serviço. Inclua uma fila de injeção dedicada às respostas por tile quando habilitadas. Adicione as dependências de cada par consecutivo de saltos, do último salto à recepção e da recepção ao serviço. Inclua autoenvio, caminhos com um salto e destinos que compartilham uma mesma recepção. O enlace serializador é um sumidouro temporal. A disponibilidade de saída causada pelo limite de arbitragem por ciclo também é temporária. Nenhum dos dois mantém dependência após a concessão. Gere o grafo usando recursos físicos comuns a todos os fluxos e rotas de um cenário, mesmo quando a lógica de roteamento carrega fase interna.

No XY, a monotonicidade em cada direção e a transição exclusiva X→Y ordenam os vértices de entrada. No up*/down*, todos os arcos up de cada componente seguem um (profundidade, identificador) estritamente decrescente e todos os arcos down seguem o inverso. Arcos físicos diferentes recebem orientação determinada pelo mapa, independentemente da origem do pacote. Uma rota preserva a fase ao consultar a tabela de próximo salto. A ordem global separa os recursos up antes dos down e impede dependências down→up. Injeção precede o caminho, e recepção e serviço o sucedem. Eliminar enlaces de XY ou remover uma componente não cria uma dependência nova. O argumento vale para mapas estáticos, sem alteração em trânsito.

Cheque aciclicidade com ordenação topológica. Se houver ciclo, rejeite a configuração antes de processar as ofertas e registre a sequência de recursos e exemplos de rotas que originaram as arestas. Detectar ciclo estrutural é um critério conservador de aceitação do contrato. Um ciclo isolado não demonstra que seja possível alcançar um estado concreto de deadlock. Para diagnóstico em execução, registre também a dependência ativa entre cabeças de fila e recursos saturados e se existe chegada, serialização ou desfecho já agendado.

A drenagem de um conjunto finito de pacotes admitidos segue sob arbitragem justa entre cabeças continuamente elegíveis, ausência de reconfiguração, capacidade positiva, duração finita dos estágios e disponibilidade do serviço terminal. Em uma cadeia de espera, a aciclicidade leva a um recurso terminal ou a uma operação já agendada para liberar capacidade. Cabeças de fila elegíveis devem obter concessão. Cada avanço reduz a trajetória remanescente de um pacote e as rotas são finitas. Um limite administrativo da execução pode interromper essa drenagem e exige reporte de censura. A rede pode apresentar bloqueio de cabeça de fila e latência alta sem violar a propriedade. A hipótese não cobre atraso limitado sob carga infinita.

## Segurança, ausência de deadlock e vivacidade

| Propriedade | Evidência requerida |
| --- | --- |
| Segurança operacional e de autorização | Capacidade usada mais reservada nunca excede a capacidade declarada. Uma reserva corresponde a um único pacote, cada transição mantém a contabilidade e nenhum descarte é silencioso. O destino valida identidade, limites e autorização corrente antes do efeito. O trace de política, o log de commits e as contagens permitem verificar essas invariantes mesmo em uma execução interrompida. |
| Ausência de deadlock de rede e protocolo | O grafo estrutural de recursos retidos ao esperar é acíclico. Trânsito, serialização e desfechos terminais têm data finita e não acrescentam esperas circulares. No modo de resposta, a disponibilidade da fila de saída não é condição para liberar recepção ou serviço. |
| Vivacidade condicional | Com ofertas encerradas, árbitros justos, destinos com serviço finito e desfecho possível para cada pedido, toda admissão termina com commit ou descarte contabilizado. Verifique também que as oportunidades de concessão são preservadas pela agenda de eventos. Disponibilidade sob um produtor persistente ou emissão de resposta com perda zero requer outros contratos. |

Uma falha de segurança basta para reprovar um cenário, mesmo que todos os pacotes terminem. Um grafo acíclico pode coexistir com inanição por árbitro injusto ou serviço externo que nunca termina. Tempo de drenagem suficiente é parâmetro de experimento. A prova de término depende das hipóteses acima.

## Resposta como tráfego opcional

A confirmação pelo solicitante exige uma resposta modelada como pacote. Todo cenário com resposta pela rede segue este contrato e registra se a resposta chegou ao solicitante:

1. Um pedido produz no máximo uma resposta por desfecho definido. O destino constrói a resposta com fila de saída finita dedicada ao endpoint. A produção libera a recepção e o serviço no mesmo desfecho do pedido. A recepção de resposta no solicitante termina em um consumidor modelado com serviço finito, sem produzir novo pacote e sem esperar por outra solicitação.
2. Se não houver espaço na fila de saída, contabilize a recusa local da resposta com razão `response_queue_full` e libere a recepção e o serviço, inclusive se o pedido já fez commit. O registro local é um evento do simulador e não é entregue ao solicitante pela rede. O solicitante tem resultado desconhecido se não receber confirmação. Uma recusa ou descarte da resposta não reverte nem repete o efeito.
3. A fila de saída da resposta é uma entrada de injeção dedicada e participa da arbitragem. O descarte explícito na produção elimina a dependência da recepção ou do serviço para essa fila. No grafo, a fila de saída é uma nova origem de injeção, ligada ao primeiro salto ou à recepção local. O roteamento e a política da resposta são verificados separadamente, com ID próprio, vínculo ao pedido, desfecho, direção e bytes explícitos. Contabilize cada resposta oferecida no balanço dos pacotes, inclusive recusa por falta de espaço nessa fila. A mesma resposta não pode ser oferecida duas vezes por tentativa de admissão.
4. Um modo de resposta sem perdas exige outro contrato com créditos fim a fim ou recursos separados e capacidade reservada antes de aceitar o pedido. Nessa variante, prove a liberação dos créditos e verifique o grafo com todos os recursos mantidos entre pedido e resposta. A separação nominal de classes no trace não oferece isolamento de capacidade. Retransmissão e deduplicação persistente exigem decisões próprias.

## Critérios de aceite

- Grafo estrutural determinístico e acíclico para XY e up*/down* em todos os mapas de falhas de link bidirecionais em 2×2, incluindo componentes isoladas. Verifique também a malha intacta e o caso de desvio 4×4 dos ADRs. Aquele teste cobre topologias e rotas enumeradas.
- Teste negativo do verificador com ciclo construído de quatro recursos e confirmação de que o diagnóstico fecha a cadeia. Teste mutante de contrato em dois tiles em que ambos os serviços retêm seus pedidos até injetar respostas e ambos os ingressos estão ocupados por próximas requisições. Registre o ciclo via injeção, entrada remota e serviço de ambos os lados. Esse arranjo precisa de capacidade saturada em todos os estágios usados na cadeia.
- Para os cenários de progresso, pare as ofertas e verifique perda zero para pedidos autorizados já admitidos com rota válida e sem eventos de política ou reset. Teste autoenvio, pressão de fila, serviço positivo, serviço zero e chegada no mesmo ciclo de revogação. Não apresente timeout como prova de deadlock sem verificar eventos pendentes, bloqueios ativos e a condição de progresso.
- Na ativação do modo opcional, teste resposta com fila cheia, entrega sem fila cheia, solicitação autorizada seguida de erro na resposta e destino do retorno indisponível. Verifique que o pedido tem um único desfecho e que a soma de pacotes separa as duas direções. Registre, em todos os casos, o estado de compromisso no destino e a observação efetiva pelo solicitante.

## Conferência das fontes do ADR

| Fonte | Identificador conferido e ação |
| --- | --- |
| Dally e Seitz | O DOI Caltech `10.7907/vqrey-g1h07` é do relatório técnico de 1986 citado no ADR. Acrescente a referência do artigo IEEE de 1987, `10.1109/TC.1987.1676939`, sem atribuir o DOI do relatório ao artigo. Use o artigo para o método de dependências e o contrato SWSC para o raciocínio sobre reservas e endpoints. [Relatório Caltech](https://doi.org/10.7907/vqrey-g1h07) · [IEEE](https://doi.org/10.1109/TC.1987.1676939) |
| Lamport | O link IEEE existente corresponde ao artigo de 1979. Torne explícito o DOI `10.1109/TC.1979.1675439`. A definição de consistência sequencial serve de referência para distinguir a ordenação global da semântica de commit por proprietário. [IEEE](https://doi.org/10.1109/TC.1979.1675439) |
| Schroeder et al. | Mantenha o relatório SRC 59 hospedado pelo coautor como fonte do algoritmo estático inspirado em Autonet. [Relatório](https://birrell.org/andrew/papers/059-Autonet.pdf) |
| Glass e Ni | Mantenha `10.1145/139669.140384` como referência de restrições de viradas, distinta da escolha up*/down*. [ACM](https://doi.org/10.1145/139669.140384) |
| Jiang et al. | Registre o DOI `10.1109/ISPASS.2013.6557149` e vincule uma revisão do código quando houver ensaio. O mecanismo de troca e os estágios do BookSim precisam ser alinhados para uma comparação de latência. [IEEE](https://doi.org/10.1109/ISPASS.2013.6557149) · [Código](https://github.com/booksim/booksim2) |
| Lenoski et al. e RISC-V International | O artigo DASH é evidência de protocolo por diretório. RVWMO v2.0 é referência de ordenação dos acessos de memória no ISA. Cada fonte sustenta uma decisão diferente da ordem de operações no serviço do simulador. [DASH, ACM](https://doi.org/10.1145/325096.325132) · [RVWMO](https://docs.riscv.org/reference/isa/unpriv/rvwmo.html) |
