# Revisão condicionada e autorização da Fase 2

Esta matriz registra o parecer preliminar do PR #2. A decisão posterior do proprietário autorizou a Fase 2 e dispensou o parecer humano de entrada. O merge dos incrementos segue a política vigente e os critérios técnicos abaixo. [Autorização](../../reviews/PHASE2-OWNER-ACCEPTANCE.md) · [Governança](../../GOVERNANCE.md#gate-de-merge) A evidência de referência é o [PR #2](https://github.com/gasparcsneto/swsc/pull/2), originalmente revisado em `d1dbfb5c36d44bf6f130d19144773e9813021c38`, e o Parecer de Autorização da Fase 2. A descrição do PR identifica o SHA completo do novo pacote submetido. A decisão de entrada cita o SHA aceito no PR #2. Uma alteração posterior requer registrar a revisão efetivamente aceita.

## Matriz de encerramento

“Especificado” indica que existe material para revisão. O fechamento documental requer aceite do revisor humano. A coluna de execução identifica evidência futura exigida no incremento, após autorização.

| Condição | Evidência proposta para fechar a revisão documental | Evidência de execução e responsável |
| --- | --- | --- |
| 1. Eventos simultâneos | Conferir a ordem total, elegibilidade, congelamento de capacidade, tratamento de reset e revogação e recálculo V02. [Eventos](EVENTS.md) | Traços canônicos equivalentes e casos de empate V01/V02. Chief Architect e Verification Engineer, 2.1/2.5. |
| 2. Dependências e progresso | Conferir grafo com canais, buffers, reservas, serviço e resposta. Aceitar hipóteses de progresso e alcance das conclusões. [Dependências](DEPENDENCIES.md) | Verificar rotas e recursos nas configurações suportadas, explorar mapas pequenos e preservar contraexemplos. NoC, Memory e Verification Engineers, 2.2–2.5. |
| 3. Replay obrigatório | Aceitar identidade do contexto, chaves por época e geração, limites de estado e tratamento de reset. [HSF](HSF.md) | Duplicata antes/depois de commit, revogação e reset nunca causa segundo efeito na mesma identidade lógica. Security e Verification Engineers, 2.4. |
| 4. Efeito, resposta e conhecimento | Conferir registros separados e semântica da perda de resposta. [HSF](HSF.md) | Traços de commit com e sem confirmação, inclusive fila de resposta cheia. Memory e Security Engineers, 2.3/2.4. |
| 5. Proveniência | Conferir que apenas a porta e seu contexto protegido vinculam identidade e delegação. [HSF](HSF.md) | Alegações divergentes, entrada sem vínculo e DMA fora da delegação nunca ampliam direitos. Security e Rust OS Engineers, 2.4. |
| 6. Modelo independente | Aceitar implementação separada por ciclos e contrato de intercâmbio, sem compartilhamento de motor, roteamento ou arbitragem. [Protocolo](PROTOCOL.md) | Publicar código independente e diferenças por cenário. BookSim é referência complementar. Verification e RTL Engineers, 2.5. |
| 7. Pré-registro | Conferir definições de mapas, cargas, sementes, janelas, denominadores, comparações, inferência e refutação. [Protocolo](PROTOCOL.md) | Fixar versões e hash das entradas antes da coleta. Publicar resultados brutos e desvios do protocolo. Chief Architect, Verification, Semiconductor Researcher e Physical Design Engineer, 2.6. |
| 8. Limites e contabilidade | Conferir casos inválidos, limites, agregados, overflow, saturação, censura e invariantes. [Protocolo](PROTOCOL.md) | Exercitar limites e valores adjacentes, diagnósticos e atualização atômica dos resultados. Verification Engineer e autores dos módulos, 2.0–2.5. |

As oito condições tiveram aceite documental. A execução continua vinculada aos incrementos aplicáveis. A revisão técnica deve associar a cada linha sua evidência, o resultado e eventuais objeções impeditivas.

## Incrementos e critérios de aceitação

