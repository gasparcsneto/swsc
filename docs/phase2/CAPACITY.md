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

- A verificação 2.5 foi integrada após a comparação dos 20 traços integrais, casos dirigidos, auditoria de recursos e testes negativos. [Evidência](../../evidence/phase2-2.5.md)
- P2-CAP-HSF demonstrou o perfil de segurança em fluxo com H-S2 de alta carga. A saída HSF v2 mantém commits, respostas, confirmações e contabilidade separada. [Evidência](../../evidence/phase2-hsf-cap.md)
- A decisão P2-STORAGE fixa o arquivo sem perdas por execução, com dados originais recuperáveis e verificados por SHA-256. [ADR](STORAGE.md)
- P2-PREFLIGHT verificou os lotes v2, as contagens por semente e o orçamento de armazenamento. O envelope compactado estimado supera o volume observado. A campanha 2.6 aguarda uma capacidade durável demonstrada, orçamento de auditoria e retomadas e o plano C07 congelado. [Impedimento](../../BLOCKERS.md) · [Preflight](../../reports/phase2-preflight.md)

Use os recursos disponíveis sob Zero Additional Cost e preserve mapas, cargas, sementes, denominadores e critérios de aceitação. Métricas computacionais registradas se aplicam ao ambiente de validação do simulador. [Política](../../GOVERNANCE.md#zero-additional-cost)
