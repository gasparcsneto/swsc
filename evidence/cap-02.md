# CAP-02 · Rotas compartilhadas

O motor usa armazenamento por par dirigido em um planejador imutável. A representação interna serve ao motor roteado, à memória e ao HSF. O motor explícito toma as rotas da fixture por referência. Os tetos de ofertas e de saltos por oferta da API permanecem vigentes. A [documentação](../docs/phase2/ROUTING.md#compartilhamento-de-rotas-cap-02) descreve a capacidade e o tratamento de caminhos vazios.

## Verificação

Com Rust 1.85.1 e o lockfile existente, executar:

```text
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo test --locked --offline
```

A suíte cobre os limites das APIs, as transições do motor, memórias e respostas, a política HSF, replay e os grafos de dependência. Dois testes do CAP-02 verificam que cem pedidos do mesmo par retêm uma rota e que o resultado JSON canônico coincide com a API explícita em um caso com pares repetidos, autoenvio e retorno inalcançável.

## Comparação sintética

Copie [cap01.rs](../benchmarks/cap01/cap01.rs) para `examples/` em checkout isolado. Recompile o exemplo de medição CAP-01 sobre a revisão CAP-02 em release com `cargo build --locked --offline --release --example cap01`. Preserve a revisão do exemplo e o `Cargo.lock`. O [script de subprocesso](../benchmarks/cap01/run.py) recebeu `65536 xy engine`, `65536 updown engine` e as duas variantes `json`. Para a contagem diagnóstica, a mesma biblioteca de instrumentação do CAP-01 foi carregada só no processo `engine`. O traço usa 16×16 tiles e 256 pares distintos, cada um com 16 saltos. Assim, as rotas retidas pelo adaptador representam 4.352 IDs de caminho, além do índice e da sobrecarga de alocação. Uma representação de caminho por oferta teria 1.114.112 IDs no traço.

| Modo | Eventos | Motor elapsed antes → após, s | Motor RSS antes → após, KiB | Bytes solicitados antes → após, com instrumentação |
| --- | ---: | ---: | ---: | ---: |
| XY | 2.424.832 | 0,834 → 0,538 | 180.956 → 161.756 | 925.446.837 → 864.264.876 |
| up*/down* | 1.336.857 | 0,679 → 0,467 | 112.800 → 93.772 | 1.356.592.617 → 457.802.976 |

Os hashes e tamanhos canônicos coincidiram com CAP-01 nos dois modos. XY produziu 298.524.559 bytes e `2458313f70ac28c5cb156041a6d8818e298e4294d88dc7b4d80145b8f4ec113e`. Up*/down* produziu 164.243.279 bytes e `ad7a9fcdefcabd01162378590b930bd20ad115940449726029346a6fb1103032`. Cada modo preservou as contagens de entrega e recusa da sua execução de referência.

São medições isoladas em ambiente compartilhado. A comparação quantifica essa fixture e os tempos podem variar. A instrumentação soma bytes solicitados, incluindo realocações completas. O pico de RSS com JSON ainda chegou a 4.388.844 KiB em XY e 2.444.012 KiB em up*/down*. Os cenários pré-registrados de maior volume dependem da ingestão e da saída em fluxo e da validação de capacidade.

[Logs do CAP-02](../benchmarks/cap02/logs) · [Linha de base](../benchmarks/cap01/RESULTS.md)
