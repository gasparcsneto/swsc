# CAP-04 · Armazenamento da tabela de rotas

A tabela de rotas de um mapa usa uma arena contígua de IDs `u8` e um intervalo de dois `u32` por par dirigido. A geometria do planejador limita os IDs a 0–255. Os offsets distinguem par ainda não planejado, caminho planejado vazio e autoenvio. O motor lê cada próximo tile sem alocar. A API de rotas explícitas continua a ler IDs `u64` das fixtures. A geometria, o desempate, a verificação de dependências, as APIs e os limites por oferta permanecem vigentes. [Contrato de rotas](../docs/phase2/ROUTING.md#compartilhamento-de-rotas-cap-02)

## Bancada técnica

Usei Rust 1.85.1 em release, com Cargo offline e locked, e duas cópias locais do código imediatamente antes e depois da mudança de representação. A malha intacta de 16×16 tem enlaces nos dois sentidos com largura de 16 bytes/ciclo e latência de dois ciclos. As filas de injeção, recepção e entradas direcionais têm quatro slots. A oferta sintética de 65.536 pacotes usa `source = id % 256`, `destination = source ^ 0x88`, `cycle = id / 16` e 32 bytes totais. A oferta dura 4.096 ciclos e a drenagem dura 10.000 ciclos. O mesmo traço e os mesmos parâmetros foram usados antes e depois em cada modo. A segunda medição da tabela materializou todos os pares e executou apenas o planejador.

A medição de armazenamento inspecionou `Vec::capacity` e `size_of`, mais o comprimento de cada caminho previamente guardado por `Box<[u64]>`. O total soma a capacidade do índice e dos dados persistentes. A coluna de alocações conta os buffers ainda vivos quando a tabela foi concluída. Ela exclui alocações temporárias do planejamento, arredondamento físico e metadados do alocador.

| Pares planejados | Nós retidos | Bytes do índice antes → após | Bytes dos dados antes → após | Alocações retidas antes → após |
|---|---:|---:|---:|---:|
| 256 do traço sintético | 4.352 | 1.048.576 → 524.288 | 34.816 → 8.192 | 257 → 2 |
| Todos os 65.536 pares | 761.856 | 1.048.576 → 524.288 | 6.094.848 → 1.048.576 | 65.537 → 2 |

XY e up*/down* produziram os mesmos tamanhos de tabela nesta malha intacta. Os arquivos de saída em fluxo coincidiram byte a byte antes e depois em ambos os modos. O pico de RSS de subprocesso observado nesta coleta foi 7.680 KiB nos quatro casos. Essa resolução não permite atribuir uma mudança de RSS à arena. Uma medição de tempo de parede por configuração também não estabelece diferença de desempenho estável.

| Modo | Eventos | Terminais | Pico de pacotes ativos | Bytes de saída | SHA-256 da saída |
|---|---:|---:|---:|---:|---|
| XY | 2.424.832 | 65.536 | 1.064 | 366.933.344 | `b57cd68028f412c0d844c41c836ae4b804147c3865d628e32238159ff2c2183c` |
| up*/down* | 1.336.857 | 65.536 | 2.150 | 203.276.739 | `9fb1aa69b1b28e3f1b3f450b4195494e7e537e141822bf7be481c6f2e7a4510b` |

A entrada JSONL canônica tem SHA-256 `c926e28bdff9a8783e276f6fda602b47f21c6d2f460c1fb3809c3af6084a4488`. O cabeçalho de saída usou um SHA de revisão fixado em 40 dígitos `a` nos quatro processos para isolar a comparação de conteúdo. Os hashes da saída incluem esse cabeçalho. A bancada sintética não valida capacidade para todas as condições pré-registradas.

## Estados ativos

A tabela de estados ativos segue em `BTreeMap`, com custo proporcional a pacotes ativos e iteração por ID para terminais censurados. Os picos observados nesta bancada são menores do que o total de IDs. Um vetor indexado por ID reteria capacidade proporcional às 65.536 ofertas mesmo depois da conclusão. Uma tabela hash poderia reduzir o custo da busca ativa, mas exigiria restaurar a ordem por ID na saída de censura, medir a memória auxiliar e provar a equivalência dos eventos. Esta mudança não apresenta evidência para trocar o mapa.

## Verificação

```text
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo test --locked --offline
```

Os testes específicos verificam par inalcançável, par ainda não planejado, fronteiras de IDs e um caminho de 256 nós que inclui o ID 255. A comparação existente entre APIs explícita, roteada e em fluxo preserva IDs de oferta, sequência, estados e bytes canônicos nos casos cobertos.

[Logs de armazenamento, tempo e hashes](../benchmarks/cap04/logs) · [Benchmark e configuração CAP-01](../benchmarks/cap01/RESULTS.md)
