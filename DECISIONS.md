# Registro de decisões

| ID | Estado | Decisão e fundamento |
| --- | --- | --- |
| D-GOV-001 | Integrada no PR #3 | GitHub mantém a memória operacional. O estado integrado está em main e revisões abertas ficam em suas branches. Aprovações citam SHA completo para impedir reaproveitamento indevido. |
| D-GOV-002 | Delegação vigente | Chief Architect Executivo decide escolhas ordinárias dentro do escopo autorizado. Technical Coordinator mantém fila, rastreabilidade e handoff. O proprietário mantém o gate de fase. |
| D-GOV-003 | Substituída por D-GOV-007 | O gate inicialmente exigia parecer humano e aceite explícito. A autorização posterior do proprietário definiu a dispensa para a Fase 2. |
| D-GOV-004 | Restrição vigente | Duke somente leitura. Linha de base `claude/modest-pascal-vy8p8k` e `05fc5e2115f6b506ffa6c051740634510d1e12a4`. |
| D-GOV-005 | Integrada no PR #3 | Cada incremento 2.0–2.6 terá branch, PR, testes, critérios de aceitação e evidência próprios. O sucessor depende de aceite registrado do predecessor. |
| D-GOV-006 | Aceite registrado | Em 2026-11-26, o proprietário aceitou a revisão `b1052961d4538c2cd575441279139bef8e757a4a` para o escopo da Fase 2 do SWSC. A dispensa do parecer e a base foram registradas em D-GOV-007. [Registro do aceite](reviews/PHASE2-OWNER-ACCEPTANCE.md) |
| D-GOV-007 | Vigente | O proprietário autorizou a Fase 2 e dispensou o parecer humano para seu ingresso. A base de implementação é `ed10c892407d699840622884c7a60a32ad896d5d`. Os critérios técnicos e a verificação executável dos incrementos permanecem aplicáveis. [Registro do aceite](reviews/PHASE2-OWNER-ACCEPTANCE.md) |
| D-GOV-008 | Vigente | O proprietário delega desenvolvimento, merge e reversão por PR em fases autorizadas. A dispensa humana do PR #4 limita-se à entrada da Fase 2. O [gate de merge](GOVERNANCE.md#gate-de-merge) preserva testes, revisão, evidência e restrições do GitHub. |
| D-GOV-009 | Vigente | 2.0 tecnicamente aceito após reexecução e verificação do SHA do PR #5 e dos blobs integrados. Base conferida em `c5681b6b4b7e86c70215afc3fecd94a624271a29`. [Evidência](evidence/2026-11-26-autonomy.md) |
| D-GOV-010 | Vigente | Aceite técnico e integração de 2.1. Head `747cfc99efed7e678c0089c896c0f1d2e51aa3b5`, commit integrado `c86424f4330742c1e84384dba357a9eb37c88b29`. O 2.2 é elegível. [Evidência](evidence/phase2-2.1.md) |
| D-GOV-011 | Vigente | Aceite técnico do 2.2 no head `fac913aa9c3cfa20608726df318faa976fe3f2cb`, integrado em `b5e5623b3d0546d880fe99f137eb8394faa4dbdb`. A campanha 2.6 depende da validação de capacidade dos cenários completos. [Evidência](evidence/phase2-2.2.md) |
| D-GOV-012 | Vigente | 2.3 aceito e integrado em `cae58ef9d107ea76d2072e9dc82a576f7a1232d5`. P2-CAP antecede 2.5 porque entradas integrais da comparação excedem o limite corrente. [Memória](evidence/phase2-2.3.md) · [Volume](evidence/phase2-volume-preflight.md) |
| D-GOV-013 | Vigente | Aceite técnico do 2.4 no head `f47522398be8699bc92b317b7d6ace5e4b1a5536`, integrado em `a6ed4211f7773c281cc7800bda9770df62140ca1`. HSF exercitado por fixtures da API. P2-CAP está elegível e precede a comparação integral. [Evidência](evidence/phase2-2.4.md) |
| D-GOV-014 | Vigente | Reconciliação da Issue #15 por transcrição da decisão explícita para o gate de entrada da Fase 2. Adotar Zero Additional Cost e programar CAP-01–CAP-06. [Proveniência](reviews/ISSUE-15-PROVENANCE.md) |
| D-GOV-015 | Vigente em 2026-11-26 | O Chief Architect Executivo aceita CAP-01–CAP-06 no escopo inicial validado. A execução íntegra dos traços baseline em fluxo libera o início de 2.5 e mantém seus critérios de aceite. O coletor permanece para HSF e a tarefa P2-CAP-HSF deve demonstrar capacidade e equivalência do perfil em fluxo e orçamento da campanha completa para reconsiderar B-P2-6-CAP. Zero Additional Cost e o protocolo seguem vigentes. [Evidência](evidence/cap-06.md) |

Para novas decisões, acrescente ID, data, autor, estado, alternativas relevantes, evidência, impacto e condição de reconsideração. Preserve histórico de decisões substituídas.
