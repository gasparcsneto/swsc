# Controles P2-REGEN

O ensaio compara referências brutas locais validadas pelos SHA-256 históricos com novas execuções em processos separados. A matriz tem quatro controles baseline CAP-06 e dois HSF. O caso de 65.536 ofertas é um prefixo técnico H-P1, e o de 703.522 em HSF é exploratório. Nenhum controle novo da campanha 2.6 foi coletado. Consulte os [hashes e limites](../../evidence/phase2-regen.md) e o [formato de manifesto](../../docs/phase2/REGEN.md).

## Preparação

Em uma cópia do repositório que inclui este diretório, obtenha as árvores dos commits fixados em [source-anchors.json](source-anchors.json). O SHA dos blobs em cada árvore é comparado aos arquivos locais, inclusive Cargo.lock. Em uma máquina com acesso ao Git:

```sh
git worktree add --detach /tmp/swsc-regen-baseline 7cc3216577f02bb0f730094691a900b7a2bfcbb2
git worktree add --detach /tmp/swsc-regen-hsf e1b33e333691e0c06fbe736e64b64512124dbeed
cargo build --offline --locked --release --bin swsc --manifest-path /tmp/swsc-regen-baseline/Cargo.toml
cargo build --offline --locked --release --bin swsc --manifest-path /tmp/swsc-regen-hsf/Cargo.toml
```

Use Rust/Cargo 1.85.1 com alvo x86_64 Linux, dependências pinadas e verificadas e o SHA do executável registrado no manifesto. Se a compilação mudar o SHA, a restauração requer o binário preservado ou reconstrução em ambiente equivalente. Na prova local, o caminho do cache Rust usado nos binários de referência foi `/workspace/swsc-rust-tools/cargo`. O piloto detectou diferença quando esse caminho mudou.

```sh
python3 benchmarks/regen/prepare_validation.py --inputs-only --out "$bundle" \
  --baseline-source "$baseline_source" --baseline-binary "$baseline_binary" \
  --hsf-source "$hsf_source" --hsf-binary "$hsf_binary"
```

A preparação reproduz as entradas com os geradores históricos e verifica os hashes esperados de cenário, traço e política. `--inputs-only` permite reconstruir o material do piloto quando o bruto histórico estiver indisponível. Consulte `validation-inputs.json` do bundle para os SHA-256 dos atestados de fonte. Confira os manifests v1 em `manifests/` e o SHA-256 correspondente em `validation-results.json` a partir da revisão versionada. Use o procedimento [rebuild](../../docs/phase2/REGEN.md#reconstruir-e-retomar), com os caminhos do bundle e os pins versionados. Um arquivo reconstruído recebe essa classificação e conserva a referência aos hashes históricos.

## Medir os controles completos

Gere um bundle novo substituindo `--inputs-only` por `--cap-originals <diretório CAP-06>` e `--hsf-originals-root <pai dos diretórios hsf-exact-*>`. O preparo confere o bruto contra os digests dos índices CAP-06 e HSF. Se os brutos físicos estiverem indisponíveis, a checagem direta com `cmp` permanece indisponível até a recuperação de uma cópia histórica. As outras checagens podem ser reexecutadas pelo manifesto.

```sh
python3 benchmarks/regen/run_validation.py --bundle "$bundle" --out "$results" \
  --baseline-source "$baseline_source" --baseline-capture-binary "$baseline_reference_binary" \
  --baseline-rebuild-binary "$baseline_binary" --hsf-source "$hsf_source" \
  --hsf-capture-binary "$hsf_reference_binary" --hsf-rebuild-binary "$hsf_binary"
```

É possível restringir um lote com `--case` repetido. Cada caso ocupa seu próprio diretório e recusa sobrescrever outro caso com o mesmo ID. Retome um caso ainda pendente em um destino novo, preservando o staging anterior para inspeção. Para resultados já publicados, a CLI `rebuild` os revalida no mesmo destino. O executor de campanha v2 permanece inalterado. O sampler `sample_staging.py RESULTS --pid PID --out METRICS` acompanha amostras de blocos alocados a cada 0,2 s em diretórios privados da CLI. Seus máximos são observações discretas que podem omitir picos curtos de I/O.
