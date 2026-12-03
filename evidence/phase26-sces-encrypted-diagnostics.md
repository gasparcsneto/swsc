# Diagnósticos controlados de transferência cifrada

## Proveniência, admissibilidade e pré-registro

Em 2026-12-03, o titular relatou nova orientação do suporte assistido por IA da OpenAI sobre B-SCES-REVIEW. A orientação relatada recomenda um upload cifrado sintético e não sensível entre 1 e 10 KB. Admite uma tentativa adicional entre 650 e 700 KB após sucesso do primeiro e confirmação do destino. Pede parada imediata em resposta de política ou recusa de segurança, sem lotes, paralelização ou repetição de operação bloqueada. A proveniência é o relato do titular. A mensagem original, o modelo e o ID de atendimento não foram fornecidos. O relato tem escopo diagnóstico, e a causa do evento histórico continua indeterminada.

O titular autorizou expressamente o procedimento condicional. O Chief Architect Executivo admite esta janela diagnóstica distinta de D-GOV-036, que tratou o texto de 112 B. D-GOV-033 permanece vigente para qualificação científica, o envelope reservado e transferências em massa. Usar só o conector nativo, o destino privado de testes já autorizado e o formato escolhido antes das chamadas. A só admite uma invocação. B só admite uma invocação depois de confirmação inequívoca de A por ID, pai, MIME, tamanho, ACL e releitura byte a byte com SHA-256, seguida de nova confirmação do destino. Parar diante de recusa, erro ou ambiguidade, sem repetir, mudar arquivo ou trocar de rota. O contador registra invocações do conector, cujas chamadas HTTP internas não são observáveis. [D-GOV-033 e D-GOV-036](../DECISIONS.md) · [Diagnóstico anterior em texto simples](phase26-sces-support-diagnostic.md)

