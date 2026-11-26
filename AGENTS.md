# Agent operating rules
Read README, ROADMAP, REQUIREMENTS, ARCHITECTURE, THREAT_MODEL and VERIFICATION before work. Use feature branches and PRs; never modify main directly. No paid resources, fabrication, external disclosure or Rust OS changes without owner approval. Distinguish hypotheses, measured results and literature. Record versions, seeds, units, commands and raw results. Never fabricate citations or claim unrun tests passed. Follow the review rules of the applicable phase gate and the current merge policy. Roles are task profiles, not running services; see agents/ROLES.md.

## Retomada operacional

Antes de selecionar tarefas, leia [GOVERNANCE.md](GOVERNANCE.md), [HANDOFF.md](HANDOFF.md), [PROJECT_STATE.json](PROJECT_STATE.json) e [TASK_QUEUE.json](TASK_QUEUE.json) no GitHub. Confirme a revisão dos PRs e a situação dos gates, consultando também os PRs abertos para `main`. Reconcilie registros integrados com propostas ainda em revisão conforme o handoff. Consulte [BLOCKERS.md](BLOCKERS.md) para os requisitos de liberação. Registre a continuidade no PR da tarefa.

## Autorização vigente da Fase 2

O proprietário autorizou a Fase 2 e dispensou o parecer humano de entrada. Consulte a [decisão registrada](reviews/PHASE2-OWNER-ACCEPTANCE.md). A equipe ainda deve executar os testes, documentar limitações e distinguir revisão técnica por IA de parecer humano.


## Desenvolvimento autônomo

Em fase autorizada, os agentes podem desenvolver, testar, revisar, corrigir, integrar PRs elegíveis e reverter mudanças comprovadamente defeituosas por PR. Use o SHA exato, a evidência de verificação e o [gate de merge](GOVERNANCE.md#gate-de-merge). Proteções do GitHub permanecem aplicáveis. A dispensa do parecer humano de entrada da Fase 2 é uma decisão separada.

## Zero Additional Cost

P2-CAP usa somente o ambiente e as ferramentas já disponíveis. Registre qualquer limite que exija orçamento, instalação faturável ou mudança de protocolo. [Governança](GOVERNANCE.md#zero-additional-cost)
