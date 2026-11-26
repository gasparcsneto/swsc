# Parecer técnico da Fase 2.5

Revisão consultiva por IA, separada da autoria das transições do segundo modelo. A revisão de código e execução usa `c034331455373186f498d147df316f73fa1b20d8` sobre a base `0c60678206c0be469a940bc5c0469e5f1d28362e`. A coordenação cotejou 47 blobs do ambiente executado com o GitHub.

| Perfil | Responsabilidade efetivamente exercida |
| --- | --- |
| NoC Engineer | Autoria do transporte por ciclos, roteamento, grafo de recursos e auditoria de reservas. Derivação inicial dos contratos normativos sem consulta ao motor Rust. |
| Security Engineer e Memory Engineer | Autoria das transições de scratchpad, identidade de ingresso, política, revogação e replay do modelo por ciclos, a partir dos contratos. |
| Verification Engineer | Tradução das fixtures para as APIs públicas do motor Rust e emissão dos observáveis, sem autoria ou dependência do modelo Python. |
| Chief Architect Executivo e Technical Coordinator | Fixtures normativas, oráculos, comparador, integração, execução e consolidação dos contraexemplos. |
| Physical Design Engineer | Revisão separada de reservas, ordem e dependências, análise de BookSim e microtestes. Verificou o modo dos traços integrais com 320 auditorias num caso curto, conservação e rejeição antecipada da configuração inválida. |
| RISC-V Engineer e Rust OS Engineer | Revisão separada de independência, limites de perfil, validação de entrada, oráculos e estado de CI. |

As objeções levaram a validação dos campos por perfil, rejeição antes da alocação, oráculos H-N2 e H-S1, testemunhas fechadas de ciclo e auditoria a cada microfase dos traços integrais. O revisor confirmou a recontagem de recursos do segundo simulador. O motor principal é aferido pelos seus registros públicos. O oráculo independente reconstrói a conservação a partir deles.

A comparação cobre as configurações executadas. A nota de BookSim documenta alinhamento de topologia e as condições para ensaio de latência. A preparação científica da campanha e a capacidade do perfil HSF integral seguem na fila. [Resultados](../evidence/phase2-2.5.md) · [BookSim](../reports/phase2-2.5-booksim.md) · [Registro de triagem](../verification/records/triage.json)
