# P2-BUILD · Evidência do piloto

O recibo lista os 19 blobs da closure do build e fixa o commit `9521bde0b95cb977766ee38d4fd1dd631606b60d`. O inventário foi obtido da árvore Git via API. As duas cópias locais foram conferidas contra esse inventário antes de compilar. [Árvore Git](https://api.github.com/repos/gasparcsneto/swsc/git/trees/9521bde0b95cb977766ee38d4fd1dd631606b60d?recursive=1) · [Recibo](../benchmarks/eff_build/source-receipt.json)

## Comparação

A e B receberam fontes materializadas em diretórios distintos, duas cópias do cache-semente existente e seus próprios diretórios privados de fonte, cache ativo e alvo. Ambos os builds passaram com Rust/Cargo 1.85.1 offline e lockfile intacto. GCC 14.2.0 e GNU ld 2.44 são registrados com SHA-256 no manifesto. Os arquivos de dependência e o inventário do lockfile são enumerados no SBOM. [Procedimento](../docs/phase2/BUILD.md)

| Artefato | SHA-256 comum às duas rodadas |
| --- | --- |
| Binário, 1.483.736 bytes | `38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8` |
| Manifesto | `202bdef11f78308472037726cfa458e20b56c5cd16a4f5b026e07506db47c284` |
| SBOM | `f347626fa31b201d647c66196e8878c50753cc8fa0a9bc15a7fe97a80f815359` |

O teste separado do wire usou os dois executáveis e um cenário pequeno fixo. Baseline v1 entregou duas solicitações. HSF v2 executou write e read e confirmou ambas as operações. Cada resultado coincidiu byte a byte com o resultado produzido pelo outro executável. Entradas, resultados, tamanhos, hashes e contadores finais constam do registro. A revisão do cabeçalho é a do novo build. [Registro de paridade](../benchmarks/eff_build/output-parity.json) · [Verificador](../benchmarks/eff_build/validate_outputs.py)

A CLI recusou uma colisão de destino, um arquivo de distribuição de dependência alterado e uma fonte alterada, sem publicar artefatos nesses caminhos. O binário usa `libgcc_s.so.1`, `libc.so.6` e `ld-linux-x86-64.so.2`, observados via `readelf -d`. Strings de caminhos do Cargo home no binário ficaram sob `/swsc-build/cargo-home`. O experimento utilizou ferramentas e cache existentes sob Zero Additional Cost.

O piloto demonstra identidade no ambiente testado e invariância aos caminhos dos diretórios usados. A confirmação em novo host com o mesmo perfil nativo exige recuperação de toolchain, dependências e bibliotecas nativas e nova comparação. Os pins históricos permanecem exigidos para REGEN. A campanha 2.6 e a adoção de retenção híbrida continuam bloqueadas.
