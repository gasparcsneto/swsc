# Qualificação científica delimitada do armazenamento SCES

## Proveniência e limites

Em 2026-12-03, o titular relatou que o suporte assistido por IA da OpenAI considerou a matriz abaixo consistente com as orientações documentadas do conector. A fonte é o relato do titular. A mensagem integral, o modelo do atendimento e o identificador do caso não foram fornecidos. O relato delimita um piloto sintético em execução interativa, sob as aprovações de escrita e as regras do conector. A autorização de produção e a investigação da recusa histórica continuam pendentes.

| Etapa | Data UTC | Arquivos | Tamanho de cada envelope | Total da etapa | Estado nesta sessão |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | 2026-12-03 | 1 | 1 MiB | 1 MiB | Pré-verificação de escrita pendente |
| 2 | 2026-12-04 | 3 | 5 MiB | 15 MiB | Fora desta sessão, condicionada à etapa 1 |
| 3 | 2026-12-05 | 5 | 10 MiB | 50 MiB | Fora desta sessão, condicionada à etapa 2 |

O limite acumulado é de nove arquivos e 66 MiB em três dias distintos. Cada etapa exige sucesso integral da anterior, com um arquivo por vez. Os tamanhos da matriz referem-se aos envelopes a transmitir, incluindo cabeçalho e tag. Em recusa, erro ou ambiguidade, interromper envios e verificar o destino apenas em leitura, sem repetir a ação, alterar o arquivo ou trocar a rota para superar a recusa. O escopo corrente alcança somente a etapa 1 em 2026-12-03. O SCES v1 permanece com seu limite de 10 MiB por envelope. A etapa 3 terá de conferir esse limite no arquivo a transmitir. [Contrato SCES](../docs/phase2/SCES.md) · [Diagnósticos anteriores](phase26-sces-encrypted-diagnostics.md)

## Etapa 1 · pré-verificação de 2026-12-03

- O ambiente gerenciado apresentou o provedor Codex Cloud. Esta preparação ocorreu em interação via ChatGPT. O modelo exato não foi exposto pelas ferramentas consultadas.
- A releitura autorizada da pasta de testes em `2026-12-03T17:19:03.800Z` confirmou o ID pinado, o MIME de pasta, `shared=false` e uma única permissão `user/owner`. Nenhuma ACL foi modificada. [Destino previamente autorizado](../docs/phase2/NATIVE-DRIVE.md#retomada-da-investigação)
- Em `2026-12-03T17:20:28.406Z`, o Google Drive estava em `Use my default` e o padrão do ChatGPT era `Allow low-risk actions`. Esse modo admite aprovação automática dependendo do risco da ação. A pré-condição conservadora desta sessão é confirmar que cada escrita pede aprovação, conforme solicitado pelo titular. A leitura oficial não demonstrou esse modo. O titular foi consultado sobre alterar apenas a configuração do Google Drive para o modo que pede antes de gravar. A configuração observada foi preservada e a etapa tem zero invocações de upload até essa confirmação. [Permissões oficiais de apps](https://help.openai.com/en/articles/20001495-managing-app-permissions-in-chatgpt)
- O trabalho realizado usou a sessão, o executor e as ferramentas existentes. Nenhuma despesa, cobrança de API, runner pago ou ampliação de plano foi habilitada.

### Fixture preparada localmente

O arquivo `SWSC-QUALIFICACAO-ETAPA1-SINTETICO-1MiB-20261203T171930Z.bin` tem exatamente **1.048.576 B** em SCES v1, com SHA-256 `349846efcf1cc86974b713ad0c81993ccb95f20826302990bf03c2f5fa71da31`. A fonte inclui 2.048 linhas de tráfego científico totalmente sintético de uma malha 8×8. Distâncias Manhattan e latências artificiais seguem fórmulas determinísticas. Após a parte NDJSON, um preenchimento SHAKE-256 de 1.038.216 B ajusta localmente o tamanho exato do envelope. O cabeçalho da fixture separa as duas regiões e o preenchimento não entra nas métricas científicas.

| Identidade local | Bytes | SHA-256 |
| --- | ---: | --- |
| NDJSON sintético | 202773 | `29d174453b64a3f1735913928e3c61bddda6d13d2b8be8a496202656dabffa97` |
| Bruto completo | 1241007 | `d93b2129a7809ad6f6edcb61c16a2d5f108a68396e7157bc12066c667ebb092d` |
| Frame Zstandard | 1048502 | `14bb93e2e0e1dfa61062eb12fa9a3b352626b923280454cc8a0bf731e09cc1cc` |
| Envelope cifrado | 1048576 | `349846efcf1cc86974b713ad0c81993ccb95f20826302990bf03c2f5fa71da31` |

AES-256-GCM do SCES autenticou o envelope com chave aleatória de laboratório. A abertura e descompressão locais reproduziram o bruto byte a byte. A chave descartável está só no espaço privado da sessão e não integra o GitHub. Essa prova local não é o readback remoto. Se a etapa se tornar elegível, o readback deve comparar o SHA-256 e tamanho, checar o mesmo ID físico, pasta e ACL privada, abrir o envelope obtido com a chave de teste e descomprimir e comparar o bruto integral. Registrar tempos separados de upload e readback, calcular vazão dos bytes efetivos, publicar a resposta sanitizada e preservar IDs privados só no recibo da sessão.

Identidade técnica do executor observada pela ferramenta de estado permaneceu no registro privado do ambiente. Sem invocação, ainda não há resposta de upload, HTTP, ID do novo objeto, latência ou vazão remota. B-SCES-REVIEW permanece aberto para produção. A Fase 2.6 permanece bloqueada com retenção integral, C01–C08, e Duke OS somente leitura. [Avaliação independente da camada de contêineres](../reports/sces-container-layer-local.md)
