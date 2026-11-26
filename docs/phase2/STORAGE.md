# ADR · Armazenamento dos traços da Fase 2

Decisão do Chief Architect Executivo em 2026-11-26. Usar Zstandard nível 1, thread única, checksum de frame e dois hashes SHA-256. Arquivar os bytes brutos integrais em um diretório endereçado pelo SHA-256 do resultado. A escolha cobre baseline v1 e HSF v2 e preserva o contrato original de cada formato. [Formato Zstandard](https://www.rfc-editor.org/rfc/rfc8878.html) · [Resultados medidos](../../evidence/phase2-storage.md)

## Alternativas e justificativa

| Alternativa | Resultado e decisão |
| --- | --- |
| NDJSON sem compactação | Referência de intercâmbio e formato bruto. Os cinco arquivos CAP-06 totalizaram 1.128.809.604 bytes. A permanência simultânea da saída e dos temporários entra no orçamento. |
| Zstandard em fluxo | Nível 1 reduziu o conjunto a 70.795.050 bytes com 1,502 s de compressão agregada nas condições medidas. Nível 3 usou 82.531.527 bytes e 1,927 s. Nível 9 usou 61.829.317 bytes e 11,878 s. Adotar o nível 1 neste incremento pelo equilíbrio de espaço e custo computacional. |
| Binário versionado e delta | O protótipo em Python preservou a ordem e os bytes de dois logs baseline. No maior, binário + Zstd ocupou 10.251.428 bytes, com 15,675 s de codificação e 9,962 s de restauração. Adoção futura requer cobertura de HSF v2, limites de snapshots, revisão do formato e medições de CPU nas classes da campanha. [Protótipo](../../benchmarks/storage/binary_probe.md) |
| Deduplicação | Zstandard trata repetições estruturais no fluxo. O arquivo endereçado por conteúdo compartilha documentos byte a byte idênticos. Os templates do protótipo também removem repetição de campos. O preflight deve considerar arquivos de revisões, mapas e sementes distintos como documentos próprios. |
| Metadados, métricas e traços | O manifesto armazena proveniência e integridade. Métricas podem ser consultadas separadamente. Os bytes integrais do traço continuam disponíveis no frame verificável. |
| Retenção e reconstrução | Manter os artefatos brutos no frame sem perdas e verificar a restauração por SHA-256. A execução determinística com entrada, protocolo e binário fixados é uma verificação adicional. Qualquer retenção seletiva que afete evidência obrigatória exige revisão formal anterior à coleta. |

## Operação

```sh
python3 tools/archive_result.py archive \
  --source result.jsonl --root archives --expected-sha256 SHA64
python3 tools/archive_result.py verify --entry archives/SHA64
python3 tools/archive_result.py restore --entry archives/SHA64 --output restored.jsonl
```

A implementação usa Python 3.11+ e Zstandard CLI. O manifesto v1 descreve tamanho e SHA-256 dos bytes brutos e compactados, codec, perfil e versão do encoder. Ele fica junto de `result.zst`. A compactação, a verificação de ida e volta e a restauração processam os bytes em fluxo. O arquivo fonte é aberto para leitura. A restauração confirma tamanho e hash antes de publicar em caminho novo. O nome final corresponde ao digest bruto e evita publicar duas cópias idênticas.

A publicação cria o estágio no mesmo sistema de arquivos. O diretório e seus arquivos têm permissões privadas. Os publicadores do SWSC compartilham o lock do diretório privado. Sob esse lock, o publicador valida o mesmo arquivo fonte e renomeia somente o estágio completo. Uma tentativa repetida verifica o arquivo já publicado. A rotina rejeita colisões entre publicadores que respeitam o lock, fontes alteradas, arquivos truncados e destinos incompatíveis. Alterações manuais concorrentes no diretório privado ficam fora da garantia de publicação. Se o fsync do diretório falhar após o rename, confira a entrada pelo digest e repita a operação, que é idempotente. Uma interrupção que impeça a limpeza do processo pode deixar um diretório de estágio oculto. O próximo processo só aceita entradas finais verificadas e pode reexecutar a publicação.

O preflight mede coexistência de saída bruta, spools, estágio compactado e artefatos já publicados. A projeção deve separar perfis, dimensões, cargas e mapas, e incluir CPU de compactação, restauração e verificações repetidas. [Plano de capacidade](CAPACITY.md) · [Investigação de CI](../../reports/ci-b-ci01.md)
