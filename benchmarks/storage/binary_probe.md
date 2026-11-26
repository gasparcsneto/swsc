# P2-STORAGE · Protótipo binário reversível

O protótipo conserva os bytes dos logs de resultado baseline JSONL v1. Ele roda em Python 3.12 com biblioteca padrão. A variante compactada usa o Zstandard 1.5.7 disponível no ambiente. A proposta é experimental e não altera o CLI de produção, o esquema de resultados ou o comparador.

## Formato experimental SWSCB v1

O fluxo começa com o magic `SWSCB 0x01 0x0a`. Cada registro recebe uma tag de um byte. A tag 0 precede um comprimento ULEB128 e os bytes literais da linha. A tag 255 encerra o fluxo. Uma tabela versionada em `binary_probe.py` define templates para eventos e estados terminais mais frequentes. O template registra a fase, o tipo e a ordem exata dos campos. Chaves, separadores e quebras de linha são reconstruídos a partir do template.

Campos inteiros usam ULEB128 e índices de dicionário representam strings de porta e motivo. Ciclos de evento são deltas ZigZag em relação ao último evento codificado por template. IDs são deltas em relação ao último evento ou terminal codificado por template. Os campos de ciclo internos usam o ciclo do último evento como base. O bit alto de tags de evento registra sequência explícita quando ela difere da sucessora esperada, inicialmente zero. Cabeçalhos, rodapés e linhas que não correspondem exatamente ao template são literais. Linhas literais mantêm o estado do codec. Por isso, preservar uma linha desconhecida ou um desvio de espaçamento não altera a reconstituição das linhas seguintes.

Cada leitura de linha tem limite de 16.384 bytes e cada varint tem até dez bytes. Os buffers são emitidos em blocos de aproximadamente 64 KiB. O decoder rejeita magic incorreto, tags inválidas, alguns valores fora de faixa, truncamento e bytes após a tag final. O formato é sequencial e não tem índice, reinício por bloco nem verificação criptográfica embutida. Os hashes dos artefatos ficam nos relatórios. O codec não é um validador semântico de logs e o ensaio cobre somente baseline v1.

## Medições locais

Foram usadas duas saídas completas e preservadas do CAP-06. A carga principal de 16×16 tem 703.522 ofertas. O caso de arestas concentradas tem 70.156 ofertas e todas as tentativas foram recusadas por falta de rota. O segundo caso repete poucas formas de evento. Sua taxa de compressão depende dessa característica.

| Entrada | Bytes JSONL | Binário bruto | Binário + Zstd -3 |
| --- | ---: | ---: | ---: |
| 16×16, seed 29 | 621.708.059 | 24.549.587 (3,949%) | 10.251.428 (1,649%) |
| H-P1 seed 0, arestas concentradas | 24.829.664 | 772.245 (3,110%) | 16.521 (0,067%) |

Cada célula de tempo a seguir é uma execução. As etapas escrevem o próprio artefato e a restauração grava um JSONL temporário. O comando `cmp` e o SHA-256 da restauração são verificados fora da janela medida. O tempo de CPU soma a árvore do subprocesso, e o RSS representa o maior pico individual observado pelo Linux. O sistema de arquivos usa o cache do host sem `fsync` de benchmark.

| Entrada e etapa | Parede, s | CPU usuário, s | CPU sistema, s | RSS pico, KiB |
| --- | ---: | ---: | ---: | ---: |
| 16×16, binário codificar | 15,280 | 14,990 | 0,257 | 9.088 |
| 16×16, binário restaurar | 10,138 | 8,362 | 1,720 | 9.216 |
| 16×16, binário + Zstd codificar | 15,675 | 15,373 | 0,597 | 31.104 |
| 16×16, binário + Zstd restaurar | 9,962 | 8,241 | 1,911 | 9.088 |
| H-P1, binário codificar | 0,606 | 0,589 | 0,017 | 9.216 |
| H-P1, binário restaurar | 0,297 | 0,297 | 0,000 | 9.216 |
| H-P1, binário + Zstd codificar | 0,568 | 0,549 | 0,020 | 9.216 |
| H-P1, binário + Zstd restaurar | 0,577 | 0,474 | 0,112 | 9.088 |

Nos dois modos, cada restauração foi igual à fonte byte a byte. O SHA-256 restaurado para 16×16 foi `04284cfaadd638a9fe1d9d72ed51d1634ba97550d7ca4b9dc4881f1d8acce656`. Para H-P1 foi `8a74a85c19d15471a22b0ab3d41d390e32685eae74662b59ff612b8015a971ca`. Os digests das formas armazenadas e os valores integrais das métricas constam dos relatórios. [16×16](binary_probe_mesh16_seed29.json) · [H-P1](binary_probe_hp1_seed0_edge_concentrated.json)

Na bancada separada de Zstd direto sobre o JSONL de 16×16, o nível 1 guardou 36.682.334 bytes e o nível 9 guardou 32.803.487 bytes. O binário + Zstd guardou menos bytes nos dois casos observados, com custo adicional de transcodificação. A bancada direta temporiza descompressão com saída em `/dev/null`, enquanto esta escreve uma restauração temporária. Os tempos de restauração das duas bancadas medem operações diferentes. A viabilidade depende do orçamento de CPU, da diversidade de logs, do procedimento de recuperação e da frequência de leitura. O ensaio não dimensiona a campanha completa nem autoriza adoção. [Zstd direto](zstd-results.json)

## Reprodução

Executar a partir de `benchmarks/storage`, fixando os arquivos de entrada pelos SHA-256 acima:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 binary_probe_test.py -v
bash binary_probe_run.sh "$CAP06/mesh16-seed29-result.jsonl" report-16.json
bash binary_probe_run.sh "$CAP06/hp1-seed0-edge-concentrated-result.jsonl" report-hp1.json
```

O script faz uma restauração de cada vez e só escreve o relatório após verificar as duas restaurações. Reserve espaço para o JSONL temporário e os dois arquivos compactados. As fontes são abertas apenas para leitura. Nenhum arquivo do benchmark é usado na simulação.
