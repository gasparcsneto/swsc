# C07 — Auditoria local de desbloqueio

**Recuperação independente e congelamento executável continuam pendentes.** A verificação usou código e pins da main `2b18b10340f84f2c42d835ca2d12e1f8e0a733a4` em diretórios novos na VM existente. Nenhum resultado da campanha foi coletado e o genésico continua com zero recibos de campanha. A hipótese, as sementes, os denominadores, os oráculos e o binário científico selecionado foram preservados. [Recebimento e medidas](../evidence/c07-unlock-local.json) · [C07](../docs/phase2/C07-FREEZE.md)

## Plano, recibos e materialização

- Recompus o plano de 4.710.077 bytes e o índice de entradas de 2.833.070 bytes. Confirmei 9.600 execuções principais, 960 de sensibilidade, 390 H-P1, 120 H-S2, 1.110 grupos de traços e 177 fixtures dirigidas. O script de auditoria recalculou a raiz Merkle e o checkpoint de gênese diretamente dos bytes canônicos, em implementação separada de `plan_tree`. Comparei os 120 vínculos H-S2 a seus dois IDs, configurações, traços, política e contagens no índice. As 8.657.603 ofertas e 7.869.913 ofertas em coorte coincidiram. Esta auditoria dos 120 vínculos é estática. [Verificador](../benchmarks/c07/unlock_audit.py) · [Âncoras](../benchmarks/c07/execution-candidate-v1.json)
- Criei um SQLite a partir do plano exato e do genésico, sem banco anterior. Em uma raiz temporária de teste, apliquei prefixos de 3 e 5 recibos sintéticos. Recalculei os elos, recuperei outro SQLite apenas a partir dos recibos e da âncora de teste e auditei as 11.070 posições do plano. A auditoria leu 472 bytes de artefatos marcados como fixtures sintéticas. Checkpoint obsoleto, corpus incompleto, troca do pin de traço, alteração de artefato sem mudar o tamanho e pin errado do plano foram recusados. Os oito recibos de teste não foram usados como evidência de resultados. [Índice incremental](../docs/phase2/EFF_INDEX.md)
- Regerei o maior traço de entrada fixado, com 48.822.167 bytes e 705.662 ofertas, sem realizar a execução correspondente. Conferi o SHA-256 do traço e do cenário e validei somente o cenário com o binário recuperado. Também regenerei o par de entrada H-S2 de 175.483 ofertas e reproduzi a prova de projeção, usando os 44.838.912 bytes alocados para o par. As duas amostras foram processadas em sequência. A medida do maior traço se refere a insumo. O staging end-to-end do maior resultado continua no escopo de capacidade. [Materialização](../benchmarks/c07/unlock_materialize.py) · [Âncoras de traços](../benchmarks/c07/trace-pins-v1.tsv)

A auditoria reproduziu o plano `91bbb10c9873cea6b24acf3765afe98231de96ef96f96980ab15cb41ce917b6a`, a raiz `7fda7d786b140c64be6f298186a5563ff2d3e934912ce53555cd981fd7d52bed` e o genésico `a7db843ec3cb8a1678924165b912dee1a793a58cfe784b363aca64aec34c6660`. [Plano executável candidato](../benchmarks/c07/execution-candidate-v1.json)

As provas reproduzíveis com fonte pública e fixtures têm execução própria em CI, com jobs separados para entradas e build e sem acesso à custódia. O resultado de cada job registra o SHA de checkout e mantém separado o escopo de recuperação sintética. [Provas independentes](c07-independent-controls.md)

## Ferramentas e build a frio local

Comparei os 21 blobs Rust com a árvore Git do commit fonte `787740ebe6dd2b03b870bc03944b0ae4eafd9740` e copiei as fontes exatas para um diretório vazio. Criei um cache-semente novo com 21 arquivos `.crate` verificados pelo SHA-256 de `Cargo.lock`, totalizando 2.047.147 bytes, e os metadados esparsos correspondentes. A compilação offline, com fonte, cache e alvo novos, reproduziu os bytes exatos do binário, manifesto e SBOM. Foram 10,874 s e 81.268.736 bytes no pico amostrado da área de trabalho, medido em intervalos de 0,2 s. O binário reproduzido tem 1.483.736 bytes e SHA-256 `38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8`. O runtime Linux incluiu os três componentes ELF diretos já pinados. A toolchain, o compilador nativo, a libc e o carregador foram lidos da VM atual. Custódia durável dessas dependências e reprodução em outro host seguem pendentes. [Build](../docs/phase2/BUILD.md) · [Manifesto](../benchmarks/c07/binary-candidate/manifest.json) · [SBOM](../benchmarks/c07/binary-candidate/sbom.json)

