# Impedimentos

| ID | Estado | Afeta | Liberação registrada |
| --- | --- | --- | --- |
| B01 | Encerrado em 2026-11-26 | Gate da Fase 2 | O proprietário dispensou o parecer humano para a Fase 2. O parecer humano permanece ausente. Os testes e evidências de C01–C08 continuam exigidos nos incrementos previstos. |
| B02 | Encerrado em 2026-11-26 | Aceite do proprietário | Aceite explícito para o SHA submetido no PR #2. |
| B03 | Encerrado em 2026-11-26 | Base de 2.0 | Base `ed10c892407d699840622884c7a60a32ad896d5d` em main. Verificada a identidade dos 13 caminhos e blobs de Fase 1 com o SHA aceito. |
| B-CI01 | Aberto | Execução remota do SWSC CI | Runner isolado com label `swsc` e variável de habilitação ainda não verificados. Build, testes e smoke executados localmente no bootstrap. Proteções exigidas pelo GitHub continuam bloqueando o merge se o job for obrigatório. [CI](docs/phase2/CI.md) · [Investigação](reports/ci-b-ci01.md) |
| B-P2-6-CAP | Aberto após o preflight | Campanha integral 2.6 | O ambiente observado tinha 33,77 GB totais e 7,50 GB livres. O envelope de sensibilidade Zstd nível 1 estima 61,88–673,81 GB para as 9.600 execuções principais. A retomada v2 passou. A liberação exige retenção durável demonstrada sob Zero Additional Cost, orçamento end-to-end com auditoria e retomadas e plano C07 integral congelado. [Preflight](reports/phase2-preflight.md) · [P2-REGEN](TASK_QUEUE.json) |
| B-GOV-015 | Reconciliado em 2026-11-26 | Proveniência de B01 | A decisão explícita consta da conversa do proprietário e está transcrita com data, contexto e revisão aceita. Não houve parecer humano. [Proveniência](reviews/ISSUE-15-PROVENANCE.md) |

[Registro da decisão](reviews/PHASE2-OWNER-ACCEPTANCE.md)
