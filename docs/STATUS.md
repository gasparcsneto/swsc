# Status

Os incrementos 2.0–2.5, CAP-01–CAP-06, P2-CAP-HSF, P2-STORAGE e P2-PREFLIGHT estão integrados. O executor em lotes e a contagem dos 9.600 casos principais foram verificados. A coleta 2.6 está bloqueada por capacidade, retenção durável e congelamento C07. [Estado](../PROJECT_STATE.json) · [Fila](../TASK_QUEUE.json) · [Preflight](../reports/phase2-preflight.md)

O piloto P2-REGEN verificou seis reconstruções exatas e publicou os manifestos, a proposta científica e o novo orçamento. O armazenamento durável, o aceite formal de retenção e o congelamento C07 seguem pendentes. [Evidência](../evidence/phase2-regen.md) · [Orçamento](../reports/phase2-regen-budget.md)

Os cinco incrementos técnicos de P2-EFF estão integrados. O P2-PREFLIGHT-V3 tem lote local e sensibilidade provisória. A revisão de retenção permanece candidata, com B-REGEN-DURABLE, B-REGEN-POLICY, B-P2-6-CAP e B-CI01 abertos. [Preflight](../reports/phase2-eff-preflight.md) · [Fila](../TASK_QUEUE.json)

P2-DURABLE-DRIVE passou no piloto local com Rclone e mantém Google Drive como candidato de 5 TB nominais. OAuth, cota efetiva, recuperação remota e liberação de 2.6 seguem pendentes. [Runbook](phase2/DRIVE.md) · [Preflight](../reports/phase2-drive-preflight.md)

SCES v1 reconstruiu controles locais até 1 GiB e um piloto sintético de 11 MiB publicado no Google Drive com envelopes de até 10 MiB. A recuperação fria usou a mesma VM. Cota efetiva, custódia, ambiente separado e orçamento integral continuam pendentes. [Evidência](../evidence/phase2-sces.md) · [Preflight](../reports/phase2-sces-preflight.md)
