# SWSC · Fase 1 — pesquisa e arquitetura

Proposta para revisão. A base documental é o [commit fundador do SWSC](https://github.com/gasparcsneto/swsc/tree/5caaad86d39e8996ace37937f7f10184316593f2). O Duke OS foi examinado em leitura estática, com árvore e referências fixadas em [05fc5e2115f6b506ffa6c051740634510d1e12a4](https://github.com/gasparcsneto/rust-os/tree/05fc5e2115f6b506ffa6c051740634510d1e12a4), ponta observada da branch `claude/modest-pascal-vy8p8k`. A referência de curto prazo é uma malha simulada em Rust com scratchpads, isolamento por domínio e aplicação de política nos adaptadores. A viabilidade industrial e a integração com o kernel são investigações separadas do simulador.

## Entregáveis e responsabilidades

| Perfis de [ROLES.md](../../agents/ROLES.md) | Entrega e responsabilidade de revisão |
| --- | --- |
| Chief Architect | Este parecer, escopo, encadeamento dos ADRs, resolução de inconsistências e coordenação do gate. |
| Semiconductor Researcher e Physical Design Engineer | [Integração física e industrial](PHYSICAL.md). Evidência de processo, rendimento, empacotamento, potência e térmica. |
| RISC-V Engineer e Rust OS Engineer | [Duke OS, requisitos RV64 e matriz](DUKE.md). Evidência de portabilidade, ABI, dispositivos, ferramentas e licenças. |
| NoC Engineer e Memory Engineer | [Rede e memória](NOC.md). ADRs de roteamento e scratchpad, dependências, ordenação e hipóteses. |
| Security Engineer | [HSF e contrato com NSF](SECURITY.md). ADR da raiz de confiança, mediação, modelo adversarial, revogação e DMA. |
| RTL Engineer e Verification Engineer | [Oráculos, verificação e critérios](VERIFICATION_PLAN.md). Contratos de interface para RTL futuro e comparação independente. |
| Chief Architect, com revisão dos perfis acima | [Especificação do simulador](SIMULATOR.md). ADR de Rust, semântica de eventos e medições reprodutíveis. |

A autoria foi distribuída por frente de pesquisa e reunida em um PR de arquitetura para revisão conjunta. O perfil Verification Engineer participou da autoria. O parecer independente exigido pelo projeto cabe a um revisor distinto dos autores.

## Decisões em revisão

O ADR-001 seleciona Rust e eventos discretos no host. Os ADRs de NoC e memória selecionam malha XY como controle, up*/down* como candidato para mapas estáticos e scratchpads com troca explícita de mensagens. O ADR-004 propõe raiz de política protegida e aplicação nos adaptadores, com o NSF do Duke como consumidor de resultados e sinais de auditoria. Para RV64, a plataforma de emulação padronizada é o primeiro alvo de um estudo de portabilidade posterior. A seleção de núcleo, produto físico ou microarquitetura de roteador exige decisões próprias. A cadeia de evidência é código Duke e especificações ratificadas para a porta, experiências reproduzíveis para o simulador e dados de processo e empacotamento para a implementação física.

## Protocolo experimental proposto

As hipóteses H-N1–H-N3 e H-M1 constam no [ADR de rede e memória](NOC.md). A hipótese H-P1 vincula distribuição de falhas, alcançabilidade e capacidade útil no [estudo de integração física](PHYSICAL.md). Fixar os mapas e as cargas antes das execuções, incluindo malha intacta, corte que admite desvio, falhas esparsas e agrupadas e uma partição. Registrar as amostras pareadas por mapa e semente, o efeito e o intervalo de confiança de 95% por reamostragem pareada de sementes, com pelo menos 30 sementes para as condições estocásticas iniciais. Execuções determinísticas de casos mínimos exigem igualdade exata. Reportar dados brutos, censura, resultados nulos e negativos. Fixar a janela e os denominadores conforme a especificação.

| Hipótese adicional | Controle, métrica e possibilidade de refutação |
| --- | --- |
| H-S1 · Mediação distribuída | Reproduzir um traço fixo com operações válidas, fora da delegação, identidade alegada incompatível, DMA sem delegação e época antiga. Na malha intacta sem saturação, o controle sem política deve entregar ao menos a operação estruturalmente válida fora da delegação. Com HSF, exigir zero efeitos fora da delegação ou da época e entrega do controle autorizado. Um efeito proibido refuta a hipótese para o cenário. Publicar tentativas, entregas, efeitos por classe e justificativas. |
| H-S2 · Custo no modelo | Reexecutar o mesmo fluxo inteiramente autorizado e isolado com HSF e sem política. A diferença de latência é a soma das demoras configuradas nas duas verificações quando ambas têm capacidade disponível. Um resíduo diferente de zero refuta o modelo de atraso do caso. Sob carga, medir delta de p50/p95/p99 e vazão e reportar dispersão. Custos físicos de criptografia e revogação distribuída requerem outra campanha. |

## Inventário e método de verificação documental

A matriz do Duke referencia caminhos no commit fixado. Os registros de fontes externas estão nos documentos de [plataforma](DUKE.md), [rede e memória](NOC.md), [segurança](SECURITY.md) e [integração industrial](PHYSICAL.md), com vínculo entre evidência e limites. Evidência de fabricante, especificações normativas, publicações experimentais e inferências de projeto têm alcances distintos. Busca bibliográfica e leitura estática não comprovam novidade, liberdade de operação, conformidade de plataforma ou desempenho. Tratar patentes e licenças de núcleo, firmware, drivers e dependências como diligência pendente antes da seleção correspondente.

A recuperação documental usou operações de leitura GitHub equivalentes a `GET /repos/{owner}/{repo}/branches/{branch}`, `GET /repos/{owner}/{repo}/git/trees/{ref}?recursive=1` e `GET /repos/{owner}/{repo}/contents/{path}?ref={ref}`. O conector foi usado porque o acesso Git direto no ambiente falhou no proxy. Consultas de literatura usaram catálogos de autores, editoras, órgãos normativos e fabricantes. Não houve execução de Duke, QEMU, BookSim, simulador SWSC ou ferramentas RTL. Os resultados numéricos apresentados como valores de oráculo são previsões analíticas.

## Gate para a Fase 2

Cada uma das cinco condições abaixo é obrigatória. O gate está pendente de revisão e aceite explícito do proprietário.

1. **Rastreabilidade.** Conferir as revisões fixadas, abrir os caminhos de evidência da matriz Duke–SWSC e validar as fontes que sustentam cada decisão. Marcar lacunas e separar requisitos de integração posterior.
2. **ADRs.** Aceitar ou revisar Rust, rede, memória e confiança. Fixar o escopo da mudança topológica estática, a ordem de eventos, o efeito protegido e o tratamento de respostas e replay para a primeira entrega. Atribuir responsável a cada pendência adiada.
3. **Especificação e experimento.** Aceitar o esquema de entrada e saída, unidades, contabilidade e casos V01–V08. Verificar que cada hipótese tem controle, estímulo, observável e critério de refutação. Aprovar critérios de alinhamento ou o modelo por ciclos alternativo para comparação independente.
4. **Revisão independente.** Registrar parecer de pessoa distinta dos autores. Recalcular pelo menos os casos de saltos/latência, corte com desvio e revogação concorrente. Resolver objeções impeditivas e registrar decisões de adiamento.
5. **Autorização.** Registrar decisão explícita do proprietário para implementar a Fase 2 no SWSC. Os resultados do simulador e sua comparação independente são critérios de saída da Fase 2.

## Pendências por responsável

| Responsáveis | Decisão ou evidência que falta |
| --- | --- |
| Chief Architect e Verification Engineer | Revisão independente, aceite do protocolo experimental, versões do toolchain e BookSim para as execuções futuras. |
| NoC Engineer e Memory Engineer | Validação de dependências de filas e serviço, recursos para respostas, protocolo de reconfiguração e limite de eventual coerência. |
| Security Engineer | Modelo de identidade de processo, mediação de todos os caminhos físicos, chaves, proteção do transporte, replay persistente, partição da autoridade e auditoria confiável. |
| RISC-V Engineer e Rust OS Engineer | Boot ABI, seleção e licença do núcleo, perfil ISA, ambiente de testes e integração do driver em fase própria. |
| RTL Engineer | Mapeamento de interface, formalização, CDC e síntese em fase própria. |
| Semiconductor Researcher e Physical Design Engineer | Dados industriais e PDK, rendimento composto, parâmetros de potência/térmica e envelopes de validação. |
