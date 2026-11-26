# SWSC Chunked Evidence Storage v1

SCES preserva um artefato científico como uma sequência ordenada de objetos independentes. A unidade de integração com o Drive é o objeto SCES, criado e validado independentemente. O limite de materialização de 32 MiB do Codex Cloud continua aplicável a arquivos monolíticos existentes. O contrato v1 limita o objeto transferido inteiro, inclusive o envelope cifrado, a 10 MiB. Os tamanhos de 16 e 24 MiB exigem qualificação posterior.

## Formato e verificação local

O Rust lê o insumo original sem alterá-lo, em blocos de 9 MiB, com o último possivelmente menor. Cada bloco é um frame Zstandard nível 1, single-thread, com checksum. Fixe a versão do Zstandard para obter hashes comprimidos idênticos. Foi utilizado Zstandard CLI 1.5.7. O SHA-256 do frame nomeia o objeto imutável em `objects/<sha>.zst`. O mesmo frame pode aparecer em posições diferentes ou em outros artefatos. O pacote vazio tem zero segmentos e o SHA-256 da sequência vazia.

O manifesto v1 contém `schema_version`, `codec`, `raw_sha256`, `raw_bytes` e o vetor `segments`. Cada posição contém `index` de base zero, `raw_sha256`, `raw_bytes`, `stored_sha256` e `stored_bytes`. Índices repetidos, ausentes ou fora de ordem são rejeitados. O v1 admite até 32.768 segmentos e limita o manifesto local a 8 MiB. Um índice remoto que exceder o limite do envelope falha antes do envio. O artefato é aceito após verificar cada frame comprimido, cada bloco original, a ordem, a contagem de bytes e o SHA-256 integral.

```sh
cargo build --locked --release --bin sces
bin=target/release/sces
raw=$("$bin" pack "$store" "$original")
"$bin" publish "$store" "$raw"
"$bin" verify "$store" "$raw"
"$bin" restore "$store" "$raw" "$recovered"
cmp -- "$original" "$recovered"
```

`pack` produz um rascunho. `publish` valida todos os segmentos antes de ligar o manifesto definitivo. `restore` valida antes de instalar o arquivo. O arquivo idêntico de uma tentativa anterior é aceito após verificação. Um destino conflitante é rejeitado. Saída `-` transmite bytes provisórios. O consumidor só deve tratá-los como verificados após a saída bem-sucedida de ambos os processos. Escritas no CAS usam temporário no mesmo sistema de arquivos, `fsync` e hard link exclusivo. Use armazenamento local Linux com hard links, `df` GNU e sincronização de diretórios. O controle de espaço mede capacidade disponível e não a reserva. Preserve margem para arquivos concorrentes e inspecione temporários órfãos após interrupção.

## Publicação pelo conector autorizado

Rust não invoca ferramentas do agente. O operador usa `tools/sces_receipts.py` para coordenar o estado local e chama o conector oficial do Drive, com um único escritor por área e chave. Use uma área privada previamente autorizada. Nenhum upload deve depender de um ID ou credencial armazenado no Git.

1. Registre o manifesto local com `register --draft` e consulte `next --raw-sha256`. O índice retorna a próxima posição ainda não confirmada. Objetos já confirmados para o mesmo estado e chave são reutilizados.
2. Crie ou recupere uma chave privada de 32 bytes com `tools/sces_crypto.py keygen`. Use `name --kind object` e `seal-object` com `--expected-sha256` do frame comprimido. O nome remoto opaco é derivado por HMAC. O envelope AES-256-GCM autentica o tipo e o SHA-256 do conteúdo e usa nonce aleatório. Assim, a segmentação e os hashes científicos são determinísticos, enquanto os bytes cifrados de selagens distintas podem diferir. Apoie a chave em custódia privada recuperável fora do Drive e do Git. A perda da chave impede recuperação.
3. Persista `reserve` com SHA-256 e tamanho do envelope exato antes da transferência. Liste o nome opaco na pasta autorizada, percorrendo todas as páginas ou interrompendo se a lista estiver incompleta. A listagem do conector retorna o nome em `title`. Sem candidato, faça upload. Com um candidato, recupere pelo ID e confira a reserva. Com múltiplos candidatos, suspenda novas gravações para aquele nome e reconcilie apenas com o ID já registrado e readback correspondente. Preserve as cópias para auditoria.
4. Consulte os metadados do ID recuperado, confira pasta, privacidade e tamanho, baixe e materialize cada envelope pelo caminho oficial. Confirme o vínculo com o SHA-256 do conteúdo usando `open-object`, com `--expected-ciphertext-sha256` e `--expected-ciphertext-bytes` da reserva. Após autenticar os mesmos bytes cifrados, grave `confirm`. O CLI de recibos valida o readback cifrado. A verificação AEAD do conteúdo cabe ao operador antes do aceite. O estágio possui uma única reserva pendente. Após interrupção, reutilize o envelope local reservado ou recupere por ID ou nome opaco e confira seu SHA. Se ambos tiverem sido perdidos, pare e preserve o registro da divergência.
5. `finalize` gera o índice privado somente após todos os recibos. Ele contém o rascunho congelado e a tabela de objetos distintos em ordem da primeira ocorrência, com IDs remotos, SHA-256 e comprimentos cifrados. Use `seal-index`, `reserve-final`, envio e readback autenticado e só então `confirm-final`. A publicação é lógica e acontece em etapas. Um recibo `delivered` comprova um readback anterior. A disponibilidade corrente exige nova recuperação.
6. Preserve o ID do manifesto, os SHA-256 do envelope, do índice em claro e do bruto em catálogo privado recuperável, independente da área de objetos. Preserve também ferramentas, versões, entradas e chave. Use `status` e `rebuild` para verificar e reconstruir o SQLite derivado a partir dos planos, recibos e entregas JSON canônicos. A retomada normal atualiza um registro pendente por vez e consulta a posição faltante pelo índice. A reconstrução percorre a autoridade uma vez. O manifesto remoto faz a recuperação do artefato sem depender do SQLite original.

