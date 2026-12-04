# Motor experimental de armazenamento local SCES

Tarefa P2-STORAGE-EDGE. Base `85b8497798b16a5ceeccfabaed8dd24ab32dff3f`, integração do PR #79 com parecer técnico independente por IA. A branch anterior e a área local ignorada `.edge-node/` foram preservadas. O agente Codex implementou e executou a bancada. A revisão desta branch é independente da do PR #79. [Base no GitHub](https://github.com/gasparcsneto/swsc/commit/85b8497798b16a5ceeccfabaed8dd24ab32dff3f)

A [remediação](sces-storage-engine-remediation.md) atualiza o protocolo de escrita, reconciliação e orçamento do índice. As medições abaixo foram obtidas antes dessa mudança.

## Formato e operação

O protótipo `SWSCST01` grava arquivos `.s1` no diretório privado da bancada. Cada arquivo contém envelopes AEAD de membros, um catálogo cifrado e um trailer com magic e comprimento do catálogo. Os membros de até 4 MiB brutos reutilizam Zstandard nível 1 e AES-256-GCM do SCES. Um domínio autenticado específico vincula catálogo, identificador e membros. O catálogo guarda o SHA-256 do artefato, tamanho bruto e referências ordenadas com SHA-256 bruto e cifrado, offset, comprimento cifrado e tamanho bruto. A validação rejeita lacunas, sobreposição, extensão ociosa, duplicatas inconsistentes e limites excedidos. A leitura seletiva autentica o catálogo completo e compara a linha SQLite antes de buscar os bytes do membro. O custo do catálogo cresce com o número de referências. A trilha de produção e o formato SCES v1 permanecem separados do `SWSCST01`. [Implementação](../tools/sces_storage.py)

`Storage.put` recebe um stream, tamanho e SHA-256 já fixados. Usa um escritor exclusivo e até dois trabalhadores de compressão, com lotes de até dois blocos e prazo de compressão de 60 s por chamada. Disputa pelo escritor retorna imediatamente ao chamador. `Storage.read` pode fornecer um membro ou iterar o artefato completo, com verificação final do SHA-256 ao esgotar a iteração. `Storage.restore` escreve em staging, verifica o bruto integral, sincroniza e publica por ligação exclusiva. Reenvio do mesmo identificador exige o mesmo tamanho e pin e verifica o ciphertext existente. Deduplicação ocorre dentro do contêiner e mantém cada referência lógica, inclusive repetições. Ela assume resistência a colisão do SHA-256 e preserva a reconstrução integral.

A publicação usa fsync do arquivo, hard link exclusivo e fsync do diretório. O contêiner publicado é somente leitura por modo de arquivo e imutável pela API. SQLite é índice derivado e pode ser reconstruído após publicação interrompida ou perda do cache. A reconciliação percorre os arquivos finais, autentica catálogos, verifica os SHA-256 cifrados e substitui o cache por uma base sincronizada. Sidecars anteriores são preservados fora do nome ativo. O checkpoint é o contêiner completo. Após interrupção durante um contêiner, a parte fica fora do índice e a tarefa pode ser repetida desde a origem. Ausência de mídia independente e testes de queda de energia limita a evidência de durabilidade.

## Controles de capacidade

O orçamento histórico mantinha **100 GiB** de reserva na admissão. Antes de abrir staging para um contêiner com bruto de `R` bytes, exija pelo menos `100 GiB + ceil(R / 4 MiB) × 5 MiB + 25 MiB` livres. Reconfira espaço enquanto escreve. Durante restauração atômica, dimensione também o bruto integral. O cálculo inclui margem para envelopes e catálogo introduzidos pela operação e é uma verificação de admissão. Processos de fora do SWSC podem consumir espaço no volume compartilhado entre verificações. Um volume com cerca de 331 GiB livres oferece cerca de 231 GiB acima da reserva naquele instante. Esse saldo não é cota dedicada.

