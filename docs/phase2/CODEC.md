# Codec de evidências em blocos

P2-CODEC é uma avaliação técnica. O binário `evidence_codec` aceita bytes de logs, preserva o conteúdo original e trata as linhas canônicas frequentes do SWSC como templates. O perfil de simulação e as APIs de campanha seguem usando seus formatos atuais. A ferramenta usa Rust seguro, `std` e a implementação SHA-256 já presente no lockfile.

```sh
cargo build --release --locked --offline --bin evidence_codec
target/release/evidence_codec encode result.jsonl evidence.swscwc
target/release/evidence_codec decode evidence.swscwc restored.jsonl
cmp result.jsonl restored.jsonl
```

`-` seleciona stdin ou stdout. A leitura e a verificação continuam até o rodapé. Em stdout, blocos já verificados podem ter sido emitidos quando um erro posterior for detectado. Use a saída de arquivo para publicação exclusiva ou verifique o código da cadeia inteira com `pipefail`.

## Versão experimental 1

O magic de oito bytes é `53 57 53 43 57 43 01 0a` em hexadecimal. Cada bloco tem até 262.144 bytes originais. O codificador escolhe tags compactas somente quando o payload resultante for estritamente menor do que o bloco original.

| Registro | Campos, na ordem de leitura |
| --- | --- |
| Payload por templates | Tag `01`, comprimento original `u32`, comprimento armazenado `u32`, SHA-256 dos bytes originais em 32 bytes, payload |
| Payload literal | Tag `02`, dois comprimentos `u32` iguais, SHA-256 em 32 bytes, bytes originais |
| Rodapé | Tag `00`, número de blocos `u64`, número de bytes originais `u64`, SHA-256 dos bytes originais em ordem |

Os inteiros fixos do quadro são little-endian. Cada bloco por templates reinicia o estado de ciclos, IDs de pacote e sequência. O parser reconhece construções canônicas exatas de eventos e terminais. Campos numéricos usam ULEB128, com até 65 bits para os deltas ZigZag sobre diferenças entre `u64`. A sequência de evento esperada começa em zero, avança após cada evento por template e usa representação explícita quando diverge. Motivos e portas usam tabelas fixas. O código define as tags, os dicionários e o posicionamento de campos da versão 1.

A tag interna de literal preserva qualquer sequência que não corresponda a um template. Cabeçalhos, rodapés de log, controles, commits, confirmações, descritores de resposta, grafias alternativas e fragmentos de linha entram como bytes literais quando aplicável. A fronteira de bloco pode cortar uma linha, inclusive uma captura grande de sucesso HSF. A fragmentação permite memória limitada sem introduzir um teto adicional por linha. O decoder pode verificar cada bloco sequencialmente sem consultar o anterior. A ferramenta também verifica rodapé, delimitador final e ausência de bytes adicionais.

## Integridade e publicação

A verificação de blocos e do SHA-256 global detecta corrupção, omissão, reordenação e truncamento. Os digests verificam integridade do transporte. O aceite como evidência exige conferir o SHA-256 do log restaurado contra o digest esperado e mantido externamente. Um digest recalculado dentro do arquivo não estabelece proveniência. A ferramenta não verifica a semântica da simulação.

Para um destino de arquivo, a saída usa um temporário exclusivo no mesmo diretório, privado no Unix. O codec finaliza e sincroniza o arquivo antes de publicar por hard link exclusivo no mesmo sistema de arquivos. Uma colisão conserva o destino existente. O temporário é removido e o diretório pai é sincronizado depois da publicação. Entradas e saídas que resolvem para o mesmo arquivo são recusadas, inclusive por hard link no Unix. Uma falha anterior ao link mantém o nome de destino disponível para nova tentativa. Uma falha de I/O posterior ao link pode deixar o arquivo completo publicado. Confira sua integridade externa antes de liberar um novo nome para execução. Os nomes experimentais não constituem um esquema oficial da campanha.

## Bancada local

A comparação mede Zstd direto no JSONL, o codec de blocos e o codec seguido de Zstd. A decodificação é consumida por SHA-256 em pipe, com o mesmo verificador nas três alternativas. A medição retém um arquivo compacto de cada vez e revalida o arquivo de origem. Os controles curtos cobrem modos, mapas, cargas e tamanhos de pacote distintos. Eles não substituem coortes integrais. [Relatório](../../reports/phase2-codec.md)
