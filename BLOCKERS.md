# Impedimentos

| ID | Estado | Afeta | Liberação registrada |
| --- | --- | --- | --- |
| B01 | Encerrado em 2026-11-26 | Gate da Fase 2 | O proprietário dispensou o parecer humano para a Fase 2. O parecer humano permanece ausente. Os testes e evidências de C01–C08 continuam exigidos nos incrementos previstos. |
| B02 | Encerrado em 2026-11-26 | Aceite do proprietário | Aceite explícito para o SHA submetido no PR #2. |
| B03 | Encerrado em 2026-11-26 | Base de 2.0 | Base `ed10c892407d699840622884c7a60a32ad896d5d` em main. Verificada a identidade dos 13 caminhos e blobs de Fase 1 com o SHA aceito. |
| B-CI01 | Aberto | Execução remota do SWSC CI | Runner isolado com label `swsc` e variável de habilitação ainda não verificados. Build, testes e smoke executados localmente no bootstrap. Proteções exigidas pelo GitHub continuam bloqueando o merge se o job for obrigatório. [CI](docs/phase2/CI.md) · [Investigação](reports/ci-b-ci01.md) |
| B-P2-6-CAP | Aberto após P2-REGEN | Campanha integral 2.6 | Seis controles passaram, incluindo H-S2 e HSF exploratório. A estimativa central dos 640 brutos candidatos já supera os 7,50 GB livres do preflight, antes de entradas materiais e demais obrigações. Liberação depende de B-REGEN-DURABLE, B-REGEN-POLICY, orçamento end-to-end com retomada e plano C07 congelado. [Gate](evidence/phase2-regen.md) · [Orçamento](reports/phase2-regen-budget.md) |
| B-REGEN-DURABLE | Aberto | Retenção híbrida e 2.6 | Nenhum destino com cota suficiente e restauração em ambiente separado foi demonstrado sob Zero Additional Cost. O disco de trabalho é temporário. Índice auditável, staging e classes A/D/E precisam caber junto das entradas integrais. [Orçamento](reports/phase2-regen-budget.md) |
| B-REGEN-POLICY | Aberto | Adoção da retenção híbrida | O ADR e a proposta foram integrados como material para decisão. A política de preservação integral permanece em vigor. Qualquer mudança requer aceite científico explícito por revisão e aplicação do plano C07 antes da coleta. [Proposta](docs/phase2/REGEN-PROTOCOL-PROPOSAL.md) |
| B-GOV-015 | Reconciliado em 2026-11-26 | Proveniência de B01 | A decisão explícita consta da conversa do proprietário e está transcrita com data, contexto e revisão aceita. Não houve parecer humano. [Proveniência](reviews/ISSUE-15-PROVENANCE.md) |

[Registro da decisão](reviews/PHASE2-OWNER-ACCEPTANCE.md)
