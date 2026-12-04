# Qualificação local do SWSC Edge Node no macOS Intel

Tarefa P2-EDGE-NODE, 2026-12-03. Autoria e execução pelo agente Codex, acumulando coordenação, verificação e avaliação de segurança. O PR da branch `ops/macos-intel-edge-node` é o registro de continuidade. Revisão independente pendente.

A inspeção no GitHub confirmou `main` em `04ddfa9a45012d034f74b8873ba52fb93e1da290`, os PRs #77 e #78 integrados e ausência de PR aberto para `main` na consulta inicial. A consulta de reviews formais para #70, #77 e #78 retornou listas vazias. O fechamento integrado de B-CI01 cobre o gate Ubuntu oficial, e a verificação continua obrigatória por SHA. B-SCES-REVIEW, B-SCES-RECOVERY, B-P2-6-CAP e B-C07-ENTRIES seguem abertos. [Base exercitada](https://github.com/gasparcsneto/swsc/commit/04ddfa9a45012d034f74b8873ba52fb93e1da290) · [Matriz](../docs/phase2/PHASE26-UNLOCK.md)

## Host e dependências

| Item | Observação |
| --- | --- |
| Modelo e recursos | MacBook Air 13 pol. 2017, Core i5-5350U, 2 núcleos / 4 threads, 8 GB RAM e SSD de 960 GB, conforme inventário do titular. O sandbox restringiu `sysctl`. |
| Sistema | Intel `x86_64`, macOS 12.7.6, build 21H1320, Apple clang 14.0.0 (`clang-1400.0.29.202`). |
| Proteções | SIP e firewall habilitados por consulta. FileVault habilitado segundo o titular. `fdesetup status` no sandbox retornou erro de volume. |
| Disco | `df -k .` inicial indicou 539.651.316 KiB disponíveis, cerca de 514,65 GiB. Reserva adotada de 100 GiB. Disponibilidade varia no volume compartilhado. |
| Rust | Rust/Cargo 1.85.1, rustfmt e Clippy do pacote oficial `x86_64-apple-darwin` com SHA-256 conferido pelo arquivo publicado. Cache Cargo local, preenchido com lockfile. |
| Zstandard | 1.5.7 compilado com Apple clang a partir do snapshot gerado da tag upstream. O ativo da release foi baixado separadamente para conferência, com outro SHA-256. |
| Python | 3.12.13 compilado no diretório local. Python 3.9.6 da Apple usado no inventário e na sonda SSD. O gate requer Python 3.11 ou posterior. |
| Criptografia | `cryptography` 48.0.1 e `cffi` 2.0.0 em wheels locais. Argon2id verificado com fixture. O backend da wheel reportou OpenSSL 4.0.1. A distribuição 50.0.0 do gate não tem wheel para macOS Intel. [PyPI](https://pypi.org/project/cryptography/48.0.1/#files) |
| OpenSSL / SQLite | OpenSSL Homebrew 3.6.2 e SQLite do sistema 3.37.0 observados. SQLite 3.53.2 já está no Homebrew. Python 3.12 carrega SQLite 3.37.0, suficiente para as provas locais. |

As instalações foram direcionadas a `.edge-node/`, dentro do SWSC, com autorização para download. As versões do Homebrew e do sistema foram preservadas. Zero Additional Cost. Os SHA-256 estão nos recibos de [arquivos de distribuição](../evidence/edge-node-macos/downloads.sha256) e [wheels](../evidence/edge-node-macos/wheels.sha256). Para Python e Zstandard, o recibo registra identificadores dos arquivos obtidos via HTTPS. [Rust oficial](https://static.rust-lang.org/dist/rust-1.85.1-x86_64-apple-darwin.tar.xz.sha256) · [Python 3.12.13](https://www.python.org/downloads/release/python-31213/) · [Zstandard 1.5.7](https://github.com/meta/zstd/releases/tag/v1.5.7)

## Fronteiras de portabilidade

- O workflow oficial usa Ubuntu 24.04 x64. O preflight exige Python 3.12, Argon2id, AES-GCM e `os.memfd_create`. A primeira abertura do contêiner falhou no Darwin pela ausência de `os.MFD_CLOEXEC`. O código candidato preserva o caminho Linux com `memfd_create` e oferece no Darwin pipes não bloqueantes atendidos pelo mesmo thread, leitura limitada ao comprimento autenticado mais um byte, limite de janela Zstandard, prazo de execução e recolhimento do subprocesso. Os bytes autenticados transitam por memória e pipes. O formato SCES v1 continua idêntico. A revisão de segurança e o check Linux por SHA são parte do PR.
- O REGEN exige `renameat2(RENAME_NOREPLACE)` para publicação exclusiva de diretórios. Os ensaios dessa rota rodam em Linux para preservar os pins de `tools/regen.py` e a verificação de bundles históricos. A ausência da chamada no Darwin foi reproduzida no teste de regeneração divergente.
- A sonda de staging histórica lê `/proc/<pid>` e usa pressupostos de tmpfs. A medição nativa usa CPU de usuário e sistema em segundos e RSS de pico em bytes pelo `getrusage` de Darwin. A sonda Linux `measure_run.py` rotula o RSS em KiB. Os valores precisam de conversão antes de comparar.
- A contingência Raspberry Pi usa systemd. O script CAP-06 usa `stat -c` e o gate usa `sha256sum`. Em bancada, use `shasum -a 256` para hashes. O workflow Linux segue como gate oficial. A primeira execução Rust encontrou três falhas no SCES porque o `df` do macOS rejeita `-B1 --output=avail`. A bancada usa um adaptador restrito a essa consulta, com `statvfs` nativo e validação de falha preservada. As demais opções são encaminhadas para `/bin/df`. [Adaptador](../benchmarks/edge-node/darwin-bin/df)
- O executável operacional alvo é Mach-O `x86_64-apple-darwin`. O SWSC congelado selecionado para C07 é ELF `x86_64-unknown-linux-gnu`, 1.483.736 B, SHA-256 `38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8`. Os ensaios usam fixtures independentes da campanha. [Manifesto C07](../benchmarks/c07/binary-candidate/manifest.json)

## Build, CPU e RAM

Formatação e Clippy passaram. Os 82 testes Rust passaram após incluir o adaptador no PATH. O build release com dois trabalhadores produziu os três executáveis Mach-O Intel. Em 149.78 s de relógio, a compilação consumiu 157.47 s de CPU de usuário e 9.23 s de CPU de sistema. O RSS de pico reportado por Darwin foi 243.7 MiB, como pico filho e sem soma simultânea da árvore. [Log dos testes e hashes dos binários](../evidence/edge-node-macos/rust-native.txt) · [Contadores de recursos](../evidence/edge-node-macos/build-resource.json) · [Falha inicial](../evidence/edge-node-macos/rust-initial-failure.txt)

## Verificações nativas

- O smoke validou o cenário mínimo e reproduziu dois manifestos idênticos. O diferencial dirigido passou 177 de 177 casos. Auditoria de dependências (5), mutações (4), CAP-06 (7), codec de armazenamento (3), paridade HSF (21 comparações e 7 rejeições) e contagens pré-registradas concluíram com código zero. [Comandos e resultados](../evidence/edge-node-macos/verification-native.txt) · [Hash do smoke](../evidence/edge-node-macos/runtime-and-smoke.txt)
- O discovery Python principal executou 139 testes, com 132 aprovados, cinco falhas REGEN e dois skips por Rclone ausente. Além dos 139, a preparação da classe de estatística com artefatos excedeu o timeout de 90 s ao recompilar. Usar o binário Mach-O já verificado permitiu executar os 11 testes de estatística, com dez aprovados e uma falha numa fixture que invoca REGEN. A reanálise encontrou uma divergência entre verificador e manifesto na execução histórica. Em árvore estável, as seis fixtures chegaram à dependência de `renameat2`. [Remediação e discriminação por caso](edge-node-macos-remediation.md) [Discovery](../evidence/edge-node-macos/python-native.txt) · [REGEN](../evidence/edge-node-macos/regen-native.txt) · [Reexecução da estatística](../evidence/edge-node-macos/statistics-native.txt)
- As classes Drive e SCES testaram AES-GCM, adulteração e tamanho autenticado. O controle de saída excedente usou um frame maior que o pipe, com uma declaração autenticada de sete bytes, para exercitar também o encerramento do escritor após rejeição. Os checks Ubuntu oficiais e a revisão técnica independente são requisitos de integração, avaliados no PR por SHA. [Hash das fontes exercitadas](../evidence/edge-node-macos/qualification-sources.sha256)

## Checkpoint P2-INDEX

O ensaio usou a fixture de `tests/evidence_index_test.py`, com sementes de tráfego 0–3 e de falha 100–103. No primeiro processo, foram registrados dois recibos. Um processo separado retomou a mesma base no SSD e avançou para quatro. Processos novos executaram `evidence_index.py recover` sem o SQLite anterior e `audit --require-complete`. O checkpoint reconstruído coincidiu com a âncora do segundo lote. A cópia local mede retomada entre processos no mesmo host. Reinício do computador, queda de energia e perda do SSD ficaram fora do ensaio. [Registros de append, recovery e auditoria](../evidence/edge-node-macos/index-restart.json)

## Medição de disco

A sonda [macos_ssd_probe.py](../benchmarks/edge-node/macos_ssd_probe.py) escreveu 256 MiB de um bloco sintético de 1 MiB repetido, semente `swsc-edge-ssd-v1`. Validação por SHA-256 dos bytes relidos. O relógio monotônico mede escrita, flush e `F_FULLFSYNC`, e, separadamente, leitura com `F_NOCACHE` e SHA-256 no mesmo processo. Escrita de 0.494 s (518.5 MiB/s) e releitura de 4.578 s (55.9 MiB/s). É uma amostra serial do volume local, com hash incluído no tempo de leitura. [Resultado bruto](../evidence/edge-node-macos/ssd.json)

## SCES e Container Layer

Dois brutos exclusivamente sintéticos, de 4 MiB repetitivos e 10 MiB gerados com SHAKE-256 (`swsc-edge-sces-v1`), produziram três segmentos. A prova local confirmou objetos e índice cifrados num spool da bancada e restaurou os brutos byte a byte em destinos novos. O termo `delivered` no recibo é estado da simulação local. Um processo subsequente reabriu o mesmo livro no SSD. Cópias dos registros sem o SQLite original reconstruíram os recibos. Uma chave aleatória exclusiva do ensaio foi usada e removida. [Resultados SCES](../evidence/edge-node-macos/sces.json) · [Releitura do recibo](../evidence/edge-node-macos/sces-resume.json)

| Medição da amostra | Dados repetitivos | Dados SHAKE-256 |
| --- | ---: | ---: |
| Bruto total | 4.194.304 B | 10.485.760 B |
| Zstandard nível 1 no SCES | 402 B | 10.486.026 B |
| Cifra SCES incluindo índice | 526 B | 10.486.926 B |
| Compressão de uma amostra de 4 MiB, com subprocesso | 222,70 ms | 153,09 ms |
| AES-256-GCM sobre o frame da amostra, selar / abrir | 0,073 / 0,019 ms | 5,67 / 5,81 ms |
| Restauração SCES com AEAD e descompressão | 1,68 s | 2,10 s |

A medição de AES-GCM usa a primitiva diretamente e exclui o custo do codec e do índice. A prova SCES completa levou 19,74 s, com 7,42 s de CPU de usuário, 2,47 s de sistema e pico filho de 58,9 MiB. A Container Layer recuperou os 12 brutos (14.155.776 B) a partir de dois contêineres e rejeitou oito entradas inválidas. A publicação sintética impediu sobrescrita e manteve a parte incompleta fora da área pronta. A cópia e a restauração prática ocorreram em diretórios novos no mesmo Mac. O ensaio do contêiner levou 7,74 s, com 3,09 s de CPU de usuário, 2,45 s de sistema e pico filho de 138,7 MiB. Essas amostras foram coletadas enquanto a suíte Python prosseguia em outro processo. [Contadores SCES](../evidence/edge-node-macos/sces-resource.json) · [Prova do contêiner](../evidence/edge-node-macos/container.json) · [Contadores do contêiner](../evidence/edge-node-macos/container-resource.json)

A Container Layer permanece uma sonda local de agrupamento. O ensaio confirma o limite de 10 MiB por contêiner, o pin externo, a autenticação individual e a recuperação seletiva modelada. A referência por ID físico, offset, comprimento e hash exige desenvolvimento e revisão próprios para integração. Recuperação em outro host, transferência, cota e custódia de produção ficam fora desta qualificação. [Modelo da camada](sces-container-layer-local.md)

## Disposição operacional

A [proposta do Edge Node](../docs/phase2/EDGE-NODE-MACOS.md) detalha fila local, staging, custódia, recuperação, GitHub, Codex Cloud, transferência sob autorização e automação com launchd. O Mac tem escopo de bancada sintética e artefatos públicos. A custódia de produção exige um ambiente com atualizações de segurança e restauração independente comprovada. Aprovação do titular é condição para instalar ou ativar serviços.

## Reprodução local

A partir da raiz da branch, com as dependências já preparadas em `.edge-node` e a reserva de 100 GiB conferida:

```bash
edge="$PWD/.edge-node"
export LC_ALL=C LC_CTYPE=C
export PATH="$PWD/benchmarks/edge-node/darwin-bin:$edge/python/bin:$edge/toolchain/bin:$edge/bin:$PATH"
export CARGO_HOME="$edge/cargo" CARGO_TARGET_DIR="$edge/target" CARGO_BUILD_JOBS=2
export TMPDIR="$edge/tmp" PYTHONDONTWRITEBYTECODE=1
release="$CARGO_TARGET_DIR/x86_64-apple-darwin/release"
cargo fmt --all -- --check
cargo clippy --offline --locked --all-targets -- -D warnings
cargo test --offline --locked --all-targets
cargo build --offline --locked --release --target x86_64-apple-darwin \
  --bins --example phase2_differential --example preregistered_counts
export SWSC_TEST_BINARY="$release/swsc" SWSC_REGEN_TEST_BINARY="$release/swsc"
python3 -m unittest discover -v -s tests -p '*_test.py'
python3 -m unittest discover -v -s benchmarks/cap06/tools -p 'test_*.py'
python3 -m unittest discover -v -s benchmarks/storage -p binary_probe_test.py
work="$(mktemp -d "$edge/qualification.XXXXXX")"
revision=04ddfa9a45012d034f74b8873ba52fb93e1da290
"$SWSC_TEST_BINARY" validate --scenario tests/fixtures/minimal.json
for name in first second; do
    "$SWSC_TEST_BINARY" publish --scenario tests/fixtures/minimal.json \
      --output "$work/$name.json" --commit "$revision"
done
cmp "$work/first.json" "$work/second.json"
shasum -a 256 "$work/first.json"
python3 verification/differential.py --adapter "$release/examples/phase2_differential" --out "$work/directed"
python3 -m verification.dependency_audit
python3 verification/mutation_checks.py
python3 benchmarks/hsf_cap/parity.py --adapter "$release/examples/phase2_differential" \
  --binary "$SWSC_TEST_BINARY" --revision "$revision" --out "$work/parity"
"$release/examples/preregistered_counts" > "$work/counts.json"
cmp benchmarks/preflight/counts.json "$work/counts.json"
python3 -B benchmarks/edge-node/macos_sces_probe.py "$release/sces" "$work/sces"
python3 -B benchmarks/sces/container_probe.py --file-handoff
/usr/bin/python3 -B benchmarks/edge-node/macos_ssd_probe.py
```

A [remediação do PR #79](edge-node-macos-remediation.md) registra a requalificação e o diagnóstico por teste. Os hashes do build e as medições deste relatório são históricos.