Cada incremento terá sua própria branch, PR, conjunto de testes, relatório de execução e aceite registrado. Os nomes abaixo são planejados. Cada branch partirá de uma revisão que contenha os pré-requisitos aceitos, registrada no PR. A integração segue o [gate de merge](../../GOVERNANCE.md#gate-de-merge).

| Incremento e branch | Pré-requisito e entrega | Testes e aceite verificável |
| --- | --- | --- |
| 2.0 · `phase2/2.0-infra` | Após autorização. Toolchain Rust fixada, lockfile, configuração e versões dos esquemas, manifesto de reprodução e CLI para validar esquema e publicar artefatos. | Executar formatação, lint e testes com dependências travadas. Validar configuração positiva, inválida e fora de limite, repetição canônica e preservação de arquivo anterior após erro. Publicar comandos, ambiente, fixtures e hashes. |
| 2.1 · `phase2/2.1-engine` | 2.0 aceito. Agenda, transições, filas, reservas, desempates e contabilidade por ID. | Comparar traços manuais de simultaneidade, fila cheia, overflow e horizonte. Passar os casos do contrato de eventos aplicáveis. Publicar divergências com primeiro ciclo/ID. |
| 2.2 · `phase2/2.2-noc` | 2.1 aceito. XY, up*/down*, mapas de falha estáticos e alcançabilidade. | Conferir distâncias Manhattan, partição e desvio V01–V04, caminhos inválidos, enumeração dos mapas de links 2×2 e dependências de rede. Publicar mapa, matriz de alcance, ciclos encontrados ou hipóteses adotadas para aciclicidade. |
| 2.3 · `phase2/2.3-memory` | 2.2 aceito. Scratchpad por proprietário, serialização e resposta com recursos finitos. | Passar V07, escrita seguida de leitura, concorrência, acesso parcial fora de faixa e perda de resposta após efeito. Conferir limites de armazenamento e dependências dos recursos introduzidos. |
| 2.4 · `phase2/2.4-hsf` | 2.3 aceito. Ingresso confiável, política, revogação, replay obrigatório e reset. | Passar V05–V06 ampliados e casos do contrato HSF. Zero efeitos proibidos nos casos testados e sucesso do controle autorizado. Verificar resposta com autorização, concorrência, saturação e consumo limitado de estado. |
| 2.5 · `phase2/2.5-verification` | 2.4 aceito. Modelo independente por ciclos, revisão de dependências e ensaios diferenciais. | Cobrir V01–V08 e casos adicionais. Igualdade de traços normalizados nos casos exatos e classificação de qualquer diferença. Publicar independência das implementações, revisões e reprodução. |
| 2.6 · `phase2/2.6-experiments` | 2.5 aceito. Executar pré-registro e produzir relatório final. | Conferir hashes, condições previstas, amostras pareadas, censura, denominadores e saídas. Publicar dados brutos, comandos, análises, resultados nulos e negativos. Revisar o contrato de resultados antes de qualquer trabalho de dashboard. |

## Decisões e responsabilidades pendentes

- Chief Architect e Verification Engineer devem obter parecer independente e aceite do SHA, ratificar os ADRs e pré-registro e verificar os limites de execução. A escolha de versões de toolchain, bibliotecas e BookSim será registrada nos incrementos correspondentes antes de qualquer coleta.
- NoC e Memory Engineers devem validar o grafo com a implementação e os critérios de serviço. A primeira versão usa topologia estática, memória por mensagens e confirmação de melhor esforço. Reconfiguração em voo, retransmissão transparente, coerência e garantias de confirmação requerem outra decisão.
- Security Engineer deve validar a cobertura do perfil abstrato HSF. Identidade de processos Duke, transporte autenticado, provisionamento de chaves, protocolo físico de revogação, IOMMU e auditoria resistente a adulteração ficam para integração posterior.
- RISC-V e Rust OS Engineers mantêm a matriz de compatibilidade e a proveniência das fontes. Boot ABI, núcleo e drivers RV64 serão tratados em fase própria. A confiança entre domínios de hardware permanece uma hipótese de arquitetura.
- RTL Engineer revisará dependências e compatibilidade dos contratos como verificador de interface. RTL, FPGA e extensões RISC-V ficam fora do escopo. Semiconductor Researcher e Physical Design Engineer acompanharão as hipóteses de falha e a interpretação dos resultados. Fabricação, calibração física, seleção industrial e infraestrutura paga requerem outras autorizações.

Não converter ciclos em desempenho físico sem calibração. Resultados limitados sustentam afirmações apenas para o modelo e as condições descritas. Duke OS permanece em leitura. O dashboard depende de validação do contrato de resultados.

## Registro da decisão de entrada

- SHA completo submetido — consultar a descrição do [PR #2](https://github.com/gasparcsneto/swsc/pull/2)
- Parecer humano independente — dispensado pelo proprietário
- Condições documentais C01–C08 — aceitas. Evidência executável por incremento
- Aceite explícito, data e escopo — [registro](../../reviews/PHASE2-OWNER-ACCEPTANCE.md)
- Primeiro incremento autorizado — 2.0
