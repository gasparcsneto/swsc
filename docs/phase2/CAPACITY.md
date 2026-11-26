# Capacidade para a comparação e a campanha

O baseline da Fase 2.4 limitava a coleta em memória a 65.536 ofertas e mantinha caminhos, eventos, estados e serialização em memória. O pré-registro prevê casos que excedem esse teto. A semente 29, carga 0,25, gera 175.483 ofertas em 8×8 e 703.522 em 16×16. Pré-processe cada semente e confronte os hashes antes da coleta. [Contagem de volume](../../evidence/phase2-volume-preflight.md) · [Protocolo](../phase1/PROTOCOL.md)

| Incremento | Resultado integrado |
| --- | --- |
| CAP-01 | Perfil reproduzível do motor original com tempo, RSS, alocações e custo da serialização canônica. [Benchmark](../../benchmarks/cap01/RESULTS.md) |
| CAP-02 | Rotas imutáveis compartilhadas por par dirigido no mapa e modo fixados. Preserva caminho, desempates, falhas e contabilidade. [Evidência](../../evidence/cap-02.md) |
| CAP-03 | Traços e resultados versionados em fluxo, com estado ativo preservado até o horizonte, ordem, identidade, contagem e duas verificações de hash. Publicação atômica após validação. [Evidência](../../evidence/cap-03.md) |
| CAP-04 | Arena de rotas compacta com dados contíguos, redução de alocações e equivalência byte a byte. [Evidência](../../evidence/cap-04.md) |
| CAP-05 | Retomada de campanha por execução verificada e imutável. Uma execução interrompida reinicia no ciclo zero. [Retomada](RESUME.md) |
| CAP-06 | Cinco casos repetidos, cobrindo os quatro volumes solicitados. Três contagens de traços integrais pré-registrados e uma contagem de prefixo técnico. O teste pareado no prefixo conferiu eventos, estados por ID, ordem, censura e contabilidade. A fixture HSF pareada conferiu os casos de política e replay nela modelados. [Evidência](../../evidence/cap-06.md) |

## Próximos gates

- O incremento 2.5 está elegível para implementar o modelo independente por ciclos e executar as comparações exigidas. O aceite requer V01–V08, casos adicionais e contraprovas, revisão das dependências e igualdade nos casos exatos, com diferenças classificadas e reprodução publicada. [Gate de Fase 2](../phase1/PHASE2_GATE.md)
- Para liberar a campanha 2.6, a tarefa P2-CAP-HSF precisa demonstrar equivalência entre coletor e fluxo para os observáveis de memória, política, replay, revogação, reset, respostas e conhecimento do solicitante. O preflight inclui H-S2 em alta carga, o orçamento de RAM, espaço, tempo e retomada para as 30 sementes e 9.600 execuções principais, além de hashes, multiplicidades e dos critérios do protocolo. A campanha permanece bloqueada até o aceite de 2.5 e do preflight. [Impedimento](../../BLOCKERS.md) · [Fila](../../TASK_QUEUE.json)

Use os recursos disponíveis sob Zero Additional Cost e preserve mapas, cargas, sementes, denominadores e critérios de aceitação. Métricas computacionais registradas se aplicam ao ambiente de validação do simulador. [Política](../../GOVERNANCE.md#zero-additional-cost)
