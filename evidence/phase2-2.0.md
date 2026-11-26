# Evidências de execução do incremento 2.0

Ambiente em 2026-11-26. Linux x86_64, rustc 1.85.1 (4eb161250e340c8f48f66e2b929ef4a5bed7c181), Cargo 1.85.1, rustfmt 1.8.0-stable e Clippy 0.1.85. A toolchain oficial foi instalada em diretório isolado. Dependências foram resolvidas em `Cargo.lock` e baixadas com `cargo fetch --locked` antes da execução offline. SHA-256 do lockfile: `b5a55d87e9f857a07a54c03d22d8b776f0b6645ba094106451101e3a5cf29201`.

Executado em diretório de compilação limpo:

```sh
cargo fmt --all -- --check
cargo clippy --offline --locked --all-targets -- -D warnings
cargo test --offline --locked --all-targets
cargo build --offline --locked --release
```

Os quatro comandos terminaram com código zero. O teste executou 10 casos de integração, com zero falhas e zero ignorados. A validação usou cenários sintéticos pequenos e casos nos limites do esquema, em ciclos, slots, bytes e bits. Nenhum resultado experimental do simulador foi gerado.

Os metadados de licença das dependências diretas indicam MIT ou Apache-2.0. As dependências transitivas e suas versões estão fixadas no lockfile. A listagem de licenças declaradas pode ser reproduzida com `cargo metadata --offline --locked --format-version 1`.

O binário release também validou a [fixture mínima](../tests/fixtures/minimal.json). Duas publicações em caminhos distintos com o mesmo cenário e o mesmo SHA de base tiveram conteúdo idêntico por `cmp`. Python 3 recalculou o digest do objeto `scenario` e confirmou a envoltória de 128 bytes para quatro slots de 32 bytes. O SHA informado nessa execução de inspeção identifica a base usada para preparar o incremento.

- SHA-256 do cenário canônico da fixture — `dbed5f36747f452b7b17447a0d12b309992bda91945c1060f5ab850e61730a21`.
- SHA-256 do manifesto de inspeção que usa o SHA da base — `f3063f0499cf246e5d49d3eed8d47fd5b56f2aad3ff90ae2ad444eabcfdcd880`.
