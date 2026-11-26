# Evidência da Fase 2.5

A base do motor de eventos é `0c60678206c0be469a940bc5c0469e5f1d28362e`. O código do modelo independente, adaptador e comparadores foi executado em `c034331455373186f498d147df316f73fa1b20d8`, com 47 blobs conferidos. Ferramentas locais Linux x86-64, Rust 1.85.1 e Python 3.12, dependências travadas e execução sem acesso à rede após o cache preparado. [Reprodução e comandos](../verification/README.md) · [Revisão técnica](../reviews/phase2-2.5.md)

## Resultados

- **177 casos dirigidos.** 147 concordâncias de observáveis determinísticos e 30 rejeições esperadas nos dois modelos. Incluem V01–V08, H-N2, as 16 máscaras bidirecionais e casos analíticos de H-S1, H-S2 e H-M1. O diagnóstico textual de erros é preservado para investigação. [Índice e hashes](../verification/records/directed-index.json) · [Amostras brutas](../verification/records/raw-directed-examples.json)
- **20 traços integrais.** Mapas M0–M4, XY e up*/down*, seis mil novecentas e trinta e sete ofertas por execução com carga 0,01 e semente 0, e 175.483 com carga 0,25 e semente 29. A janela de medição conserva 6.314 ou 159.480 ofertas. Foram comparados 15.687.046 eventos ordenados e 1.824.200 estados finais por ID, ao mesmo horizonte, sem divergência de observável. A recontagem por microfase cobre recursos do modelo por ciclos e a reconstrução das duas identidades de conservação usa o ledger observado. [Entradas fixadas](../verification/records/frozen-full-inputs.json) · [Resultados por caso](../verification/records/full-results.json)
- **Cinco testes de dependências.** Incluem 64 combinações de máscara de falhas, roteamento e configuração de respostas em 2×2, desvio em 4×4 e dois ciclos negativos com cadeias fechadas. [Auditoria](../verification/dependency_audit.py)
- **Quatro testes de discriminação e preflight.** Os três mutantes introduzem eixo Y antes de X, efeito sob época obsoleta e capacidade de fila diferente da declarada. O quarto teste demonstra a rejeição antes de construir o planejador. A suíte local também executou 71 testes Rust, 12 testes Python preexistentes, formatação, Clippy, build release e smoke determinístico. [Testes](../verification/mutation_checks.py) · [Infraestrutura CI](../reports/ci-b-ci01.md)

O comparador grava as saídas brutas integrais em NDJSON. Os resultados completos somam vários GiB e podem ser reconstituídos com os arquivos de entrada e as revisões versionadas. O manifesto guarda os SHA-256 dos dois encodings e dos eventos e estados normalizados. A comparação não altera a ordem dos eventos para alinhar os encodings.

| Gate | Evidência executada em 2.5 |
| --- | --- |
| C01 | V02 de 8 e 11 ciclos, ordem de chegadas, round-robin de ejeção, capacidade congelada e precedência de revogação/reset sobre efeito. |
| C02 | Grafo de dependências por recurso, análise do caso mutante serviço→resposta, drenagem dirigida e conservação. A conclusão exige mapas estáticos, serviço finito e consumo ativo. |
| C03 | Replay antes/depois de efeito, janela, escopo de sessão, recusa obsoleta e reset. |
| C04 | Efeitos, respostas e conhecimento separados no log. Perda da rota de volta, fila cheia, censura e atraso de resposta preservam o efeito no destino. |
| C05 | Origem vinculada ao ingresso, alegação divergente, domínio sem regra, fixture de contexto DMA e controle excluído da gramática de dados. |
| C06 | Implementações separadas, 20 traços integrais, logs dirigidos, validação cruzada e oráculos analíticos. A comparação de BookSim alcança a topologia conforme inspeção da fonte primária. |
| C07 | Mapas, janela, cargas e sementes da verificação preservados. Congelamento do plano integral e inferência estatística seguem no preflight e em 2.6. |
| C08 | Geometria, limites de filas, saturação, aritmética adjacente ao máximo, entrada fatal, conservação por estado e censura. O gate também executa os testes existentes de preservação atômica. |

A triagem conserva a primeira entrada de pressão insuficiente, a diferença legítima no posicionamento dos estados finais no fio, a geometria indefinida no modelo independente e a validação de fila ausente no adaptador de consulta. Os oráculos normativos permaneceram fixos. O estudo complementar de BookSim é documental, com commit e pipeline identificados. Os 20 casos integrais cobrem o perfil unidirecional. A escala HSF e a capacidade da campanha inteira seguem em verificação. [Triagem](../verification/records/triage.json) · [Limites computacionais](../docs/phase2/CAPACITY.md)
