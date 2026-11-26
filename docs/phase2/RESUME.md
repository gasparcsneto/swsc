# Retomada de execuções completas

O CAP-05 publica cada execução do perfil em fluxo em seu próprio diretório. A fronteira de retomada é uma execução completa. Se houver uma falha antes de publicar o diretório, a retomada repete aquela execução desde o primeiro ciclo. Os resultados das demais execuções podem ser reutilizados após verificação. As filas, reservas e estado lógico de cada execução permanecem no mesmo processo durante todo o horizonte.

## Plano versionado

Use Python 3.11+ em Linux, o binário release e um plano JSON versão 1. Cada entrada identifica a configuração, o traço completo, as sementes, a revisão e os hashes. Os caminhos são relativos ao plano ou absolutos. A identidade registrada de cada execução contém também o hash do binário, a contagem integral de ofertas e o hash canônico da configuração emitido pelo simulador.

```json
{
  "schema_version": 1,
  "commit": "<40 dígitos hexadecimais>",
  "binary_sha256": "<SHA-256 dos bytes do binário>",
  "runs": [{
    "id": "case-001",
    "scenario": "inputs/scenario.json",
    "scenario_sha256": "<SHA-256 dos bytes do cenário>",
    "trace": "inputs/trace.jsonl",
    "trace_sha256": "<SHA-256 dos bytes do traço>",
    "traffic_seed": 29,
    "fault_seed": 0,
    "offered": 175483
  }]
}
```

```sh
python3 tools/campaign.py --binary target/release/swsc --plan plan.json --output runs
python3 -m unittest discover -s tests -p 'campaign_test.py'
```

Execute o mesmo comando para retomar. O executor usa um lock exclusivo da campanha e fixa o SHA-256 dos bytes do plano inteiro no diretório. Reordenação, mudança de sementes ou remoção de casos exige um diretório de campanha diferente. Envia cada simulação ao mesmo binário verificado e lê o resultado progressivamente. Valida a sequência global dos eventos, a cobertura de IDs de oferta e de estados finais por bitmaps, a contabilidade e o rodapé. O resultado, o manifesto canônico de cenário e o manifesto de execução são sincronizados antes de publicar o diretório por `rename`. A retomada relê e verifica os arquivos completos e os hashes. Alteração de entrada ou binário, resultado parcial ou checkpoint incompatível causa erro. A posse do diretório e o cumprimento do lock por escritores são requisitos de operação.

Se houver interrupção do processo, um diretório de staging pode permanecer e consumir disco. Ele fica fora dos resultados publicados. Uma falha ao sincronizar o diretório após a renomeação pode exigir reexecução do comando para verificar o resultado visível. A recuperação tem como base os diretórios publicados e verificados. A criação de diretórios ancestrais não oferece garantia própria para perda de energia. A capacidade de disco precisa incluir staging e os demais resultados retidos. O formato e o perfil executável seguem o [contrato do fluxo](STREAMING.md).

## Plano v2 com HSF e arquivo verificável

Use `schema_version: 2` para um plano que arquiva cada resultado integral. Cada entrada acrescenta `profile: "baseline"` ou `profile: "hsf"`. O perfil HSF também declara `policy` e `policy_sha256` com o arquivo de política v1 e o hash de seus bytes. A execução do perfil HSF usa o CLI `hsf-stream` e verifica o resultado NDJSON v2. A sequência conjunta inclui controles e eventos, e o verificador confere IDs de pedidos e respostas, compromissos, confirmações e conservação. A identidade do plano continua vinculada a seus bytes completos, ao binário, à revisão, aos hashes e às sementes.

```sh
python3 tools/campaign.py --binary target/release/swsc \
  --plan plan-v2.json --output runs-v2 --batch-size 8 --min-free-bytes 4294967296
```

O exemplo limita cada lote a oito novas execuções consecutivas e usa uma margem operacional de 4 GiB. Dimensione o valor para o maior resultado aplicável e seus temporários. A verificação de espaço ocorre antes de lançar um novo simulador. A fronteira de retomada continua a execução completa. Lotes usam o mesmo arquivo de plano e o mesmo diretório. Um lote com pendências registra sua contagem e encerra após publicar os resultados do lote. Uma falha retorna erro e preserva os resultados anteriores.

O diretório de cada execução contém o manifesto de configuração e o manifesto de resultado. Os bytes originais são recuperáveis em `.archives/<SHA-256 bruto>` e são verificados antes de publicar o checkpoint. Resultados idênticos compartilham a mesma entrada endereçada por conteúdo. A retomada restaura e revalida um resultado de cada vez e precisa de espaço livre suficiente. O arquivo v2 exige Zstandard CLI. O plano v1 conserva a publicação NDJSON original. [ADR de armazenamento](STORAGE.md) · [Preflight](../../reports/phase2-preflight.md)
