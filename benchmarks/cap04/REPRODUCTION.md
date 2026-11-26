# Reprodução da medição de layout CAP-04

As duas revisões são CAP-03 em `b76d446b8ec57a0ccb79d1626a3aafb1e13fe9d7` e CAP-04 em `7cc3216577f02bb0f730094691a900b7a2bfcbb2`. Em cópias descartáveis e separadas, acrescente ao final de `src/routing/shared.rs` a linha `#[cfg(test)]` e o probe correspondente `probe-before.rs.inc` ou `probe-after.rs.inc`. Execute `cargo test --offline --locked --release --lib table_layout_measurement -- --nocapture`. Os probes medem o armazenamento retido, sem interceptar o alocador. [Logs de layout](logs)

Para as quatro execuções em fluxo, faça build release dos dois checkouts e gere as entradas com `python3 benchmarks/cap04/fixture.py DIRETORIO_NOVO`. Os bytes reproduzem os SHA-256 medidos:

| Arquivo | SHA-256 |
| --- | --- |
| `trace.jsonl` | `c926e28bdff9a8783e276f6fda602b47f21c6d2f460c1fb3809c3af6084a4488` |
| `xy.json` | `9feebcdf62e5fcf9a359469bfed982a26e5a53834b21a9bce007631bbba62f89` |
| `up_down.json` | `7d802ac77f0171e4b5810d0493a6633bcdde5b75612061cb1fa7b9cc12b73647` |

Para cada checkout e modo, use `python3 benchmarks/cap01/run.py BINARIO stream --scenario MAPA --trace TRACE --trace-sha256 DIGEST --output SAIDA --commit aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa`. O valor do campo commit foi fixado para isolar a comparação da saída de cada modo. Compare os bytes completos antes e depois com `cmp` e registre SHA-256 e tamanho. [Resultados](../../evidence/cap-04.md)
