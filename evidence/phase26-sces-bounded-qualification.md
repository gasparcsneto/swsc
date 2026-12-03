# Qualificação científica delimitada do armazenamento SCES

## Proveniência e limites

Em 2026-12-03, o titular relatou que o suporte assistido por IA da OpenAI considerou a matriz abaixo consistente com as orientações documentadas do conector. A fonte é o relato do titular. A mensagem integral, o modelo do atendimento e o identificador do caso não foram fornecidos. O relato delimita um piloto sintético em execução interativa, sob as aprovações de escrita e as regras do conector. A autorização de produção e a investigação da recusa histórica continuam pendentes.

| Etapa | Data UTC | Arquivos | Tamanho de cada envelope | Total da etapa | Estado nesta sessão |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | 2026-12-03 | 1 | 1 MiB | 1 MiB | Concluída e verificada |
| 2 | 2026-12-04 | 3 | 5 MiB | 15 MiB | Fora desta sessão, condicionada à etapa 1 |
| 3 | 2026-12-05 | 5 | 10 MiB | 50 MiB | Fora desta sessão, condicionada à etapa 2 |

O limite acumulado é de nove arquivos e 66 MiB em três dias distintos. Cada etapa exige sucesso integral da anterior, com um arquivo por vez. Os tamanhos da matriz referem-se aos envelopes a transmitir, incluindo cabeçalho e tag. Em recusa, erro ou ambiguidade, interromper envios e verificar o destino apenas em leitura, sem repetir a ação, alterar o arquivo ou trocar a rota para superar a recusa. O escopo corrente alcança somente a etapa 1 em 2026-12-03. O SCES v1 permanece com seu limite de 10 MiB por envelope. A etapa 3 terá de conferir esse limite no arquivo a transmitir. [Contrato SCES](../docs/phase2/SCES.md) · [Diagnósticos anteriores](phase26-sces-encrypted-diagnostics.md)

## Etapa 1 · pré-verificação inicial do PR #76

