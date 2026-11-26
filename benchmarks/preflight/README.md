# Reprodução do preflight

A contagem percorre as sementes normativas sem executar a campanha.

```sh
cargo run --locked --offline --release --example preregistered_counts > /tmp/swsc-counts.json
cmp /tmp/swsc-counts.json benchmarks/preflight/counts.json
```

O [estimador](estimate.py) recebe quatro diretórios com resultados 2.5, um por roteamento e carga. Reproduza os 20 resultados na [revisão de execução fixada](../../evidence/phase2-2.5.md), com o cabeçalho preso ao SHA registrado. Empacote o bruto de cada primário com `zstd -1 --single-thread --check` como `<caso>.primary.jsonl.zst` no mesmo diretório do `<caso>.compare.json`. O estimador confere tamanho e SHA-256 descomprimidos. Use os manifestos de CAP-06, P2-STORAGE e HSF fixados no relatório.

```sh
python3 benchmarks/preflight/estimate.py \
  --p25 "$XY_LOW" "$UP_DOWN_LOW" "$XY_HIGH" "$UP_DOWN_HIGH" \
  --cap06 benchmarks/cap06/evidence/capacity-v1.json \
  --zstd benchmarks/storage/zstd-results.json \
  --extra-zstd benchmarks/preflight/extra-zstd.json \
  --hsf-high "$HSF_HIGH" --hsf-exploratory "$HSF_EXPLORATORY" \
  --exact-counts benchmarks/preflight/counts.json --output /tmp/swsc-envelope.json
```

`HSF_HIGH` e `HSF_EXPLORATORY` são os diretórios de observações de `benchmarks/hsf_cap/run.sh`. As medidas suplementares de compressão em `extra-zstd.json` declaram comandos e parâmetros para os brutos 16×16 XY. A coleta de recursos do processo e do host depende da sessão. A contagem, as referências e os hashes por entrada permanecem confrontáveis. [Dados e decisão](../../reports/phase2-preflight.md)
