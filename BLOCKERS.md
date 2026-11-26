# Impedimentos

| ID | Estado | Afeta | Liberação registrada |
| --- | --- | --- | --- |
| B01 | Encerrado em 2026-11-26 | Gate da Fase 2 | O proprietário dispensou o parecer humano para a Fase 2. O parecer humano permanece ausente. Os testes e evidências de C01–C08 continuam exigidos nos incrementos previstos. |
| B02 | Encerrado em 2026-11-26 | Aceite do proprietário | Aceite explícito para o SHA submetido no PR #2. |
| B03 | Encerrado em 2026-11-26 | Base de 2.0 | Base `ed10c892407d699840622884c7a60a32ad896d5d` em main. Verificada a identidade dos 13 caminhos e blobs de Fase 1 com o SHA aceito. |
| B-CI01 | Aberto | Execução remota do SWSC CI | Runner isolado com label `swsc` e variável de habilitação ainda não verificados. Build, testes e smoke executados localmente no bootstrap. Proteções exigidas pelo GitHub continuam bloqueando o merge se o job for obrigatório. [CI](docs/phase2/CI.md) · [Investigação](reports/ci-b-ci01.md) |
| B-P2-6-CAP | Aberto após piloto SCES | Campanha integral 2.6 | O subtotal parcial histórico é 148,42 GB. O SCES mediu tempos iniciais e custo por objeto. Faltam cota, lote representativo, staging de produção, auditoria, recuperação independente e congelamento C07. A retenção integral segue vigente. [Preflight SCES](reports/phase2-sces-preflight.md) |
| B-REGEN-DURABLE | Aberto após piloto SCES | Retenção e 2.6 | Objetos cifrados e manifesto foram publicados, recuperados e verificados no Drive em piloto sintético. A recuperação usou um CAS vazio em outra sessão POSIX da mesma VM. Faltam capacidade efetiva, limites, custódia recuperável e nova VM sob Zero Additional Cost. [Evidência SCES](evidence/phase2-sces.md) |
| B-DRIVE-AUTH | Aberto | Qualificação do Google Drive | Consentimento OAuth fresco de escopo drive.file, pasta exclusiva criada pelo mesmo cliente, chave privada e cota efetiva ainda ausentes. O Pi é alternativa operacional a qualificar. [Runbook](docs/phase2/DRIVE.md) |
| B-SCES-QUOTA | Aberto | Capacidade e carga de produção SCES | 5 TB são nominais. O conector exposto carece de cota residual e controle de retomada de bytes. Confirmar capacidade residual, regras aplicáveis, limites de operações e desempenho sustentado dentro das cotas. O limite de materialização de 32 MiB continua vigente. [Preflight](reports/phase2-sces-preflight.md) |
| B-SCES-RECOVERY | Aberto | Qualificação independente SCES | Demonstrar restauração integral numa VM de outra sessão autorizada, usando índice, recibos ou âncoras privadas e chave recuperada de custódia separada. Exercitar um lote representativo e registrar integridade e espaço. [Contrato](docs/phase2/SCES.md) |
| B-REGEN-POLICY | Aberto | Adoção da retenção híbrida | A revisão candidata e o seletor de 640 resultados estão versionados. A retenção integral segue em vigor. A decisão exige aceite explícito por SHA, recuperação comprovada e congelamento C07 antes da coleta. [ADR candidato](docs/phase2/EFF-RETENTION-REVIEW.md) |
| B-GOV-015 | Reconciliado em 2026-11-26 | Proveniência de B01 | A decisão explícita consta da conversa do proprietário e está transcrita com data, contexto e revisão aceita. Não houve parecer humano. [Proveniência](reviews/ISSUE-15-PROVENANCE.md) |

[Registro da decisão](reviews/PHASE2-OWNER-ACCEPTANCE.md)
