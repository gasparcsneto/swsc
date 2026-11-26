# Plano de verificação e entrada na Fase 2

Status em 2026-11-26: proposta para revisão. Os valores dos casos abaixo são oráculos calculados ou condições de aceitação. A execução do simulador, as verificações em RTL e a revisão independente ainda estão pendentes. Base normativa do projeto. [Requisitos](../../REQUIREMENTS.md) · [Verificação](../../VERIFICATION.md) · [Roadmap](../../ROADMAP.md)

## Oráculos pequenos e determinísticos

| Caso | Estímulo | Resultado previsto |
| --- | --- | --- |
| V01 · Topologia | Malha 1×1, depois 3×3 sem falhas. Enviar de (0,0) a (2,1) na segunda malha. | Zero saltos para destino local. Em XY, exatamente (0,0) → (1,0) → (2,0) → (2,1). Para todos os pares em malha intacta, a distância é a soma das diferenças absolutas das coordenadas. |
| V02 · Latência sem contenção | Repetir o caminho de três saltos de V01 com B = 8 bytes/ciclo, L = 2 ciclos, pacotes de 8 e 16 bytes, rede vazia e serviço de destino de zero ciclos. | Do início da primeira transferência à entrega decorrem respectivamente 8 e 11 ciclos. Por enlace, a chegada ocorre `ceil(bytes / B) + L - 1` ciclos após a partida. Nos dois roteadores intermediários o pacote recém-chegado aguarda um ciclo para partir. |
| V03 · Partição e desvio | Em 3×2, retirar o enlace bidirecional entre (1,0) e (2,0). Traçar (0,0) → (2,0), depois retirar também (1,1) ↔ (2,1). | A primeira configuração preserva a conectividade entre as duas pontas e invalida o caminho XY. A árvore de expansão do componente oferece caminho up/down. A segunda configura uma partição e o oráculo prevê destino inalcançável para os dois algoritmos. |
| V04 · Filas e arbitragem | Duas origens disputam uma mesma saída com capacidade conhecida. Saturar a entrada e depois cessar a geração. | Aceitação limitada pela capacidade e pela arbitragem. A fila nunca transborda. O tráfego admitido drena com consumidores ativos, caminhos válidos e ausência de novas falhas ou resets. Se a arbitragem promete round-robin, cada entrada continuamente elegível vence uma vez por rodada de saídas disponíveis. |
| V05 · Política | Combinar autorizações por domínio, região e operação com regras ausentes. Incluir operações DMA e solicitações de atualização de política vindas de um domínio comum. | Só chega ao efeito a operação autorizada pela política vigente no ponto de aplicação. Identidade confiável acompanha a requisição, e a atualização comum não altera a política. Uma tentativa de leitura negada retorna apenas o estado previsto, sem conteúdo protegido. |
| V06 · Época e reset | Colocar uma operação em trânsito, efetivar a revogação no destino e permitir que a operação siga. Repetir com efetivação no mesmo ciclo do commit, após reset e com mensagem repetida no perfil HSF. | O controle precede o commit no ciclo. A operação de época anterior é rejeitada tanto na coincidência de ciclos quanto após efetivação anterior. Reset deixa o endpoint fechado até restauração autorizada. Repetir a mesma identidade lógica produz no máximo um efeito no perfil HSF. |
| V07 · Scratchpad | Escrever um intervalo e ler após a confirmação de escrita. Testar acesso no fim da região e acesso que cruza o limite. | A leitura confirmada vê os bytes da escrita em ausência de outras escritas. Acesso fora de faixa é rejeitado integralmente, inclusive quando o cálculo de endereço excede o tipo numérico. |
| V08 · Reprodutibilidade e limites | Executar duas vezes com configuração e traço iguais. Testar dimensões nulas, destinos inválidos, pacotes sem tamanho válido e valores que excedem os limites da configuração. | Igualdade dos registros determinísticos e rejeição explícita do cenário inválido antes de modificar estado. Carimbos de execução, se exportados, ficam em metadados fora da comparação determinística. |

## Invariantes