| Próxima etapa lógica | Staging conservador por contêiner | Estado |
| ---: | ---: | --- |
| 512 MiB | 0,649 GiB | Adiada |
| 1 GiB | 1,274 GiB | Adiada |
| 2 GiB | 2,524 GiB | Adiada |
| 5 GiB | 6,274 GiB | Adiada |
| 10 GiB | 12,524 GiB | Adiada |
| 25 GiB | 31,274 GiB | Adiada |
| 50 GiB | 62,524 GiB | Adiada |

A progressão exigiu igualdade SHA-256 dos brutos, leitura seletiva válida, reserva, pressão livre a partir de 65%, limite superior do RSS agregado de 384 MiB, aumento de swapout de até 256 MiB por caso e prazo de 120 s por processo. Sem leitura térmica utilizável de `pmset -g therm`, a bancada limitou a progressão a 256 MiB e interrompeu antes de 512 MiB. A recomendação inicial é um escritor, dois trabalhadores, jobs em série e **64 MiB lógicos por contêiner**. O limite qualificado nesta bancada é 256 MiB lógicos. O tamanho lógico refere-se ao bruto. Nos pseudoaleatórios, o contêiner físico ficou próximo desse tamanho com a sobrecarga de Zstandard, AEAD, catálogo e trailer. Nos dados repetitivos ou estruturados, a diferença entre tamanho lógico e físico é parte do resultado. A progressão maior exige telemetria térmica utilitária ou ensaio supervisionado com critério prévio, além de repetição das portas de memória e capacidade.

## Medições no MacBook Air Intel

| MiB lógicos | Fonte | Contêiner B | SQLite B | Escrita MiB/s | Leitura MiB/s | Seletiva ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 10 | Repetitivo | 673 | 16.384 | 43,8 | 61,9 | 48,2 |
| 10 | Estruturado | 199.193 | 16.384 | 20,1 | 59,6 | 40,9 |
| 10 | Pseudoaleatório | 10.486.597 | 16.384 | 15,4 | 42,2 | 69,6 |
| 64 | Repetitivo | 469 | 16.384 | 104,1 | 66,0 | 43,1 |
| 64 | Estruturado | 1.062.504 | 16.384 | 18,8 | 64,6 | 47,9 |
| 64 | Pseudoaleatório | 67.112.683 | 16.384 | 16,1 | 45,0 | 74,4 |
| 128 | Repetitivo | 469 | 24.576 | 117,5 | 64,4 | 48,8 |
| 128 | Estruturado | 2.124.796 | 24.576 | 19,6 | 64,3 | 45,3 |
| 128 | Pseudoaleatório | 134.225.148 | 24.576 | 15,7 | 43,5 | 77,3 |
| 256 | Repetitivo | 468 | 32.768 | 126,6 | 58,0 | 51,3 |
| 256 | Estruturado | 4.249.337 | 32.768 | 19,3 | 64,8 | 49,2 |
| 256 | Pseudoaleatório | 268.449.998 | 32.768 | 16,5 | 42,9 | 70,6 |

A indicação de 64 MiB é um compromisso observado entre vazão no pseudoaleatório, menor reprocessamento após interrupção e menor domínio de falha por contêiner. O ganho de vazão em dados estruturados acima de 64 MiB foi pequeno nesta amostra. Cada cenário teve uma execução final e tempos de relógio de ponta a ponta, sem inferência estatística. A leitura integral faz AEAD, descompressão e SHA-256. A latência seletiva inclui abertura, autenticação do catálogo e consulta SQLite. A amostra de 4 MiB pseudoaleatória do caso de 64 MiB consumiu 95.5 ms de compressão e 100.9 ms de descompressão, incluindo início do subprocesso. AES-GCM sobre o frame levou 5.03 ms para selar e 4.03 ms para autenticar e abrir. SHA-256 sobre o bruto levou 12.32 ms. [Recibo bruto](../evidence/sces-storage-engine/progressive.json)