## Reconciliação local de listagem paginada

O agente pode validar a listagem antes do readback com `tools/sces_native_reconcile.py`. Restrinja as chamadas oficiais de `list_folder_page` à pasta autorizada e use um escritor por pasta e chave. Grave em diretório privado um JSON v1 com `schema_version`, `folder_id` e `pages`. Cada página registra o token que foi enviado em `page_token`, a continuação retornada em `next_page_token` e o array normalizado `files`. Use `null` na primeira requisição e no final da cadeia. Os itens usam `title` do conector. A consulta é restrita à pasta autorizada, mas pode omitir `parent_ids` nos itens. Consulte `get_file_metadata` pelo ID exato do candidato e passe a resposta normalizada em `--candidate-metadata` para conferir pasta, nome, tamanho e privacidade. Sem essa resposta, o candidato precisa dos mesmos campos na listagem. Registre só respostas bem-sucedidas e preserve páginas vazias intermediárias. Suspenda a operação se uma resposta indicar listagem incompleta ou se o limite de páginas da janela for alcançado antes da resposta final.

```sh
python3 tools/sces_native_reconcile.py --page-manifest "$pages" \
  --parent-id "$test_folder_id" --opaque-name "$opaque_name" \
  --ciphertext-bytes "$ciphertext_bytes" --max-pages "$page_budget" \
  --candidate-metadata "$metadata_for_exact_id" \
  --private-result "$private_selection"
```

Passe `--expected-attempt-id` quando houver ID de uma tentativa anterior. Use um caminho de seleção único por decisão. Leia o resultado privado somente se o estado da execução atual for `readback_required`, que identifica um candidato a recuperar por ID. Use os metadados atuais da verificação por ID e siga o readback cifrado, SHA-256, AEAD e recibo do fluxo de publicação. Havendo homônimos, somente um ID anterior exato pode ser selecionado. `absent` descreve a listagem percorrida. A decisão de upload continua sujeita ao escritor exclusivo, à reserva persistente e aos limites operacionais. A leitura paginada pode mudar durante o percurso, portanto a ferramenta rejeita inconsistências detectadas e a automação de produção ainda depende de teste no plugin. Transcrições e resultados ficam fora do GitHub e dos logs públicos.

## Restauração fria e limites

Materialize o índice cifrado e os objetos por ID em uma nova sessão autorizada. Conserve um mapa privado de ID para caminho local. Passe a `tools/sces_restore.py` o executável, a chave, o mapa, o índice recebido, os três SHA-256 independentes e uma raiz nova e privada. A ferramenta autentica exatamente os bytes cifrados pinados, confere a ordem dos objetos e compara os bytes restaurados com o SHA integral. Retente na mesma raiz para reutilizar objetos já autenticados. Para provar uma recuperação sem o CAS anterior, use outra raiz e outro ambiente quando disponível.

O piloto de recuperação materializa os envelopes localmente, mantém um CAS de recuperação e grava o bruto. O pico de disco inclui essas cópias e os insumos que ainda existirem. A reserva limita envelopes pendentes, sem limitar o tamanho do CAS de um artefato nem provar staging sustentável da campanha. A restauração ainda usa um mapa privado materializado, sem auditoria distribuída. A API nativa do plugin depende da sessão do agente. Retomada demonstrada entre objetos e depois de upload pendente de confirmação, com SHA pinado. A retomada de bytes dentro de um upload no plugin permanece sem comprovação.

Antes de produção, qualifique recuperação em outro ambiente, guarda da chave e do catálogo privado, cotas efetivas e orçamento de transferência, auditoria e armazenamento. Mantenha a retenção integral, C07 e a Fase 2.6 bloqueada conforme os gates vigentes. [Evidência](../../evidence/phase2-sces.md) · [Preflight](../../reports/phase2-sces-preflight.md)
