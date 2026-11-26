# Revisão técnica por IA · Drive nativo

Parecer separado da execução do piloto. Conferi os dois arquivos de referência do supervisor materializados e os dois artefatos sintéticos produzidos pelo Codex e baixados após o upload. Usei `stat` para o tamanho, `sha256sum` para o conteúdo e `cmp` para cotejar cada artefato baixado com sua fonte local. Toda a verificação deste parecer foi local. [Preflight](../reports/phase2-native-drive-preflight.md)

| Arquivo materializado | Bytes | SHA-256 calculado na revisão | Verificação |
| --- | ---: | --- | --- |
| `swsc-test-1MiB.bin` | 1.048.576 | `0a3ce9f4e894ee5b730b72ff67b2455bf9f50526cd9334fdef24ab030b53be67` | Hash local da referência recebida |
| `swsc-test-10MiB.bin` | 10.485.760 | `7b90a8bd1ae6aa6932e660b87a2088901b2b47f87745e5884ae3eb307e5136a9` | Hash local da referência recebida |
| `swsc-codex-20261126-native-a-1MiB.bin` | 1.048.576 | `b5fe43cbed697a0ddbfc9b7a43ca2af588019bbc4b1239fccbb59fd79cf24244` | Igual à fonte e ao SHA-256 esperado |
| `swsc-codex-20261126-native-a-10MiB.bin` | 10.485.760 | `01d9bac79e64138b2b47b56b7c9631dc264ab07762c0f163a59776209f64a613` | Igual à fonte e ao SHA-256 esperado |

As duas comparações integrais do Codex retornaram código zero. Cada hash do supervisor identifica a cópia materializada. A conferência da proveniência dessas duas referências exigiria o hash emitido pelo supervisor antes da transferência ou uma cópia-fonte separada. [Preflight](../reports/phase2-native-drive-preflight.md)

## Alcance do aceite

A evidência sustenta leitura, escrita e verificação integral de dois arquivos sintéticos no percurso nativo observado. O arquivo de 100 MiB alcançou a etapa de referência, e o executor recusou a materialização pelo teto informado de 32 MiB. Seu SHA-256 local continua ausente. Esse teto caracteriza o materializador testado. Cota residual, vazão sustentada, retomada, restauração por referência intermediada e recuperação em sessão ou máquina independente permanecem sem validação. [Medições e limitações](../reports/phase2-native-drive-preflight.md)

Recomendo aceitar o ensaio parcial do Modo A com os tamanhos comprovados. A qualificação do backend e a autorização de uso da estrutura de produção permanecem pendentes. Preserve a retenção integral, B-REGEN-DURABLE, B-P2-6-CAP e o gate C07. [Impedimentos](../BLOCKERS.md) · [Política de armazenamento](../docs/phase2/STORAGE.md)
