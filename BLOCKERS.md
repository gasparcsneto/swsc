# Impedimentos

| ID | Estado | Afeta | Liberação registrada |
| --- | --- | --- | --- |
| B01 | Encerrado em 2026-11-26 | Gate da Fase 2 | O proprietário dispensou o parecer humano para a Fase 2. O parecer humano permanece ausente. Os testes e evidências de C01–C08 continuam exigidos nos incrementos previstos. |
| B02 | Encerrado em 2026-11-26 | Aceite do proprietário | Aceite explícito para o SHA submetido no PR #2. |
| B03 | Encerrado em 2026-11-26 | Base de 2.0 | Base `ed10c892407d699840622884c7a60a32ad896d5d` em main. Verificada a identidade dos 13 caminhos e blobs de Fase 1 com o SHA aceito. |
| B-CI01 | Aberto | Execução remota do SWSC CI | Runner isolado com label `swsc` e variável de habilitação ainda não verificados. Build, testes e smoke executados localmente no bootstrap. Proteções exigidas pelo GitHub continuam bloqueando o merge se o job for obrigatório. [CI](docs/phase2/CI.md) · [Investigação](reports/ci-b-ci01.md) |
| B-P2-6-CAP | Aberto após pilotos P2-EFF | Campanha integral 2.6 | O codec reduz espaço, e índice, estatística e build passaram no seu escopo técnico. A banda parcial híbrida começa em 2,69 GB diante de 1,82 GB livres na captura. Faltam orçamento integral, acervo durável, ratificação científica, adaptação operacional e C07 congelado. [Preflight provisório](reports/phase2-eff-preflight.md) |
| B-REGEN-DURABLE | Aberto após P2-DURABLE | Retenção híbrida e 2.6 | Overlay local e leitura Git de metadado validados. Nenhum destino com quota suficiente, política de privacidade, prazo e restauração independente a custo adicional zero foi demonstrado. [Relatório](reports/phase2-durable.md) |
| B-REGEN-POLICY | Aberto | Adoção da retenção híbrida | A revisão candidata e o seletor de 640 resultados estão versionados. A retenção integral segue em vigor. A decisão exige aceite explícito por SHA, recuperação comprovada e congelamento C07 antes da coleta. [ADR candidato](docs/phase2/EFF-RETENTION-REVIEW.md) |
| B-GOV-015 | Reconciliado em 2026-11-26 | Proveniência de B01 | A decisão explícita consta da conversa do proprietário e está transcrita com data, contexto e revisão aceita. Não houve parecer humano. [Proveniência](reviews/ISSUE-15-PROVENANCE.md) |

[Registro da decisão](reviews/PHASE2-OWNER-ACCEPTANCE.md)