O maior limite superior estimado de RSS agregado foi 87,4 MiB, pela soma dos picos do pai e de até dois filhos. Sem amostra simultânea da árvore, a soma é um limite conservador para estes processos, não uma medição instantânea. O maior CPU médio por caso foi 34,3% de quatro threads lógicas. A memória livre reportada pelo sistema ficou em pelo menos 79% nas amostras de fronteira e a maior variação de swapout por caso foi 94.588.928 B. O staging do contêiner tem o comprimento do arquivo final, com o link no mesmo volume compartilhando os blocos. O recibo separa alocação residente de orçamento de staging. A amplificação medida é o piso lógico de bytes alocados do contêiner e SQLite dividido pelo bruto, excluindo journal temporário, metadata do APFS e amplificação física do SSD. [Recibo e ambiente](../evidence/sces-storage-engine/)

## Projeção hipotética para 2,87 TB

Para **2,87 TB decimais** de bruto, lotes lógicos de 64 MiB dão cerca de 42.767 contêineres. Aplicando a razão de alocação do caso pseudoaleatório (1.000305) ao volume todo, o piso projetado é cerca de 2,871 TB, mais a reserva de 100 GiB e staging de trabalho. A taxa desse caso extrapola para cerca de 47,3 h de escrita e 16,9 h de leitura verificável. O índice real será compartilhado, com tamanho e custo de transação dependentes da ocupação. O modelo pressupõe condições sustentadas que a bancada não demonstrou. O SSD disponível não comporta o cenário pseudoaleatório integral; compressibilidade da campanha, retenção durável e recuperação em ambiente separado não foram inferidas desta amostra.

## Verificação e reprodução

Use o Python e Zstandard locais com `PATH` apontando para `.edge-node/python/bin` e `.edge-node/bin`. Use `TMPDIR` privado dentro de SWSC. O benchmark usa fonte determinística em streaming, semente `SWSC edge storage benchmark v1`, entrada repetitiva, estrutura JSON com uma faixa de 64 KiB de entropia por segmento e SHAKE-256 pseudoaleatório por segmento. A chave pública de fixture serve apenas a este benchmark. Nonces são aleatórios. As provas comparam o SHA-256 bruto, não os bytes aleatórios dos envelopes.

```bash
edge="$PWD/.edge-node"
export PATH="$PWD/benchmarks/edge-node/darwin-bin:$edge/python/bin:$edge/toolchain/bin:$edge/bin:$PATH"
export LC_ALL=C LC_CTYPE=C PYTHONDONTWRITEBYTECODE=1 TMPDIR="$edge/tmp"
export CARGO_HOME="$edge/cargo" CARGO_TARGET_DIR="$edge/target" CARGO_BUILD_JOBS=2
mkdir -p "$edge/storage-engine"
python3 -m unittest discover -v -s tests -p sces_storage_test.py
python3 -m unittest discover -v -s tests -p drive_archive_test.py
python3 -m unittest discover -v -s tests -p 'drive_crypto*_test.py'
python3 -m unittest discover -v -s tests -p sces_crypto_test.py
python3 -B benchmarks/sces/container_probe.py --file-handoff
cargo fmt --all -- --check
cargo clippy --offline --locked --all-targets -- -D warnings
cargo test --offline --locked --all-targets
python3 -B benchmarks/storage-engine/progressive.py "$edge/storage-engine" \
  --out "$edge/storage-engine/results.json"
```

A bancada reproduziu encerramento inesperado antes e depois do link final, partes incompletas, retomada, perda e corrupção de SQLite, ciphertext alterado, disputa de escrita, tarefas duplicadas, fsync injetado, espaço insuficiente simulado e stream com leituras curtas. A CLI Drive Archive retorna código 1 e diagnóstico conciso quando Zstandard expira. Os testes exercitam timeout ao selar o índice após gravar partes e na descompressão após restaurar a primeira parte. Em ambos os casos, o caminho final fica ausente e as partes retomáveis permanecem na bancada. O teste de Rclone local foi pulado por dependência ausente. [Evidências](../evidence/sces-storage-engine/)

B-SCES-REVIEW segue aberto, a Fase 2.6 permanece bloqueada e a retenção integral continua vigente. C01–C08 e pins C07 foram preservados. Duke OS permanece somente leitura. Nenhum serviço persistente ou transporte científico integra este protótipo.
