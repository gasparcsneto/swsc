# Impedimentos

| ID | Estado | Afeta | Liberação registrada |
| --- | --- | --- | --- |
| B01 | Encerrado em 2026-11-26 | Gate da Fase 2 | O proprietário dispensou o parecer humano para a Fase 2. O parecer humano permanece ausente. Os testes e evidências de C01–C08 continuam exigidos nos incrementos previstos. |
| B02 | Encerrado em 2026-11-26 | Aceite do proprietário | Aceite explícito para o SHA submetido no PR #2. |
| B03 | Encerrado em 2026-11-26 | Base de 2.0 | Base `ed10c892407d699840622884c7a60a32ad896d5d` em main. Verificada a identidade dos 13 caminhos e blobs de Fase 1 com o SHA aceito. |
| B-CI01 | Aberto | Execução remota do SWSC CI | Runner isolado com label `swsc` e variável de habilitação ainda não verificados. Build, testes e smoke executados localmente no bootstrap. Proteções exigidas pelo GitHub continuam bloqueando o merge se o job for obrigatório. [CI](docs/phase2/CI.md) |
| B-P2-6-CAP | Aberto | Campanha pré-registrada 2.6 | Antes da coleta, demonstrar que as entradas completas cabem em orçamento reproduzível. O adaptador 2.2 limita um run a 65.536 ofertas e 1.048.576 saltos materializados. Revisar capacidade ou incorporar entradas incrementalmente com contabilidade e protocolo preservados. [Limites](docs/phase2/ROUTING.md#limites-de-trabalho) |

[Registro da decisão](reviews/PHASE2-OWNER-ACCEPTANCE.md)
