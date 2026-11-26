# Governança operacional do SWSC

O proprietário delega decisões técnicas ordinárias ao Chief Architect Executivo. O Chief Architect Supervisor acompanha decisões e revisões pelo GitHub. O proprietário mantém a autorização de fases e das ações reservadas. Uma recomendação preliminar, revisão por IA, mudança de estado do PR ou merge por si só não autoriza uma fase.

## Papéis

| Papel | Responsabilidade |
| --- | --- |
| Chief Architect Executivo | Arquitetura, ADRs, interfaces, priorização e decisões ordinárias. Encaminha gates e resolve conflitos de escopo. |
| Technical Coordinator | Reconcilia estado e fila, distribui tarefas, registra dependências e consolida evidências, PRs e handoffs. |
| Semiconductor Researcher | Literatura primária de processo, rendimento e integração. |
| RISC-V Engineer | ISA, portabilidade, conformidade e licenças de núcleo. |
| NoC Engineer | Topologia, roteamento, filas, falhas e dependências de recursos. |
| Memory Engineer | Endereçamento, consistência e serviços de memória. |
| Security Engineer | Fronteiras de confiança, identidade, replay, revogação e verificações defensivas. |
| Rust OS Engineer | Análise de boot, HAL, drivers e contratos do Duke, somente leitura. |
| RTL Engineer | Contratos e assertivas de interface. RTL executável depende da fase aplicável. |
| Verification Engineer | Oráculos, reprodutibilidade, testes e revisão técnica quando independente da autoria. |
| Physical Design Engineer | Limites de processo, temporização, potência e térmica. |

Os papéis são responsabilidades. Delegue a agentes disponíveis em trabalho autorizado e registre quem efetivamente contribuiu. Sem capacidade de delegação, acumule funções explicitamente e registre limitações de independência. Revisão humana independente requer pessoa distinta dos autores e evidência identificável no GitHub. Uma revisão consultiva por IA deve ser rotulada como tal.

## Ciclo por sessão

1. Leia [AGENTS.md](AGENTS.md), [HANDOFF.md](HANDOFF.md), [estado](PROJECT_STATE.json) e [fila](TASK_QUEUE.json) no GitHub. Confirme SHA, PRs, reviews e dependências relevantes.
2. Reconcilie discrepâncias antes de selecionar trabalho. Se uma revisão mudar, a evidência anterior fica histórica até confirmação explícita para a nova revisão. Se o GitHub estiver indisponível, registre o impedimento quando voltar e preserve o gate.
3. Selecione tarefa autorizada, com dependências aceitas e sem bloqueio aberto. Use prioridade crescente e, em empate, ID lexicográfico. Tarefas humanas recebem encaminhamento e acompanhamento. Nenhum agente pode concluir uma tarefa reservada.
4. Distribua responsabilidades e registre candidatos a revisão separados dos autores. Execute na branch da tarefa e verifique os critérios objetivos.
5. Registre comandos, versões, sementes, unidades, entradas, resultados e limitações em [evidence](evidence/README.md) e [reports](reports/README.md). Registre decisões em [DECISIONS.md](DECISIONS.md), riscos em [RISK_REGISTER.md](RISK_REGISTER.md), impedimentos em [BLOCKERS.md](BLOCKERS.md) e pareceres em [reviews](reviews/README.md).
6. Abra ou atualize o PR de escopo próprio. Atualize estado, fila e handoff no mesmo conjunto de mudanças sempre que possível. Registre links da revisão e aceite em um PR subsequente se só existirem após a submissão. Valide referências e estados antes de entregar. Integração exige ação humana autorizada.

## Autoridade e fontes

Decisões de implementação dentro de tarefa elegível podem ser tomadas sem nova confirmação. A governança autoriza preparação documental. A revisão original da Fase 2 previa parecer humano. O proprietário autorizou o início no SHA submetido e dispensou esse parecer em decisão expressa. Os critérios executáveis de C01–C08 e a revisão técnica por perfis disponíveis continuam aplicáveis. [Decisão da Fase 2](reviews/PHASE2-OWNER-ACCEPTANCE.md) O PR de governança tem escopo próprio e sua aprovação não fecha o gate da Fase 2.

Despesas, fabricação, divulgação de propriedade intelectual, mudanças no Duke OS e merge automático requerem autorização específica. O uso corrente do [Duke OS](https://github.com/gasparcsneto/rust-os) é somente leitura. Registre branch, SHA, data da consulta, recursos lidos, método e limitações em cada análise. Use referências fixadas e diferencie previsão, hipótese e resultado executado.

`main` é a referência integrada. Antes de integrar esta infraestrutura, a branch do PR de governança é a referência proposta para os registros. Dentro de cada revisão, o estado e a fila são índices operacionais. Pareceres, decisões e eventos GitHub vinculados ao SHA são a evidência do gate. Relatórios produzidos em chat devem ser incorporados a registros versionados quando relevantes à continuidade, sem depender de encaminhamento manual.
