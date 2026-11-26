# P2-CODEC · Restauração exata em blocos

O [codec experimental](../docs/phase2/CODEC.md) testa se a representação compacta de eventos permite conservar mais evidência bruta sob o mesmo orçamento. A restauração é validada contra o SHA-256 externo e conserva a ordem e os bytes de todas as linhas. O código não muda o simulador, o protocolo científico ou o formato oficial de resultados.

## Metodologia

Medimos os seis resultados integrais congelados da validação REGEN, seis controles técnicos de diversidade e quatro casos HSF dirigidos. Nos seis REGEN, o SHA-256 esperado veio da medição de regeneração. Nos seis de diversidade, veio do índice congelado produzido pelo gerador. Nos quatro dirigidos, a comparação usou o digest do original no disco, sem elevar esses casos a amostras integrais. O corpus de diversidade usa 512 ciclos de oferta e 512 de drenagem e inclui N8/N16, M0–M4, uniforme e hotspot, cargas de 1%, 5%, 10% e 25%, pacotes de 32 e 128 bytes e ambos os roteamentos. As combinações são controles técnicos, e o corpus não constitui uma amostra fatorial da campanha.

Comparamos Zstd direto sobre JSONL e o codec por blocos com e sem Zstd externo. Zstd usa nível 1, checksum de quadro e um único thread. Cada caso e variante usa um arquivo temporário de cada vez. A decodificação alimenta o mesmo `sha256sum` por pipe e esse custo integra as medições. O tamanho e SHA-256 da forma armazenada são medidos separadamente. A verificação da entrada antes e depois, o hash da forma armazenada e a remoção dos arquivos temporários ficam fora dos tempos medidos. As medições de codificação escrevem no cache de páginas do host e não incluem a sincronização do método de publicação transacional em arquivo.

Os relatórios registram os tempos de parede e CPU usuário/sistema, a versão de Zstd, o hash do binário, o RSS máximo de um processo da árvore aguardada e os digests das 48 restaurações. Cada célula tem uma execução nova, sem limpeza de cache. O RSS da árvore de comandos inclui shell e hasher e não mede a soma instantânea de todos os processos. Os valores foram observados em Linux x86_64 com Rust 1.85.1. [REGEN integral](../benchmarks/eff_codec/regen-results.json) · [Diversidade e dirigidos](../benchmarks/eff_codec/diversity-results.json)

## Armazenamento observado

| Controle integral | Bytes JSONL | Zstd direto | Codec | Codec + Zstd |
| --- | ---: | ---: | ---: | ---: |
| H-P1 prefixo 65.536 | 134.516.852 | 9.819.744 | 5.873.747 | 3.560.033 |
| H-P1 seed 0 | 143.511.625 | 10.465.531 | 6.260.734 | 3.791.282 |
| N8 seed 29 | 204.243.404 | 13.136.371 | 7.827.788 | 4.076.087 |
| N16 seed 29 | 621.708.059 | 36.682.334 | 24.989.621 | 12.654.253 |
| H-S2 N8 seed 29 | 384.978.141 | 26.230.060 | 41.728.838 | 11.123.304 |
| HSF N16 exploratório | 1.324.289.520 | 87.925.779 | 112.483.250 | 41.825.900 |

As densidades usam o contador de eventos publicado no rodapé e o número de ofertas de requisição. Em HSF, respostas continuam no numerador de bytes e o denominador de ofertas mantém as requisições originais. No baseline N16, JSONL, Zstd direto, codec e codec + Zstd ocuparam 163,06 / 9,62 / 6,55 / 3,32 bytes por evento e 883,71 / 52,14 / 35,52 / 17,99 bytes por oferta. O índice contém os valores e a fração do bruto para todos os 16 casos. [Densidade](../benchmarks/eff_codec/density-results.json) · [Gerador](../benchmarks/eff_codec/measure_density.py)

Nos quatro controles baseline integrais, codec + Zstd ocupou 31,03% a 36,25% do tamanho de Zstd direto. Nos dois HSF integrais, ocupou 42,41% a 47,57%. O codec sem Zstd foi maior do que Zstd direto nos dois HSF. Os registros de commit, resposta, controle e confirmação mantêm representação literal no formato experimental, e Zstd também aproveita a repetição desses registros.

Nos seis casos técnicos curtos, codec + Zstd consumiu 24,09% a 40,20% do tamanho de Zstd direto. A menor fixture dirigida, V05 com leitura negada, teve 1.146 bytes originais, 506 bytes com Zstd direto e 531 bytes com codec + Zstd. A moldura fixa e os campos literais assumem peso maior em artefatos pequenos. Os outros três dirigidos tiveram menor tamanho com codec + Zstd. As 48 restaurações coincidiram com o SHA-256 do original.

## Custo observado