- O ambiente gerenciado apresentou o provedor Codex Cloud. Esta preparação ocorreu em interação via ChatGPT. O modelo exato não foi exposto pelas ferramentas consultadas.
- A releitura autorizada da pasta de testes em `2026-12-03T17:19:03.800Z` confirmou o ID pinado, o MIME de pasta, `shared=false` e uma única permissão `user/owner`. Nenhuma ACL foi modificada. [Destino previamente autorizado](../docs/phase2/NATIVE-DRIVE.md#retomada-da-investigação)
- Em `2026-12-03T17:20:28.406Z`, o Google Drive estava em `Use my default` e o padrão do ChatGPT era `Allow low-risk actions`. Esse modo admite aprovação automática dependendo do risco da ação. A pré-condição conservadora desta sessão é confirmar que cada escrita pede aprovação, conforme solicitado pelo titular. A leitura oficial não demonstrou esse modo. O titular foi consultado sobre alterar apenas a configuração do Google Drive para o modo que pede antes de gravar. Na pré-verificação inicial, a configuração foi preservada e houve zero invocações de upload. [Permissões oficiais de apps](https://help.openai.com/en/articles/20001495-managing-app-permissions-in-chatgpt)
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

Identidade técnica do executor observada pela ferramenta de estado permaneceu no registro privado do ambiente. A pré-verificação inicial não produziu resposta ou medições remotas de upload. B-SCES-REVIEW permanece aberto para produção. A Fase 2.6 permanece bloqueada com retenção integral, C01–C08, e Duke OS somente leitura. [Avaliação independente da camada de contêineres](../reports/sces-container-layer-local.md)

## Etapa 1 · execução concluída em 2026-12-03

O titular alterou a configuração do Google Drive. A consulta oficial de `2026-12-03T17:40:18.051Z` confirmou `Always ask` no app, com o padrão global ainda em `Allow low-risk actions`. A sessão usou Codex Cloud interativo via ChatGPT. O envelope previamente preparado foi conferido no disco e autenticado localmente antes da chamada, com o SHA-256 e o bruto fixados acima.

A pré-verificação de `2026-12-03T17:41:23.379Z` confirmou a identidade da mesma pasta de testes, `shared=false` e ACL exclusiva do titular. A listagem completa, concluída em `17:41:23.976Z` UTC, não encontrou homônimo. Houve uma única invocação de escrita pelo conector nativo com o modo `Always ask` ativo. O retorno foi `success=true` e `Action completed.`. A resposta não expôs status HTTP, ID de requisição, identificador separado de aprovação nem modelo exato. O ID técnico do ambiente, o ID do objeto e o ID da pasta foram conservados no recibo privado da sessão.

| Medida | Resultado |
| --- | --- |
| Início e resposta da chamada em UTC | `2026-12-03T17:41:59.203Z` a `2026-12-03T17:42:09.009Z` |
| Tempo da chamada | 9,806 s |
| Tamanho do envelope | 1.048.576 B |
| Vazão útil observada na chamada | 0,102 MiB/s, cerca de 104,4 KiB/s |
| Objeto confirmado em releitura | Mesmo ID, nome, pai e tamanho, `shared=false` e `user/owner` |
| Tempo da releitura com verificação após os metadados | 8,339 s |
| Envelope relido | SHA-256 idêntico e comparação byte a byte |
| Autenticação e recuperação | AEAD SCES aprovado. Bruto de 1.241.007 B, SHA-256 e bytes idênticos ao original |

A vazão é o tamanho do arquivo dividido pelo tempo de parede observado na invocação. Inclui a interação e o processamento que ocorreram nessa chamada e descreve somente este objeto. A releitura baixou o arquivo pelo conector, verificou o envelope completo, abriu o frame com a chave de laboratório e comparou o bruto descomprimido integralmente. Nenhum custo adicional, alteração de ACL ou envio das etapas 2 e 3 ocorreu.

Resposta sanitizada da execução, com referências privadas suprimidas.

```json
{
  "scope": "single_synthetic_sces_stage1",
  "fixture_sha256": "349846efcf1cc86974b713ad0c81993ccb95f20826302990bf03c2f5fa71da31",
  "observed_permissions": {
    "utc": "2026-12-03T17:40:18.051Z",
    "app": "Always ask",
    "global": "Allow low-risk actions",
    "found": true,
    "isError": false
  },
  "local_pin_check": {
    "sha256": "349846efcf1cc86974b713ad0c81993ccb95f20826302990bf03c2f5fa71da31",
    "bytes": 1048576,
    "frame_sha256": "14bb93e2e0e1dfa61062eb12fa9a3b352626b923280454cc8a0bf731e09cc1cc",
    "raw_sha256": "d93b2129a7809ad6f6edcb61c16a2d5f108a68396e7157bc12066c667ebb092d",
    "raw_bytes": 1241007,
    "local_aead": true,
    "utc": "2026-12-03T17:41:21.308332+00:00",
    "prior_local_upload_attempt_marker_absent": true
  },
  "destination_preflight": {
    "utc": "2026-12-03T17:41:23.379Z",
    "isError": false,
    "idMatches": true,
    "folderMime": "application/vnd.google-apps.folder",
    "shared": false,
    "acl": [
      [
        "user",
        "owner",
        null
      ]
    ],
    "ok": true,
    "listCheckedAt": "2026-12-03T17:41:23.976Z",
    "complete": true,
    "names": 0,
    "entryCount": 12
  },
  "native_upload": {
    "start": "2026-12-03T17:41:59.203Z",
    "end": "2026-12-03T17:42:09.009Z",
    "elapsed_ms": 9806,
    "outcome": "uploaded",
    "http_status": null,
    "response": {
      "structuredContent": {
        "accepted_input": "file_uri",
        "success": true,
        "id": "[referência privada suprimida]",
        "title": "SWSC-QUALIFICACAO-ETAPA1-SINTETICO-1MiB-20261203T171930Z.bin",
        "file_name": "SWSC-QUALIFICACAO-ETAPA1-SINTETICO-1MiB-20261203T171930Z.bin",
        "mime_type": "application/octet-stream",
        "url": "[referência privada suprimida]",
        "parent_id": "[referência privada suprimida]",
        "structuredContent": {
          "accepted_input": "file_uri",
          "success": true,
          "id": "[referência privada suprimida]",
          "title": "SWSC-QUALIFICACAO-ETAPA1-SINTETICO-1MiB-20261203T171930Z.bin",
          "file_name": "SWSC-QUALIFICACAO-ETAPA1-SINTETICO-1MiB-20261203T171930Z.bin",
          "mime_type": "application/octet-stream",
          "url": "[referência privada suprimida]",
          "parent_id": "[referência privada suprimida]"
        }
      },
      "content": [
        {
          "type": "text",
          "text": "Action completed."
        }
      ],
      "isError": false
    },
    "request_id_available": false
  },
  "remote_verification": {
    "verified": true,
    "objectMetadata": {
      "utc": "2026-12-03T17:42:53.152Z",
      "idMatches": true,
      "parentMatches": true,
      "nameMatches": true,
      "bytes": 1048576,
      "mimeType": "application/octet-stream",
      "shared": false,
      "acl": [
        "user/owner"
      ],
      "created_utc": "2026-12-03T17:42:08.339Z",
      "modified_utc": "2026-12-03T17:42:08.339Z"
    },
    "readback": {
      "utc": "2026-12-03T17:43:01.491Z",
      "elapsed_ms": 8339,
      "exact": true,
      "aeadVerified": true,
      "rawExact": true,
      "envelopeBytes": 1048576,
      "envelopeSha256": "349846efcf1cc86974b713ad0c81993ccb95f20826302990bf03c2f5fa71da31",
      "rawBytes": 1241007,
      "rawSha256": "d93b2129a7809ad6f6edcb61c16a2d5f108a68396e7157bc12066c667ebb092d"
    },
    "observedUploadMiBPerSecond": 0.10197838058331635
  }
}
```

A etapa 1 da matriz delimitada passou. As demais etapas conservam suas datas e seus requisitos próprios. B-SCES-REVIEW permanece aberto para produção e a Fase 2.6 permanece bloqueada. Os resultados conservam Zero Additional Cost, retenção integral, C01–C08 e Duke OS somente leitura.
