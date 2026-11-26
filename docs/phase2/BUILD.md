# Build científico reproduzível · Linux x86-64 GNU

O perfil P2-BUILD gera um executável SWSC com fonte e dependências verificadas, em cache e alvo descartáveis, e publica um manifesto de build e um SBOM. A reprodução passa quando esses artefatos e o executável têm exatamente os bytes pinados. O piloto usa a árvore de compilação do SWSC em `9521bde0b95cb977766ee38d4fd1dd631606b60d`. [Commit](https://github.com/gasparcsneto/swsc/commit/9521bde0b95cb977766ee38d4fd1dd631606b60d)

## Insumos e execução

Use Python 3.11+, Rust e Cargo 1.85.1 já instalados, Linux x86-64 GNU e o ambiente nativo registrado no manifesto. `RUST_INSTALL` aponta ao diretório instalado que contém `bin/rustc` e `bin/cargo`, sem proxies do rustup. `SOURCE` é um checkout ou export que contém os arquivos Rust e os três arquivos de build do recibo. O recibo vem da árvore Git original. Seu SHA-256 deve vir de um registro mantido em separado. A ferramenta verifica o inventário completo da closure e o ID de cada blob antes de copiar as fontes. [Recibo](../../benchmarks/eff_build/source-receipt.json)

`SEED_CACHE` aponta a um Cargo home que contém o índice esparso e os arquivos `.crate` usados pelo lockfile. Para cada build, a ferramenta cria um Cargo home privado, copia somente os metadados de índice dos pacotes do lockfile e confere cada arquivo `.crate` contra o SHA-256 de Cargo.lock enquanto copia. O Cargo extrai esses arquivos em uma árvore nova. Configuração do cache de origem e diretórios já extraídos ficam fora do build. Use destinos privados sob controle do operador. A publicação usa `renameat2(RENAME_NOREPLACE)` no mesmo sistema de arquivos. [Fluxo](../../tools/scientific_build.py)

Execute a partir de uma revisão que forneça a ferramenta e use como `SOURCE` a revisão de fonte indicada no manifesto. Forneça um diretório de saída ainda inexistente com pai já disponível.

```sh
python3 -B tools/scientific_build.py \
  --source "$SOURCE" --cache "$SEED_CACHE" --toolchain "$RUST_INSTALL" \
  --commit 9521bde0b95cb977766ee38d4fd1dd631606b60d \
  --source-receipt benchmarks/eff_build/source-receipt.json \
  --receipt-sha256 8d61d84dda8a17971faf97febc245191d9e4dae096a2d767751a3ec1da987a72 \
  --expected-manifest benchmarks/eff_build/build-manifest.json \
  --expected-manifest-sha256 202bdef11f78308472037726cfa458e20b56c5cd16a4f5b026e07506db47c284 \
  --output "$DESTINATION"
```

O Cargo executa `build --offline --locked --release --target x86_64-unknown-linux-gnu --bin swsc`, com a compilação incremental desativada. O compilador recebe prefixos virtuais fixos para fonte, Cargo home, alvo e caminho da toolchain. A versão, o alvo do compilador e os SHA-256 de Cargo, rustc, GCC e GNU ld são registrados. Na reprodução com manifesto esperado, ferramentas divergentes são recusadas antes de compilar e qualquer divergência no manifesto completo impede a publicação. Uma captura inicial pode omitir os dois argumentos `--expected-manifest*` e precisa de validação e registro próprios antes de oferecer uma referência.

O diretório publicado contém `swsc`, `manifest.json` e `sbom.json`. JSON canônico v1 é UTF-8 com chaves ordenadas, separadores compactos e LF final. O SBOM v1 inventaria o pacote local e todas as dependências de Cargo.lock, inclusive as condicionais, com arestas declaradas no lockfile e digests dos arquivos de distribuição. A cobertura é da closure Cargo. O manifesto registra ferramentas nativas selecionadas, e a evidência lista bibliotecas dinâmicas observadas por `readelf`. Preserve o executável e a referência pelo SHA. [Manifesto](../../benchmarks/eff_build/build-manifest.json) · [SBOM](../../benchmarks/eff_build/sbom.json)

## Paridade e escopo

Refaça em dois diretórios distintos, com cópias separadas do cache-semente. Compare os três artefatos com `cmp`. Em seguida, compare o wire baseline e HSF com as entradas fixas do teste. A configuração original de `minimal.json` é a da revisão de fonte.

```sh
python3 -B benchmarks/eff_build/validate_outputs.py \
  "$DESTINATION_A/swsc" "$DESTINATION_B/swsc" \
  --manifest benchmarks/eff_build/build-manifest.json \
  --scenario "$SOURCE/tests/fixtures/minimal.json"
```

A paridade de saída é um controle novo, ancorado ao executável P2-BUILD. Os manifestos, binários e referências históricos de REGEN continuam sob seus pins originais. A prova de build cobre caminhos independentes no mesmo host e com igual conteúdo do cache. As bibliotecas nativas, o sysroot da distribuição, os objetos de startup, o carregador, a ABI e a imagem do host precisam de validação adicional antes de declarar portabilidade cross-host. Um cache ausente ou incompleto produz erro offline. O perfil pressupõe confiança no host, nos binários de ferramenta já instalados e na origem dos pins. Não usa privilégios extras nem infraestrutura paga. [Evidência](../../evidence/phase2-build.md)