- Cada tentativa tem um identificador único. Em cada estado estável, todo pacote admitido aparece exatamente uma vez entre entrega, descarte terminal e trânsito, incluindo reservas internas. Rejeições anteriores à admissão e geração bloqueada são contabilizadas em métricas próprias. A conservação vale também por classe de tráfego. Se houver respostas, cada pacote de resposta tem ID próprio e referência à transação.
- Todo avanço usa um enlace ativo, conecta vizinhos válidos e respeita o caminho selecionado. A ocupação e as reservas nunca excedem a capacidade. Qualquer recurso associado a entrega ou descarte terminal é liberado uma única vez.
- Todo efeito sobre a memória ou liberação de dados tem uma autorização vigente, para a identidade vinculada no ingresso, operação e intervalo do efeito. O ponto de aplicação registra a época efetiva. Resultado de uma operação negada e diagnósticos de auditoria preservam dados protegidos.
- Para mapas estáticos, auditar a ordem de dependência de canais sobre o conjunto de rotas admissíveis. Incluir a espera introduzida por buffers compartilhados e pela geração de respostas. Aciclicidade de canais de roteamento cobre a condição de deadlock sob as hipóteses do modelo de canais. A prova de término também requer serviço e consumo em tempo finito. Watchdog registra possibilidade de travamento e deixa pacotes pendentes contabilizados. [Dally e Seitz, artigo IEEE](https://doi.org/10.1109/TC.1987.1676939)
- Para garantir que os testes discriminem falhas, verificar que alterações locais de teste como ignorar limite da fila, aceitar uma época obsoleta ou alterar a ordem XY derrubem os respectivos oráculos. Registrar o primeiro contraexemplo com configuração, sequência de eventos e ID dos pacotes.

## Comparação independente na Fase 2

O segundo modelo por ciclos é obrigatório. O [protocolo](PROTOCOL.md) define independência de código, casos de comparação, validação de limites e pré-registro. O BookSim fornece uma comparação complementar com pipeline e granularidade próprios. Fixar sua revisão e documentar alinhamento antes do ensaio. [Artigo de BookSim](https://doi.org/10.1109/ISPASS.2013.6557149)

## Contrato para futura verificação em RTL

A Fase 3 poderá derivar um contrato de interface de cada direção do enlace, com transferência em borda sob `valid && ready`, estabilidade de metadados e dados sob bloqueio, enquadramento do pacote, largura, reservas, backpressure e reset explícitos. O contrato do adaptador incluirá proveniência vinculada na fronteira confiável, operação, comprimento, destino, identidade da transação, época e estado terminal. O plano de política terá interface protegida separada. Endianness, clock domains, codificação e estratégia de CDC ficam pendentes da plataforma.

- Assertivas de segurança funcional: estabilidade durante bloqueio, ocupação e créditos dentro dos limites, unicidade de reserva, ausência de efeito em destino sem autorização e ausência de publicação de dados protegidos em resposta negada.
- Assertivas de transição: política de época antiga não autoriza efeitos após ativação da nova época no destino e reset fecha a admissão até inicialização confiável. Se houver mais de um domínio de clock, verificar sincronização de reset e estabilidade dos dados na transferência.
- Assertivas de vivacidade sob hipóteses explícitas: pedidos elegíveis com consumidores ativos recebem serviço conforme a arbitragem escolhida. Em malhas pequenas e instâncias parametrizadas, verificar saturação limitada, pausa de consumidor e drenagem. Cobrir simultaneidade entre recepção, liberação de fila e atualização de época.
- Reutilizar traços v0 nos comportamentos observáveis comuns e registrar diferenças no timing. Sinalização em RTL, equivalência de refinamento, síntese e temporização exigem evidência própria.

## Critérios objetivos de autorização

| Critério de entrada na Fase 2 | Evidência requerida no PR |
| --- | --- |
| Baseline rastreável | Versões fixadas dos documentos SWSC e do Duke OS, matriz de compatibilidade com caminhos de evidência e inventário de fontes primárias com limitações. |
| Decisões de escopo | Parecer sobre Rust, roteamento, memória e confiança. Justificativa para alternativas, consequências e responsáveis pelas pendências. |
| Especificação testável | Para a v0, definir eventos, ordem de execução, limites de fila, unidades, modelos de tráfego e falha, semântica de política e saída versionada. Cada hipótese tem controle, métrica, condição de refutação e variáveis registradas. Aplicam-se as oito condições do [parecer revisado](PHASE2_GATE.md). |
| Revisão independente | Parecer registrado de revisor distinto dos autores, cobrindo rastreabilidade, oráculos e hipóteses. Resolver as objeções impeditivas e atribuir responsável a cada pendência aceita. |
| Aprovação | Aceite explícito do proprietário antes do início da implementação. |

Para concluir a Fase 2, executar os oráculos analíticos e os testes de invariantes, demonstrar reprodutibilidade, registrar a comparação independente e disponibilizar configurações e saídas brutas. A entrada na Fase 2 depende da qualidade da especificação e da revisão. Os resultados dessas execuções serão evidência da Fase 2.