## Ensaio do produtor até a âncora externa

Em um plano pequeno e distinto do plano C07, rodei duas fixtures sintéticas com o binário selecionado, uma baseline e uma HSF. A retomada do produtor v2 revalidou os dois manifestos. O verificador de arquivo reabriu e conferiu o Zstandard integral. Mapeei a identidade do manifesto e do plano para dois recibos do esquema existente, com SHA-256 e tamanho do manifesto e do payload. O CLI do índice criou e guardou um checkpoint de teste fora do SQLite. Outro diretório recebeu somente plano, arquivos e recibos. O CLI recuperou o índice e passou na auditoria completa desse plano de teste. Alterar um payload de mesmo tamanho causou recusa. Os brutos sintéticos somaram 4.736 bytes. Essa etapa fez a ponte em um script de qualificação sem mudar o produtor, o índice ou o mecanismo de armazenamento. [Ensaio sintético](../benchmarks/c07/unlock_receipt_drill.py)

## Reproduzir as provas locais

Use uma raiz de trabalho privada vazia fora do checkout. O exemplo recebe `C07_TRACE_GENERATOR` como executável correspondente a `examples/c07_trace_pins.rs` e `C07_RECOVERED_BINARY` como o binário científico com SHA-256 selecionado.

```sh
mkdir -m 700 "$C07_WORK" "$C07_STAGE"
python3 -B benchmarks/c07/freeze.py --check
python3 -B benchmarks/c07/hp1_maps.py --check
python3 -B benchmarks/c07/input_pins.py --check --index-out "$C07_WORK/inputs.json"
python3 -B benchmarks/c07/plan_candidate.py --check --plan-out "$C07_WORK/plan.json"
python3 -B benchmarks/c07/unlock_audit.py "$PWD" "$C07_WORK" "$C07_STAGE"
python3 -B benchmarks/c07/unlock_materialize.py "$PWD" "$C07_WORK/inputs.json" \
  "$C07_STAGE" "$C07_TRACE_GENERATOR" "$C07_RECOVERED_BINARY"
python3 -B benchmarks/c07/unlock_receipt_drill.py "$PWD" "$C07_RECOVERED_BINARY" "$C07_STAGE"
```

Para o build, siga o perfil P2-BUILD com o recibo e o manifesto de `benchmarks/c07/binary-candidate/`. Use SHA-256 `5af55a74356c5a97201a70fdd347b381f2b90342c557bd6c9e6fce863c3bafff` para o recibo fonte e `3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8` para o manifesto. A prova local reutilizou os executáveis Linux já instalados, verificáveis pelo manifesto. [Perfil P2-BUILD](../docs/phase2/BUILD.md)

## Saída do bloqueio existente

`B-C07-ENTRIES` exige recuperar os insumos e o ambiente do binário de fontes duráveis autorizadas em outra instância ou em outro host qualificado. Compare código, ferramentas, binário, cenários, traços, política, sementes e pins ao plano exato sem ler arquivos ou caches da VM produtora. Em seguida, repita o percurso validado em lote sintético no armazenamento de destino e numa recuperação separada, preservando a âncora externa. A adoção em produção ainda exige decidir a raiz de arquivos recuperáveis pela rota de transporte, estabelecer onde persistir os checkpoints externos e qualificar a emissão e reconciliação de recibos diante de interrupção e concorrência. Documente também o custo do produtor v2, que revalida seu prefixo na retomada mesmo quando o índice usa leitura incremental. A auditoria do índice não substitui validação semântica feita pelo produtor. Preserve o genésico de campanha separado de qualquer lote de teste. O proprietário só precisa intervir se for necessária configuração de custódia, autorização de fonte ou alocação de ambiente que a sessão não consegue realizar. [Retomada](../docs/phase2/RESUME.md) · [Índice](../docs/phase2/EFF_INDEX.md) · [Impedimentos](../BLOCKERS.md)
