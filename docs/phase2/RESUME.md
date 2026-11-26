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
