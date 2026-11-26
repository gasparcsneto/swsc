# Revisão técnica por IA do SCES

Revisão separada da autoria em cópia de trabalho local. A base indicada para comparação foi `11acaab4ff0cdb69ef9a3c68ba3ee09621d023bd`. Conferi o binário Rust de empacotamento, a criptografia, os recibos, o restaurador, os testes e o escopo da bancada local. [Empacotador](../src/bin/sces.rs) · [Criptografia](../tools/sces_crypto.py) · [Recibos](../tools/sces_receipts.py) · [Restauração](../tools/sces_restore.py)

## Correções verificadas

- A restauração em raiz nova prepara os diretórios exigidos pela publicação. O rascunho é instalado por hard link exclusivo após sincronizar o temporário. Uma repetição com saída idêntica preserva o arquivo publicado.
- O restaurador compara comprimento e SHA-256 esperados sobre o mesmo envelope que autentica e decifra, em uma leitura regular limitada. A confirmação também rejeita arquivos especiais e links simbólicos. A restauração compara o SHA-256 completo antes de expor o resultado como arquivo verificado.
- Um journal SQLite sobrevivente a `SIGKILL` havia reaplicado páginas antigas sobre um índice reconstruído e ressuscitado um plano ausente dos registros autoritativos. A correção sincroniza o marcador de rebuild, retira os sidecars antes da substituição e exige reconstrução quando o marcador permanece após interrupção. Repeti o caso de journal quente e o plano ausente deixou de reaparecer. O índice resultante passou `integrity_check`.
- Os caminhos de reutilização de envelopes também sincronizam seus diretórios, inclusive ao recuperar uma publicação interrompida entre o hard link e o primeiro `fsync`.

## Verificações executadas

- Os 14 testes Python `sces_*_test.py` e os quatro testes Rust do binário `sces` passaram localmente. O Cargo executou em modo `--release --offline --locked` com Rust 1.85.1. [Testes Python de criptografia](../tests/sces_crypto_test.py) · [Testes Python de recibos](../tests/sces_receipts_test.py) · [Testes Rust](../src/bin/sces.rs)
- Em uma área temporária, empacotei uma entrada sintética de 24 MiB, SHA-256 `c67de433efec3f709c8934d7794c540bc3e0b0190985766a2dd48ae2573f26df`. Dois objetos distintos passaram por selagem, reserva, confirmação, índice final e restauração em raiz vazia. A comparação byte a byte passou e a segunda tentativa preservou o inode. A restauração rejeitou um link simbólico e um segundo envelope AEAD válido para o mesmo conteúdo cujo SHA-256 cifrado diferia do valor registrado. As duas rejeições ocorreram sem instalar o arquivo de saída. Usei cópias locais para materializar os envelopes no teste.

## Parecer e escopo

Favorável ao fluxo local revisado para piloto controlado, com área privada e escritor único. O estado `delivered` comprova a leitura verificada do envelope cifrado no momento do recibo. O operador autentica o valor em claro contra o SHA-256 esperado antes do aceite. A restauração posterior autentica de novo os envelopes pinados. Custódia recuperável da chave, catálogo privado independente e staging com espaço suficiente fazem parte da operação. A saída padrão contém bytes provisórios até a conclusão da verificação e depende de um consumidor que propague falhas e só publique após sucesso. [Runbook](../docs/phase2/SCES.md)

A bancada sintética local verifica ordenação, integridade e reutilização. As taxas obtidas com entradas esparsas e faixas repetitivas têm escopo de fixture. Esta revisão executou cópias locais e deixou para uma qualificação própria a cota autenticada, a recuperação em outro ambiente, o limite sustentado de operações e a disponibilidade dos artefatos. B-REGEN-DURABLE e B-P2-6-CAP continuam sujeitos aos respectivos gates. A liberação da campanha 2.6 exige ainda o orçamento integral, C07 e os demais requisitos científicos. [Bancada local](../benchmarks/sces/local-results.json) · [Preflight](../reports/phase2-sces-preflight.md) · [Impedimentos](../BLOCKERS.md)