| Controle integral | Zstd direto, codificar / restaurar e verificar (s) | Codec, codificar / restaurar e verificar (s) | Codec + Zstd, codificar / restaurar e verificar (s) |
| --- | ---: | ---: | ---: |
| H-P1 prefixo 65.536 | 0,217 / 0,143 | 0,306 / 0,383 | 0,309 / 0,485 |
| H-P1 seed 0 | 0,242 / 0,160 | 0,318 / 0,434 | 0,329 / 0,511 |
| N8 seed 29 | 0,280 / 0,215 | 0,448 / 0,570 | 0,455 / 0,632 |
| N16 seed 29 | 0,706 / 0,567 | 1,395 / 1,621 | 1,439 / 1,746 |
| H-S2 N8 seed 29 | 0,533 / 0,405 | 0,984 / 1,023 | 0,906 / 1,023 |
| HSF N16 exploratório | 1,751 / 1,299 | 3,020 / 3,737 | 3,278 / 3,955 |

O maior RSS reportado foi 8.576 KiB em cada método nos seis casos integrais. A medição inclui os subprocessos do pipeline e não isola diferenças menores de memória entre codecs. Zstd direto foi mais rápido em ambas as operações em todos os casos integrais observados. O maior arquivo teve 1.324.289.520 bytes de entrada e o maior temporário efetivo, com codec cru, teve 112.483.250 bytes. Houve uma execução de desempenho por célula no binário final. Uma execução preliminar no binário anterior confirmou os mesmos tamanhos e digests armazenados e restaurados nas 48 combinações. As diferenças de publicação em arquivo entre as revisões ficam fora dos comandos de medição em stdout.

## Recortes técnicos de registros

Repartimos os quatro controles dirigidos HSF por tipo de registro e mantivemos a ordem e os bytes de cada linha. Excluímos cabeçalhos e rodapés desse ensaio. Os recortes resultantes não são logs completos. O subconjunto transporte contém eventos e terminais que também carregam estados de pedidos e respostas HSF. O subconjunto memória contém commits com a operação e seu efeito. O subconjunto HSF contém controle, descritores de resposta e confirmação. Essa partição é física por tipo de linha e não separa todas as responsabilidades lógicas dos modelos.

| Tipo de registro | Linhas | Bytes originais | Zstd direto | Codec | Codec + Zstd |
| --- | ---: | ---: | ---: | ---: | ---: |
| Transporte | 127 | 16.343 | 1.481 | 861 | 317 |
| Memória | 8 | 1.480 | 181 | 1.578 | 268 |
| Controle, resposta e confirmação HSF | 13 | 1.372 | 272 | 1.470 | 370 |

Os recortes de memória e HSF usam fallback literal, de modo que o codec cru acrescenta o custo de cabeçalhos e hashes. O recorte de transporte exercita templates densos. As nove restaurações de recortes conferiram por SHA-256. Essas proporções apenas ilustram o comportamento da codificação em registros pequenos e não sustentam extrapolação para a escala da campanha. [Dados dos recortes](../benchmarks/eff_codec/slice-results.json)

## Implicações

O formato cru permite verificar e decodificar cada bloco separadamente. O encapsulamento em um fluxo Zstd reduz o armazenamento, com a estrutura interna recuperada durante a descompressão. A ferramenta atual não expõe índice ou decodificação de intervalo pela CLI. O uso de uma cadeia para armazenamento exige espaço de staging, validação de SHA-256 externo e um procedimento explícito de recuperação. Uma escolha de tamanho de bloco, nível Zstd ou amostra de retenção exige justificativa e números separados. Os dados não estabelecem durabilidade para a campanha inteira nem alteram B-P2-6-CAP.

## Reprodução

```sh
cargo test --locked --offline --bin evidence_codec
cargo clippy --locked --offline --bin evidence_codec -- -D warnings
cargo build --release --locked --offline --bin evidence_codec
python3 benchmarks/eff_codec/measure_codec.py --codec target/release/evidence_codec \
  --regen "$REGEN_RESULTS" --output regen-results-new.json
python3 benchmarks/eff_codec/measure_codec.py --codec target/release/evidence_codec \
  --diversity "$DIVERSITY" --directed "$HSF_DIRECTED" --output diversity-results-new.json
python3 benchmarks/eff_codec/measure_slices.py --codec target/release/evidence_codec \
  --directed "$HSF_DIRECTED" --output slice-results-new.json
```

O teste de arquivo verifica preservação de destino existente e publicação exclusiva após uma tentativa interrompida. Outros testes cobrem perda de blocos por corrupção ou truncamento, mudança de versão, estouros de aritmética e comprimento, códigos inválidos, ordem do fluxo, fragmentos de registros grandes e reconstituição byte a byte. Os testes não simulam falha de energia.
