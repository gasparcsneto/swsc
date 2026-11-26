# Impedimentos

| ID | Estado | Afeta | Liberação registrada |
| --- | --- | --- | --- |
| B01 | Encerrado em 2026-11-26 | Gate da Fase 2 | O proprietário dispensou o parecer humano para a Fase 2. O parecer humano permanece ausente. Os testes e evidências de C01–C08 continuam exigidos nos incrementos previstos. |
| B02 | Encerrado em 2026-11-26 | Aceite do proprietário | Aceite explícito para o SHA submetido no PR #2. |
| B03 | Encerrado em 2026-11-26 | Base de 2.0 | Base `ed10c892407d699840622884c7a60a32ad896d5d` em main. Verificada a identidade dos 13 caminhos e blobs de Fase 1 com o SHA aceito. |
| B-CI01 | Aberto | Execução remota do SWSC CI | Runner isolado com label `swsc` e variável de habilitação ainda não verificados. Build, testes e smoke executados localmente no bootstrap. Proteções exigidas pelo GitHub continuam bloqueando o merge se o job for obrigatório. [CI](docs/phase2/CI.md) |
| B-P2-6-CAP | Aberto | Campanha integral 2.6 | O fluxo baseline validou traços integrais de 70.156, 175.483 e 703.522 ofertas. H-S2 em 8×8, carga 0,25 e semente 29 requer 175.483 ofertas com HSF. A API coletora do HSF mantém o teto de 65.536. O orçamento de disco, tempo, memória e retomada da campanha de 30 sementes e 9.600 execuções também precisa de verificação. A tarefa P2-CAP-HSF registra os critérios objetivos. [Validação inicial](evidence/cap-06.md) · [Contagem original](evidence/phase2-volume-preflight.md) |
| B-GOV-015 | Reconciliado em 2026-11-26 | Proveniência de B01 | A decisão explícita consta da conversa do proprietário e está transcrita com data, contexto e revisão aceita. Não houve parecer humano. [Proveniência](reviews/ISSUE-15-PROVENANCE.md) |

[Registro da decisão](reviews/PHASE2-OWNER-ACCEPTANCE.md)
