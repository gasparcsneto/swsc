# Impedimentos

| ID | Estado | Afeta | Liberação registrada |
| --- | --- | --- | --- |
| B01 | Encerrado em 2026-11-26 | Gate da Fase 2 | O proprietário dispensou o parecer humano para a Fase 2. O parecer humano permanece ausente. Os testes e evidências de C01–C08 continuam exigidos nos incrementos previstos. |
| B02 | Encerrado em 2026-11-26 | Aceite do proprietário | Aceite explícito para o SHA submetido no PR #2. |
| B03 | Encerrado em 2026-11-26 | Base de 2.0 | Base `ed10c892407d699840622884c7a60a32ad896d5d` em main. Verificada a identidade dos 13 caminhos e blobs de Fase 1 com o SHA aceito. |
| B-CI01 | Aberto | Execução remota do SWSC CI | Runner isolado com label `swsc` e variável de habilitação ainda não verificados. Build, testes e smoke executados localmente no bootstrap. Proteções exigidas pelo GitHub continuam bloqueando o merge se o job for obrigatório. [CI](docs/phase2/CI.md) · [Investigação](reports/ci-b-ci01.md) |
| B-P2-6-CAP | Aberto | Campanha integral 2.6 | Subtotal central integral de 148,42 GB, diante de capacidade apenas nominal. Faltam cota líquida, recuperação representativa, custo medido, integração e C07. [Preflight nativo](reports/phase2-native-drive-preflight.md) |
| B-REGEN-DURABLE | Aberto após prova nativa parcial | Retenção e 2.6 | Acesso autenticado, uploads e recuperação local de 1/10 MiB verificados. Faltam qualificação de artefatos representativos, cota efetiva, retomada, recuperação independente e viabilidade operacional. [Evidência](evidence/phase2-native-drive.md) |
| B-NATIVE-MATERIALIZE | Aberto | P1 de 100 MiB, P2/P3 e Modo B | O conector retornou referência para 100 MiB. O materializador recusou por limite de 32 MiB. Não há ponte documentada e validada para esse tamanho neste contexto. [Procedimento](docs/phase2/NATIVE-DRIVE.md) |
| B-NATIVE-QUOTA | Aberto | Preflight e persistência da campanha | Perfil nativo autenticado sem cota utilizável, transferência acumulada ou reserva de espaço do SWSC. Os 5 TB permanecem nominais. [Preflight](reports/phase2-native-drive-preflight.md) |
| B-DRIVE-AUTH | Aberto apenas para o fallback Rclone | Rota alternativa | A conexão nativa funcionou. OAuth próprio de escopo mínimo é contingência e não é necessário para repetir as operações nativas já comprovadas. [Runbook](docs/phase2/DRIVE.md) |
| B-REGEN-POLICY | Aberto | Adoção da retenção híbrida | A revisão candidata e o seletor de 640 resultados estão versionados. A retenção integral segue em vigor. A decisão exige aceite explícito por SHA, recuperação comprovada e congelamento C07 antes da coleta. [ADR candidato](docs/phase2/EFF-RETENTION-REVIEW.md) |
| B-GOV-015 | Reconciliado em 2026-11-26 | Proveniência de B01 | A decisão explícita consta da conversa do proprietário e está transcrita com data, contexto e revisão aceita. Não houve parecer humano. [Proveniência](reviews/ISSUE-15-PROVENANCE.md) |

[Registro da decisão](reviews/PHASE2-OWNER-ACCEPTANCE.md)
