# Remediação do motor de armazenamento SCES

PR #80. Base `85b8497798b16a5ceeccfabaed8dd24ab32dff3f`, head auditado `fed7eb56ad9b807b2bcc67a01e06b86cb6e20676`, árvore auditada `48e33139f017d5c9f220fc6898ac5a43ecbbba9a`. Autoria e verificação local pelo Codex. Nova revisão independente pendente. [Parecer anterior](https://github.com/gasparcsneto/swsc/pull/80#pullrequestreview-6181461842)

## Admissão e concorrência

`put`, `restore` e `reconcile` usam o mesmo lock exclusivo não bloqueante para toda a operação de escrita. A leitura seletiva usa lock compartilhado para consultar o índice. A leitura integral verifica diretamente o catálogo e os envelopes do contêiner, portanto permanece disponível quando o índice está indisponível. O contrato pressupõe que processos do armazenamento usem a API e o lock. Processos alheios ao SWSC podem reduzir o saldo do volume compartilhado entre verificações.

O piso de 100 GiB é verificado inclusive antes de criar diretório de trabalho e lock e ao receber reenvio idempotente. Com cache presente e completo, o reenvio verifica os bytes e o pin sem escrever o SQLite. Criação do contêiner, gravação de membros e do catálogo, publicação, escrita SQLite e commit verificam o saldo observado. O orçamento de uma escrita nova, acima do piso, é `5 MiB × número de blocos + 14 MiB + bytes do SQLite atual + 4 KiB × número de referências`. O saldo observado já desconta o staging existente. O SQLite limita também o crescimento por transação via `max_page_count`. A restauração verifica o espaço do bruto, a margem de metadados e o saldo antes de publicar.

## Índice e recuperação

A autoridade continua no contêiner imutável e no catálogo autenticado. O cache ativo precisa corresponder ao inventário de contêineres e cobrir os ordinais previstos de cada um. Arquivo ausente com contêiner publicado, cache legado parcial, WAL em uso anterior e transição incompleta exigem `reconcile`. A validação da cobertura percorre o inventário na admissão de `put` e na abertura seletiva. O custo para acervos grandes permanece fora desta bancada.

Antes de publicar um novo contêiner ou substituir o índice, o motor persiste e sincroniza o marcador `.index-rebuild`. A publicação usa link exclusivo e mantém o contêiner válido se o SQLite falhar posteriormente. O marcador bloqueia novos `put` e consultas seletivas até a reconciliação. A reconstrução cria um SQLite separado, revalida o catálogo e o ciphertext de cada contêiner, verifica a integridade da base e preserva WAL, SHM e journal antigos em uma quarentena privada. Sidecars não regulares são rejeitados antes de mover os válidos. A substituição é atômica, o novo índice e os diretórios são sincronizados e só então o marcador é removido e a remoção sincronizada. Uma interrupção em qualquer ponto anterior mantém os contêineres e permite repetir a reconstrução. O teste real de encerramento do processo não simula perda de energia.

## Verificação

- 18 testes do motor executados no APFS, incluindo reenvio idempotente abaixo da reserva com e sem índice, quedas de saldo antes do catálogo, do link e do commit, disputas de restore com put, restore e reconcile, perda de índice com múltiplos contêineres, índice legado parcial, corrupção, deduplicação e restauração integral.
- O cenário WAL usou um processo SQLite real, com commit e saída sem checkpoint. Uma segunda interrupção depois de arquivar WAL/SHM e antes de substituir o índice preservou seus bytes, bloqueou a leitura seletiva e permitiu recuperar o catálogo. Uma falha de sincronização após a substituição deixou o marcador ativo até nova reconstrução.
- Uma prova adicional no APFS, com saldo de disco real, produziu dois contêineres e recuperou 9 MiB após remover o cache. Os hashes dos contêineres permaneceram idênticos. As fontes foram `(b"remediation-apfs-" + bytes([i])) * (256 << 10)`, com `i` igual a 0 e 1 e chave sintética de 32 bytes zero.
- Formatação, Clippy, 82 testes Rust, 14 testes de criptografia Drive, sete de criptografia SCES e oito de Drive Archive passaram. Um teste Drive Archive ficou pulado por ausência de Rclone. [Recibos](../evidence/sces-storage-engine/remediation/)

Reproduza com a toolchain local descrita no [relatório da bancada](sces-storage-engine.md), em volume APFS e com `TMPDIR` dentro de SWSC. Os testes de queda de saldo usam injeção de resultados de `disk_usage` e os testes de concorrência, WAL, sincronização e interrupção atuam sobre arquivos reais de fixture.

```sh
python3 -B -m unittest discover -s tests -p sces_storage_test.py -v
python3 -B -m unittest discover -s tests -p 'drive_crypto*_test.py' -v
python3 -B -m unittest discover -s tests -p drive_archive_test.py -v
python3 -B -m unittest discover -s tests -p sces_crypto_test.py -v
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo test --locked --offline --all-targets
```

A entrada do benchmark foi conferida num único caso pseudoaleatório de 10 MiB com o novo orçamento de staging. O limite térmico continua em 256 MiB. Os dados de desempenho anteriores permanecem históricos. O formato SCES v1, o formato experimental SWSCST01 e os pins científicos foram preservados. Zero Additional Cost, retenção integral e Duke OS somente leitura permanecem vigentes. A Fase 2.6 segue bloqueada e os gates de produção continuam em vigor.
