# Staging SCES do maior resultado histórico HSF

O ensaio usou o resultado histórico `exploratory-mesh16-load25-seed29`, classificado como `exploratory_outside_hs2`. A origem tem 1.324.289.520 bytes e SHA-256 `2b0eb04d54410a65f00ab788de8c7c7032cf37a106b8ee6dcc28159328e1d9a3`. O arquivo já existia no overlay e permaneceu em leitura. O ensaio não gerou novos resultados científicos. [Registro histórico](../benchmarks/regen/validation-results.json)

O binário `sces` de SHA-256 `7b066059247a0c5d28be3c515977c43883001141c39f10bc11d0bc8c384a8295` e as rotinas SCES existentes foram usados no Linux x86_64 com Python 3.12.14, cryptography 50.0.0 e Zstandard CLI 1.5.7. A igualdade dos 10 blobs locais de código, dependências e insumos de verificação relevantes foi conferida contra a `main` em `2b18b10340f84f2c42d835ca2d12e1f8e0a733a4`.

As duas execuções empacotaram o bruto existente e geraram 141 segmentos distintos. Uma chave de laboratório nova por execução cifrou os segmentos e o índice somente para o ensaio. O caminho local copiou cada envelope cifrado, verificou comprimento, SHA-256 e AEAD sobre os bytes copiados e confirmou os recibos SCES. A restauração usou um CAS inicialmente ausente em processo separado, recebeu apenas o mapa dos envelopes locais, seus pins, a chave sintética e o binário SCES, e recompôs o bruto materializado. Ambos os brutos conferiram em SHA-256 e no `cmp` byte a byte. Inode, tamanho e `mtime` da origem se mantiveram.

| Medida | Execução 1 | Execução 2 |
| --- | ---: | ---: |
| Empacotamento SCES | 4,821 s | 5,111 s |
| Cifra, cópia local, AEAD de releitura e recibos | 1,806 s | 2,178 s |
| Restauração em processo separado e verificação SHA-256 | 8,975 s | 9,625 s |
| Comparação byte a byte | 0,406 s | 0,431 s |
| Objetos cifrados e índice | 141 + 1 | 141 + 1 |
| Total cifrado local | 87.909.366 B | 87.909.329 B |
| Maior envelope de segmento | 680.436 B | 680.436 B |
| Pico observado de staging alocado | 1.678.127.104 B | 1.678.127.104 B |
| Máximo de RSS de filhos no `getrusage` Linux | 25.560 KiB | 26.024 KiB |
| Maior `memory.current` global do cgroup amostrado | 3.950.358.528 B | 3.889.614.848 B |

A amostragem de espaço em 50 ms conta os blocos alocados de cada inode regular uma vez. O pico inclui CAS de produção, envelopes cifrados, cópias de releitura, recibos, CAS de recuperação e bruto restaurado. A origem histórica pré-existente fica fora dessa conta. `memory.current` inclui tmpfs, cache e execuções concorrentes do cgroup. Os tempos descrevem duas amostras locais. A variação de 37 bytes no índice cifrado reflete metadados de recibos de selagens independentes. O pico corresponde a 1,563 GiB, e a fração cifrada observada a cerca de 6,64% do bruto para esta fixture.

O staging usou tmpfs temporário autorizado, com aproximadamente 9,44 GB livres antes do estudo. O overlay da sessão tinha menos de 0,7 GB livres, insuficientes mesmo para o bruto isolado. Esse resultado qualifica a etapa local SCES para o caso histórico, condicionada à disponibilidade de RAM e de tmpfs de tamanho equivalente. O staging não serve de custódia durável. O pico medido também não contabiliza a simulação concorrente nem o custo de materializar outro resultado integral no mesmo lote. Continue a verificar espaço e inodes por lote e reserve o maior pico observado antes de admitir a etapa de armazenamento, junto com os demais processos ativos.

O ensaio não exercitou o Drive, o Rclone no Pi, transferência sustentada ou uma VM distinta. A evidência resolve a medição local de staging deste caso. `B-SCES-QUOTA`, `B-P2-6-CAP`, `B-SCES-REVIEW`, `B-SCES-RECOVERY` e `B-REGEN-DURABLE` continuam dependentes de seus respectivos gates. Nenhum objeto, segredo ou identificador privado saiu da VM.

## Reprodução

O script de bancada recebe o bruto já restaurado conforme o registro REGEN, o SHA pinado, o executável SCES e a raiz do checkout. Use um tmpfs autorizado na instância, se disponível. O script cria e retira somente o diretório efêmero que acabou de criar dentro do scratch. Cada resultado JSON exige um destino novo. As duas execuções usaram o mesmo artefato original em leitura e chaves de laboratório distintas.

```sh
python3 -B benchmarks/sces/staging_probe.py --source "$raw" --binary "$sces" --repo "$checkout" \
  --scratch "$tmpfs_autorizado" \
  --sha256 2b0eb04d54410a65f00ab788de8c7c7032cf37a106b8ee6dcc28159328e1d9a3 \
  --result staging-largest.json
```

[Script](../benchmarks/sces/staging_probe.py) · [Recibos das duas execuções](../benchmarks/sces/phase26-staging-results.json)
