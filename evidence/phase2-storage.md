# Evidência P2-STORAGE

A bancada leu cinco saídas completas do CAP-06, verificou seus SHA-256 e mediu dois ensaios por nível com Zstandard 1.5.7. Uma amostra HSF v2 de 175.483 ofertas foi incluída separadamente. O tempo de compressão e descompressão é o subprocesso cronometrado. A descompressão foi medida em `/dev/null`. A segunda leitura de verificação calculou o SHA-256 restaurado. Os 36 hashes conferiram. [Medições completas e comandos](../benchmarks/storage/zstd-results.json)

| Nível | Cinco saídas CAP-06, bytes | Razão bruto/compactado | Compressão, s | Descompressão, s | Pico RSS compressão, KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 70.795.050 | 15,95 | 1,502 | 0,737 | 12.032 |
| 3 | 82.531.527 | 13,68 | 1,927 | 0,718 | 12.032 |
| 9 | 61.829.317 | 18,26 | 11,878 | 0,580 | 16.896 |

A referência bruta soma 1.128.809.604 bytes. O nível 9 economizou 12,7% sobre o nível 1 com 7,9 vezes seu tempo de compressão. A amostra HSF de 384.978.141 bytes virou 26.230.060 bytes no nível 1, 31.015.660 no nível 3 e 22.347.112 no nível 9. Os tempos são somas das médias por caso no ambiente compartilhado, sem controle de cache. [Amostra HSF](phase2-hsf-cap.md) · [Script da bancada](../benchmarks/storage/measure_zstd.py)

A ferramenta de arquivo restaurou byte a byte a maior saída CAP-06. Ela arquivou 621.708.059 bytes em 36.682.330 bytes, com SHA-256 bruto `04284cfaadd638a9fe1d9d72ed51d1634ba97550d7ca4b9dc4881f1d8acce656`. O processo de publicação durou 1,778 s e atingiu 14.336 KiB de RSS. O processo de restauração gravou a saída integral em 2,504 s, com pico de 14.276 KiB. Os tempos incluem verificação e I/O do publicador. [Teste do arquivo de produção](../benchmarks/storage/production-result.json)

O protótipo experimental binário com delta reduziu o mesmo caso a 24.549.587 bytes em binário bruto e 10.251.428 bytes com Zstandard. Dois casos tiveram reconstrução exata e hashes conferidos. O caso maior com transcodificação e Zstandard levou 15,675 s para codificar e 9,962 s para gravar a restauração. Seu maior RSS observado foi 31.104 KiB. O caso de arestas concentradas traz apenas recusas de rota e sua redução não é representativa de tráfego admitido. [Experimento binário](../benchmarks/storage/binary_probe.md)

A suíte de caixa preta verificou resultados HSF v2, bytes binários opacos, publicação concorrente, idempotência, permissões, preservação de arquivos existentes, truncamento, corrupção, colisão, mutação da fonte e falha do compressor. Os testes do protótipo verificaram o round-trip e a falha explícita em dados corrompidos. A codificação selecionada independe da semântica v1/v2 e seu custo não autoriza a coleta integral por si só. [Testes](../tests/archive_result_test.py) · [ADR](../docs/phase2/STORAGE.md)