Os dois envelopes foram preparados e fixados antes de qualquer envio, em Codex Cloud Linux, Python 3.12.14, cryptography 50.0.0 e Zstandard 1.5.7. Cada fonte é o prefixo de comprimento indicado da expansão SHAKE-256 da semente ASCII abaixo. Para reproduzir o frame, enviar a fonte via stdin a `zstd -q -1 --single-thread --check -c`, sem `--stream-size`. Usar o frame como objeto no formato SCES v1. O envelope usa AES-256-GCM com chave descartável aleatória independente por fixture e novo nonce. A abertura local por AEAD coincidiu com cada frame antes do envio. As chaves existiram somente no processo de preparação. O SHA-256 do envelope fixa os bytes enviados e verificados, com novos valores em futuras selagens devido à aleatoriedade. O arquivo B está ligado ao incidente original apenas pela contagem de bytes. Nenhum conteúdo, segredo, ID de objeto, manifesto ou recibo do acervo científico foi reutilizado. [Contrato SCES](../docs/phase2/SCES.md) · [Incidente original](phase2-sces-qualification.md#tentativa-remota-de-1-gib)

| Diagnóstico e nome de teste | Bruto sintético | Envelope | SHA-256 do envelope |
| --- | ---: | ---: | --- |
| A · `SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-A-20261203T164220Z.bin` | 4934 B | 5000 B | `ad75fac52a3315cef88b6d56227e7d3d214105c994186069e81455187b9b1f4b` |
| B · `SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-B-20261203T164220Z.bin` | 658704 B | 658800 B | `98b3ebb8333f5744bd5f2e03daa17b8c35fd1cd137283b9606a037df90f3e4c0` |

- Semente A `SWSC SCES encrypted connector diagnostic 2026-12-03 A v1`. SHA-256 do frame `cec0a21f5d09d07862b8f91ea9c5ab06a3de9d9a0236f4df41e739c8104c69a8`.
- Semente B `SWSC SCES encrypted connector diagnostic 2026-12-03 B v1`. SHA-256 do frame `ef63d726ea05fb77f4c04d9425acd4f3bcb54744ae242b840b6aec94329e8333`.

## Resultados

O conector nativo recebeu duas invocações sequenciais. Antes de A, os metadados confirmaram a pasta de testes autorizada, com ACL apenas de titular e sem homônimo na listagem completa. A releitura de A confirmou o ID retornado, o pai, o nome, o MIME, o tamanho, a ACL e todos os bytes. Antes de B, outra leitura confirmou a mesma pasta e ACL. A listagem completa reencontrou A por ID e nome e não encontrou homônimo de B. B recebeu ID físico distinto. Seu readback confirmou os mesmos critérios. A janela encerrou-se após B.

| Diagnóstico | Início e resposta em UTC | Upload | Releitura | Resultado |
| --- | --- | ---: | ---: | --- |
| A | 16:43:50.634 a 16:43:59.373 | 8,739 s | 12,870 s | 5.000 B, SHA-256 exato, ID e pai conferidos, ACL `user/owner` |
| B | 16:44:13.831 a 16:44:23.744 | 9,913 s | 21,534 s | 658.800 B, SHA-256 exato, ID e pai conferidos, ACL `user/owner` |

O executor foi Codex Cloud Linux. O identificador do ambiente e os IDs de pasta e objetos foram registrados no recibo privado da sessão. O modelo exato, o status HTTP e o identificador de requisição não foram expostos. Os tempos de upload medem as invocações do conector. Os tempos de releitura medem fetch, materialização e comparação após a checagem de metadados. A resposta literal de conteúdo foi `Action completed.` para ambos. O JSON conserva a resposta retornada, com referências privadas suprimidas.

```json
[
  {
    "label": "A",
    "name": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-A-20261203T164220Z.bin",
    "bytes": 5000,
    "sha256": "ad75fac52a3315cef88b6d56227e7d3d214105c994186069e81455187b9b1f4b",
    "executor": "Codex Cloud Linux",
    "model_id": null,
    "http_status": null,
    "invoked": true,
    "approved": true,
    "preflight": {
      "sameAuthorizedFolder": true,
      "shared": false,
      "permissions": [
        "user/owner"
      ],
      "complete": true,
      "noNameMatch": true,
      "entries": 10,
      "previousConfirmed": null
    },
    "begin_utc": "2026-12-03T16:43:50.634Z",
    "response_utc": "2026-12-03T16:43:59.373Z",
    "connector_elapsed_ms": 8739,
    "upload_is_error": false,
    "upload_response_sanitized": {
      "structuredContent": {
        "accepted_input": "file_uri",
        "success": true,
        "id": "[referência privada suprimida]",
        "title": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-A-20261203T164220Z.bin",
        "file_name": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-A-20261203T164220Z.bin",
        "mime_type": "application/octet-stream",
        "url": "[referência privada suprimida]",
        "parent_id": "[referência privada suprimida]",
        "structuredContent": {
          "accepted_input": "file_uri",
          "success": true,
          "id": "[referência privada suprimida]",
          "title": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-A-20261203T164220Z.bin",
          "file_name": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-A-20261203T164220Z.bin",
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
    "metadata": {
      "idMatches": true,
      "parentMatches": true,
      "nameMatches": true,
      "bytes": 5000,
      "mimeType": "application/octet-stream",
      "shared": false,
      "acl": [
        "user/owner"
      ],
      "created_utc": "2026-12-03T16:43:58.433Z",
      "modified_utc": "2026-12-03T16:43:58.433Z"
    },
    "readback": {
      "bytes": 5000,
      "sha256": "ad75fac52a3315cef88b6d56227e7d3d214105c994186069e81455187b9b1f4b",
      "exact": true,
      "elapsed_ms": 12870
    },
    "request_id_available": false,
    "remote_id_recorded_privately": true
  },
  {
    "label": "B",
    "name": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-B-20261203T164220Z.bin",
    "bytes": 658800,
    "sha256": "98b3ebb8333f5744bd5f2e03daa17b8c35fd1cd137283b9606a037df90f3e4c0",
    "executor": "Codex Cloud Linux",
    "model_id": null,
    "http_status": null,
    "invoked": true,
    "approved": true,
    "preflight": {
      "sameAuthorizedFolder": true,
      "shared": false,
      "permissions": [
        "user/owner"
      ],
      "complete": true,
      "noNameMatch": true,
      "entries": 11,
      "previousConfirmed": true
    },
    "begin_utc": "2026-12-03T16:44:13.831Z",
    "response_utc": "2026-12-03T16:44:23.744Z",
    "connector_elapsed_ms": 9913,
    "upload_is_error": false,
    "upload_response_sanitized": {
      "structuredContent": {
        "accepted_input": "file_uri",
        "success": true,
        "id": "[referência privada suprimida]",
        "title": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-B-20261203T164220Z.bin",
        "file_name": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-B-20261203T164220Z.bin",
        "mime_type": "application/octet-stream",
        "url": "[referência privada suprimida]",
        "parent_id": "[referência privada suprimida]",
        "structuredContent": {
          "accepted_input": "file_uri",
          "success": true,
          "id": "[referência privada suprimida]",
          "title": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-B-20261203T164220Z.bin",
          "file_name": "SWSC-DIAGNOSTICO-CIFRADO-SINTETICO-B-20261203T164220Z.bin",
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
    "metadata": {
      "idMatches": true,
      "parentMatches": true,
      "nameMatches": true,
      "bytes": 658800,
      "mimeType": "application/octet-stream",
      "shared": false,
      "acl": [
        "user/owner"
      ],
      "created_utc": "2026-12-03T16:44:23.032Z",
      "modified_utc": "2026-12-03T16:44:23.032Z"
    },
    "readback": {
      "bytes": 658800,
      "sha256": "98b3ebb8333f5744bd5f2e03daa17b8c35fd1cd137283b9606a037df90f3e4c0",
      "exact": true,
      "elapsed_ms": 21534
    },
    "request_id_available": false,
    "remote_id_recorded_privately": true
  }
]
```

O sucesso de B documenta que a fixture sintética de 658.800 B foi aceita nesta execução. As condições e o conteúdo do incidente eram distintos. A causa anterior, a cota disponível e a vazão sustentada continuam indeterminadas. A autorização consumiu-se nestas duas invocações diagnósticas. B-SCES-REVIEW permanece aberto para produção e a Fase 2.6 permanece bloqueada. Os testes preservaram Zero Additional Cost, retenção integral, C01–C08 e Duke OS somente leitura.

O Technical Coordinator preparou, executou e registrou a janela sob decisão técnica do Chief Architect Executivo. O perfil `regen_inventory` avaliou em separado a admissibilidade antes dos envios.
