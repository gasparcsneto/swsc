# REGEN-07 · Parecer técnico sobre a evidência e o gate

Revisão consultiva por IA, separada da autoria das medições e do orçamento. Meu outro papel neste incremento foi a autoria dos testes de caixa-preta. Este parecer verifica a cadeia de evidência local e sua interpretação. [Evidência](../evidence/phase2-regen.md) · [Orçamento](../reports/phase2-regen-budget.md)

## Verificações

Conferi os seis `measurement.json` com os manifestos, relatórios e pins dos registros publicados CAP-06/HSF. Recalculei o SHA-256 dos seis brutos reconstruídos, quatro baseline e dois HSF, e confrontei os tamanhos. Todos coincidiram com o pin original. Recalculei ainda os hashes de manifestos, relatórios, atestados e entradas do bundle. Os 18 blobs baseline e 19 HSF dos exports conferiram com as âncoras de fonte. Na amostra, rodei `cmp -s` das referências locais com as reconstruções do prefixo H-P1 e de H-S2, ambos sem diferença. As medições e os relatórios registram status de captura e reconstrução zero e comparação exata.

O consolidado contém os mesmos valores dos seis recibos locais e dos seis manifestos versionáveis. Conferi as linhas publicadas de ofertas, eventos, bytes, tempo, RSS e staging, além do total de 1.893.702 ofertas. Cinco casos têm amostras de blocos alocados em staging. O prefixo CAP-06 terminou antes de começar a amostragem e está registrado sem valor. A amostragem periódica fornece um máximo observado. [Medições consolidadas](../benchmarks/regen/validation-results.json)

Conferi também o hash do resultado do ensaio de compilação offline do prefixo e distingui os binários de cache isolado, cujos SHA-256 diferem dos executáveis pinados. O ensaio de limite imposto de tamanho de arquivo registra falha sem publicação normal. A aferição do limite é operacional e local.

As duas execuções HSF integrais usam ingresso confiável e produzem evidências de escrita e commit. Conferi os dois traços completos e a política. Nenhum oferece replay ou pede respostas, e ambas as políticas têm respostas desativadas. O contrato v2 comporta esses registros, a fixture dirigida de REGEN exercita respostas e os oráculos anteriores de 2.4/2.5 sustentam a cobertura de replay. O prefixo de 65.536 ofertas tem finalidade técnica e o HSF 16×16 é exploratório.

## Nove critérios de capacidade

| Critério | Parecer no escopo auditado |
| --- | --- |
| 1. Recursos | Pilotos locais executados. Limites operacionais do conjunto integral ainda pendentes. |
| 2. Retenção | Capacidade, prazo e restauração em destino durável seguem sem evidência. |
| 3. Reconstrução | Igualdade de bytes nos pilotos pinados. A portabilidade de ambiente segue condicionada. |
| 4. Artefatos obrigatórios | HSF comparado aos arquivos preservados no ambiente. CAP-06 comparado a referências locais reconstituídas com os hashes publicados. A disponibilidade durável do universo obrigatório segue pendente. |
| 5. Protocolo | Revisão técnica por IA concluída em seu escopo. Aceite científico e decisão do proprietário sobre retenção permanecem pendentes. |
| 6. Retomada | Integridade por execução exercitada nos testes. Recuperação em nova sessão e auditoria incremental do universo integral permanecem pendentes. |
| 7. Zero Additional Cost | Os pilotos usaram o ambiente existente. O envelope permanente de retenção e auditoria ainda precisa ser demonstrado sob a mesma restrição. |
| 8. Auditoria | O custo foi medido por caso. Verificação integral end-to-end, reserva para divergências e recuperação de dependências permanecem pendentes. |
| 9. C07 | A receita e os pins dos pilotos estão fixados. O plano completo anterior à coleta, com inventário, hashes e acesso comprovado, permanece pendente. |

C01–C02 continuam amparadas pelos testes de ordenação, roteamento, reservas e vivacidade dos incrementos anteriores. C03–C05 continuam vinculadas aos oráculos de ingresso, política, replay, revogação, commit e resposta. C06 mantém a comparação de 2.5 com um modelo independente, pois REGEN reproduz o próprio simulador. C07 permanece incompleto para a campanha. C08 tem evidência técnica de validação de limites e falhas, com capacidade durável ainda pendente. A retenção integral continua vigente. B-P2-6-CAP e B-CI01 continuam abertos. Nenhuma coleta da Fase 2.6, alteração de retenção ou autorização para apagar decorre deste parecer. [Gate](../docs/phase1/PHASE2_GATE.md) · [Impedimentos](../BLOCKERS.md)
