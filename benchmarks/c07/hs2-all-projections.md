# C07 · Provas de entrada H-S2

O ensaio vincula os **120 pares H-S2** ao plano candidato de 11.070 execuções. O SHA-256 do plano é `91bbb10c9873cea6b24acf3765afe98231de96ef96f96980ab15cb41ce917b6a`. A raiz de gênese é `7fda7d786b140c64be6f298186a5563ff2d3e934912ce53555cd981fd7d52bed`. A ferramenta recompõe o plano e confere seu checkpoint inicial vazio antes de verificar pares. A sequência segue as condições e sementes do inventário v1. [Plano candidato](execution-candidate-v1.json) · [Inventário C07](freeze-v1.json)

Cada recibo registra os dois IDs, SHA-256 dos cenários, SHA-256 dos traços v1 e v2, SHA-256 da política HSF e digest da projeção comum. O campo `candidate_binding_sha256` é o SHA-256 do objeto canônico com `candidate_plan_sha256`, `candidate_plan_root_sha256` e o objeto `pair` anterior à inclusão do próprio campo. A verificação compara os traços byte a byte com a gramática do perfil, as projeções por ID e os controles históricos. [Recibos](hs2-all-projections-v1.json) · [Verificador de projeção](hs2_projection.py)

## Resultado medido

Todos os **120 pares** passaram na ordem do protocolo, com 8.657.603 ofertas projetadas e 7.869.913 na coorte. Os dois controles históricos coincidiram. Foram 2.202.523.290 bytes de traços v1/v2 verificados ao longo do ensaio. O pico do par foi 45.163.625 bytes lógicos e 45.170.688 bytes alocados. O ensaio levou 146,54 s, com pico de RSS Linux medido de 52.652 KiB. Os 120 vínculos foram recalculados a partir dos recibos. O SHA-256 do conjunto canônico é `af599064b14f2a7804aa235510f7898c44d6f986cca9e4dbb45adadc9dcdd517`.

## Reprodução

```sh
cargo build --offline --locked --release --example c07_trace_pins
mkdir -m 700 "$scratch_directory"
python3 -B benchmarks/c07/hs2_all_projections.py \
  --trace-generator target/release/examples/c07_trace_pins \
  --scratch "$scratch_directory" --check
```

A ferramenta materializa apenas um par por vez. Os tamanhos previstos e o saldo local são conferidos antes de gravar. A escrita é limitada aos tamanhos pinados e o teto de 90 MiB se aplica ao espaço temporário do par. Somente os derivados temporários criados pelo comando são removidos ao término de cada verificação. As fontes, os pins históricos e as evidências originais são preservados.

A checagem de falhas rejeitou alteração no documento candidato, troca de pin do traço, semente divergente, espaço abaixo do orçamento e saída maior que o tamanho declarado. Os sete testes de projeção também passaram. Todos os comandos produzem ou verificam insumos. A coleta definitiva e o fechamento de C07 ainda dependem de custódia, recuperação independente, outros gates operacionais e validação dos recibos de resultado quando houver coleta autorizada.
