# P2-DURABLE-NATIVE · Validação cruzada do conector

Base SWSC `3d4bdcb13adef26ee9ba612b6285d4fb062da405`, após os PRs #46–#47. A pasta de teste indicada pelo Supervisor foi o único destino dos binários. O conector autenticado consultou o perfil e retornou os metadados da pasta e de cada arquivo por ID. Nenhum identificador de perfil, segredo ou URL temporária foi registrado. O perfil não incluiu cota; a resposta normalizada de metadados não trouxe SHA-256 nem MD5. A listagem de fechamento conservou nome, ID, tamanho, data de modificação e indicador de compartilhamento das três referências existentes. [Pasta de testes](https://drive.google.com/drive/folders/13sBtp3koDn8w0lSItoqlQUZP2lIH7g-I) · [Recibos](../benchmarks/native_drive/receipts.json)

## Supervisor para Codex

| Referência | Tamanho declarado | SHA-256 dos bytes locais |
| --- | ---: | --- |
| swsc-test-1MiB.bin | 1.048.576 bytes | `0a3ce9f4e894ee5b730b72ff67b2455bf9f50526cd9334fdef24ab030b53be67` |
| swsc-test-10MiB.bin | 10.485.760 bytes | `7b90a8bd1ae6aa6932e660b87a2088901b2b47f87745e5884ae3eb307e5136a9` |
| swsc-test-100MiB.bin | 104.857.600 bytes | Materialização recusada pelo executor |

Os dois primeiros objetos foram copiados para o filesystem do simulador e lidos integralmente por SHA-256. Os hashes do Supervisor anteriores ao upload não estavam disponíveis para cotejo. No terceiro, `fetch` retornou uma referência Sediment em 8,763 s. `download_file` respondeu `file exceeds the executor transfer limit of 32 MiB`. A referência de 100 MiB fica registrada como obtida no conector. A disponibilidade local e o seu digest estão pendentes. A progressão acima de 100 MiB foi suspensa no caminho testado. [Revisão técnica por IA](../reviews/phase2-native-drive.md)

## Codex para Drive e de volta

| Fixture sintética | Bytes | Upload | Fetch e materialização | Vazão útil ida / volta |
| --- | ---: | ---: | ---: | ---: |
| 1 MiB | 1.048.576 | 8,404 s | 4,044 s | 0,12 / 0,25 MiB/s |
| 10 MiB | 10.485.760 | 10,088 s | 5,378 s | 0,99 / 1,86 MiB/s |

Cada upload retornou um ID novo. A releitura por ID confirmou nome, pai, tamanho e `shared=false` antes do fetch binário. As duas restaurações coincidiram integralmente por `cmp` e SHA-256. O recibo conserva os IDs e URLs estáveis para a verificação pelo Supervisor. [Arquivos e hashes](../benchmarks/native_drive/receipts.json)

Os tempos incluem invocação e resposta de cada operação declarada e a materialização quando indicada. Uma observação por tamanho mede latência útil no ensaio, sem estimar vazão sustentada ou tráfego total. O volume útil comprovado foi 33 MiB, somando 11 MiB dos originais recebidos, 11 MiB enviados e 11 MiB recuperados. Seis arquivos do piloto no workspace ocuparam 34.603.008 bytes lógicos e alocados no ponto de medição. Uma leitura SHA-256 desses seis arquivos com Python 3 usou pico RSS de 9.728 KiB no processo local. RAM e staging internos do conector ficaram fora da medição. [Preflight](../reports/phase2-native-drive-preflight.md)

A fonte sintética é reproduzível com `python3 benchmarks/native_drive/fixtures.py "$DIRETORIO" --run 20261126-native-a --mib 1 10`, em diretório novo. Para cada arquivo, comparar o SHA-256 local com o recibo antes de usar o ID estável como referência. A troca já observada usa a pasta Drive comum entre Supervisor e Codex. Retomada do conector, verificação pelo Supervisor dos novos objetos, restauração em outro executor sem cache e ponte por referências portáveis seguem em aberto. [Procedimento](../docs/phase2/NATIVE-DRIVE.md)

## Estrutura de produção

Após validar leitura e escrita na área de teste, uma busca de metadados restrita ao nome exato SWSC, pasta própria e raiz do Drive retornou zero resultados. A função nativa de criação publicou a pasta SWSC. A releitura informou `shared=false`. Os doze diretórios solicitados foram criados e conferidos vazios, sem alterar compartilhamento nem publicar evidências científicas. A qualificação do backend continua condicionada aos gates de capacidade, integridade, recuperação e C07. [Pasta SWSC](https://drive.google.com/drive/folders/1J9YC_ZQryhZ5R-woV05t_CZcL9qd4w7H) · [Inventário de IDs](../benchmarks/native_drive/receipts.json)

## Critérios para B-REGEN-DURABLE

| Critério | Estado verificável |
| --- | --- |
| Acesso autorizado | Comprovado no conector nativo para as áreas SWSC usadas. |
| Capacidade suficiente | 5 TB nominais informados; cota residual e margem efetiva pendentes. |
| Upload e download reais | Ida e volta comprovadas com 1 e 10 MiB. O executor recusou o arquivo de 100 MiB. |
| SHA-256 | Confirmado contra a fonte para as duas fixtures do Codex. Hash local registrado para as duas referências materializadas. |
| Sessões distintas | Objetos do Supervisor recuperados via pasta comum. Restauração dos novos uploads em outro executor e Modo B pendentes. |
| Persistência | Lista e recuperação imediatamente após o upload. Prova independente sem cache permanece pendente. |
| Proteção do acervo | Metadados de compartilhamento preservados; ensaio com sintéticos. Qualificação de cifragem, recuperação de chaves e controles de produção seguem pendentes. |
| Zero Additional Cost | Piloto usou o conector e a conta existentes. Viabilidade sem custo adicional da campanha e limites acumulados ainda precisam de verificação. |

B-REGEN-DURABLE e B-P2-6-CAP continuam abertos. A retenção integral comprimida segue vigente. [Estado](../PROJECT_STATE.json) · [Orçamento](../reports/phase2-native-drive-preflight.md)
