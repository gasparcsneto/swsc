# Bootstrap do Debian Research Node

Em Debian 13 amd64, use um checkout limpo e integrado do SWSC com o remoto oficial HTTPS e `origin/main` atualizado. Confirme a revisão aprovada antes de executar. O script verifica a referência local previamente buscada. A preparação usa a base integrada `809f33243f27d70edadeef9563ea34a828236ff7` como piso e exige que o SHA executado já esteja contido na `origin/main` local. [Research Edition](RESEARCH-EDITION.md) · [Governança](../../GOVERNANCE.md)

Na raiz do checkout:

```sh
python3 -ESB scripts/debian_bootstrap.py
```

O comando usa Python 3.11+ com SQLite e suporte ao filtro seguro de tar, Git, Zstandard 1.5.7 e as ferramentas nativas existentes. Confere Debian, arquitetura, memória disponível, espaço e inodes. No convidado, o padrão deixa **4 GiB de reserva** e exige pelo menos 2 GiB adicionais para preparação, 1 GiB de memória disponível e 10.000 inodes. Para outro volume, passe `--reserve-gib` com a reserva aprovada. No MacBook, aferir separadamente os **100 GiB livres no APFS** após crescimento máximo da imagem e temporários. O convidado não mede o APFS. A raiz de estado padrão é `~/.local/state/swsc-debian-bootstrap/`, fora do checkout. Use `--state` somente para um caminho privado em volume local autorizado. [Plano do MacBook](RESEARCH-EDITION.md#linux-x86-64-no-macbook-intel)

## Verificações e saída

- Verifica a árvore Git e os pins de GCC, binutils, glibc, pacotes de desenvolvimento e bibliotecas nativas antes de baixar Rust. Registra `BLOCKED` se houver divergência. A preparação não instala pacotes Debian nem altera versões ou configurações globais. [Ambiente C07](../../ci/c07-controls.sh) · [Manifestos científicos](../../benchmarks/c07/binary-candidate/manifest.json)
- Baixa apenas os componentes oficiais `rustc`, `cargo` e `rust-std` 1.85.1 para Linux x86-64. Confere SHA-256 antes da extração e verifica os executáveis instalados contra o manifesto C07. A instalação usa um prefixo privado e desabilita `ldconfig`. [Manifesto da distribuição Rust](https://static.rust-lang.org/dist/channel-rust-1.85.1.toml)
- Exporta a fonte congelada `787740ebe6dd2b03b870bc03944b0ae4eafd9740` conforme os hashes do manifesto. Confere o SHA-256 do Cargo.lock, baixa os 21 arquivos de dependências fixados e verifica a coleção contra o SBOM. Se já houver um cache local, `--seed-cache` permite validá-lo e copiá-lo sem baixá-lo novamente. Uma cópia verificada passa por `cargo metadata --locked --offline`. Essa etapa resolve as dependências sem compilar o ELF. O preparo inicial precisa de acesso à distribuição Rust. O caminho sem cache existente também precisa de acesso a crates.io, com o proxy já configurado pelo operador quando aplicável. As operações Git do bootstrap usam somente os objetos locais. [Build científico](../../tools/scientific_build.py) · [SBOM](../../benchmarks/c07/binary-candidate/sbom.json)
- Cada tentativa fica em um diretório privado próprio, com `report.json` sanitizado. Em `READY`, o script imprime o comando para carregar `environment.sh`. O arquivo exporta apenas `SWSC_RUST_TOOLCHAIN` e `SWSC_SEED_CACHE` com os caminhos daquela tentativa. Use os dois caminhos somente quando o recibo da mesma tentativa mostrar `READY`.
- `BLOCKED` dá código de saída 2. Uma interrupção tratada registra o estágio e conserva downloads, ferramentas instaladas e evidências parciais para diagnóstico. Em queda abrupta, um recibo `IN_PROGRESS` identifica uma tentativa incompleta. Após corrigir a causa, execute o mesmo comando para abrir outra tentativa sem sobrescrever a anterior. O lock impede preparações simultâneas na mesma raiz.

A preparação não inicia o worker, não aprova a tarefa Debian e não executa o piloto. O ELF continua sujeito à reprodução e validação separadas pela Research Edition. C07 permanece inativo e a Fase 2.6 bloqueada. [Matriz vigente](PHASE26-UNLOCK.md)
