# C07 · Congelamento lógico do protocolo e da análise

O inventário v1 fixa a enumeração de execuções, as condições, a ordem das sementes e a derivação dos subplanos estatísticos a partir da base `43313495ccdbd15b76a4f4db5381b7ef0980229b`. Ele vincula 23 fontes versionadas pelo SHA-256 de seus bytes e usa os critérios do protocolo documental aceito. O SHA-256 do inventário é `45fa6f84cb8247f613f055551b9ec3e8b5efdebd42366a3c59248ffca7bf6283`. O plano executável ainda requer os hashes de todas as entradas materializadas e do binário selecionado. Nenhuma execução da campanha foi iniciada. [Protocolo](../phase1/PROTOCOL.md) · [Inventário v1](../../benchmarks/c07/freeze-v1.json) · [Gate](../phase1/PHASE2_GATE.md)

## Escopo fixado

| Família | Execuções lógicas | Análise |
| --- | ---: | --- |
| Campanha principal | 9.600 em 160 estratos | 30 sementes de 0 a 29 em cada braço XY e up*/down*. Sete métricas por estrato. H-N2 tem um contraste primário de entrega por tentativa em M3, malha 8×8, uniforme, carga 1/100 e pacote de 32 bytes. |
| Sensibilidade de capacidade | 960 em 16 estratos | Malha 8×8, 32 bytes, M0 ou M3, latência de enlace de um ciclo e dois slots conforme o protocolo. Pareamento de rotas separado da análise primária. |
| H-P1 | 360 falhas positivas e 30 controles comuns | Falha de tile ou aresta. Cada semente emparelha mapas concentrado e disperso nos níveis 1%, 5% e 10%. O contraste de arestas a 5% exige decisão conjunta das duas métricas primárias. |
| H-S2 em carga | 120 braços HSF | Malha 8×8, uniforme, XY, 32 bytes, M0 e quatro cargas. Cada braço HSF nas quatro cargas corresponde a um braço baseline já enumerado, sujeito à equivalência das entradas. |
| Casos dirigidos | 177 entradas no índice histórico | O índice e os casos versionados são âncoras de verificação. Os oráculos e a lista normativa permanecem definidos pelo protocolo e pelo contrato de verificação. |

As ofertas principais somam **1.732.052.880**, com 157.390.960 no aquecimento e 1.574.661.920 na coorte. Os intervalos são `[0,1000)`, `[1000,11000)` e `[11000,21000)` para aquecimento, medição e drenagem. As métricas por oferta e por admissão usam o denominador da mesma coorte, com estados censurados preservados. As métricas de vazão usam commits na janela e 10.000 ciclos no denominador. Em H-P1, o alcance primário usa os 128 × 128 pares originais de computação–memória. A derivação do inventário usa as contagens por geometria, carga e semente já verificadas no preflight. Um digest do índice de contagens identifica essa enumeração. Os hashes de traços no plano executável são um registro separado. [Contagens](../../benchmarks/preflight/counts.json) · [Métricas](SCIENTIFIC-STATISTICS.md)

## Inferência

Cada contraste compara braço positivo menos braço negativo. Para roteamento, isso significa up*/down* menos XY. Para H-P1, significa disperso menos concentrado. O subplano H-P1 fixa bytes úteis por tentativa e a fração de pares originais conectados. Ambos os limites inferiores precisam ser positivos para sustentar o contraste conjunto de arestas a 5%. Um limite superior menor ou igual a zero em qualquer componente refuta a previsão conjunta. O IC que não sustenta nem refuta permanece inconclusivo. H-N1, H-N3, H-M1, H-S1 e H-S2 analítico seguem os oráculos dirigidos do protocolo. [Protocolo](../phase1/PROTOCOL.md#janelas-métricas-e-teste)

Preserve os 30 pares em ordem crescente e use média pareada, 10.000 reamostragens de tamanho 30, SplitMix64 reiniciado em `0x6A09E667F3BCC909` por contraste e rejeição modular. O IC de 95% usa os postos 250 e 9.750, indexados a partir de um. Para H-P1 primário, os dois componentes usam a mesma reamostragem de índices de semente. Uma execução ausente e uma métrica observada com valor indefinido têm estados distintos. Os contrastes primários permanecem inconclusivos se faltarem pares definidos. Os exploratórios podem emitir IC secundário quando todas as execuções estiverem presentes e houver pelo menos dois pares definidos. Nenhum estado autoriza repor uma semente ou excluir um resultado negativo. [Contrato estatístico](SCIENTIFIC-STATISTICS.md)

## Verificações realizadas sem coleta

- A geração canônica produziu 182 subplanos e 1.244 contrastes no formato de P2-STAT. O agregador aceitou todos com recibos vazios e retornou `incomplete_runs` para os 1.244 contrastes.
- A preparação de entradas de 2.5 reproduziu o inventário histórico de 20 configurações e dois traços. O arquivo gerado foi comparado byte a byte com a referência.
- O controle H-S2 de 6.937 ofertas reproduziu o registro histórico de entradas. A projeção `id`, `cycle`, `source`, `destination` e `bytes` coincidiu em todos os registros dos traços v1 e v2. Os SHA-256 dos arquivos completos diferiram conforme esperado.

```sh
python3 -B benchmarks/c07/freeze.py --check --analysis-out "$analysis_directory"
python3 -B verification/full_traces.py --prepare-only --out "$validation_directory"
cmp verification/records/frozen-full-inputs.json "$validation_directory/inputs.json"
```

Use um diretório novo para cada materialização. O primeiro comando compara o inventário canônico, verifica os 23 pins de fonte e grava os subplanos. Os SHA-256 dos subplanos são derivados da geração canônica e constam do inventário. Os comandos acima geram entradas e metadados, sem chamar o simulador. [Comparações históricas](../../verification/records/frozen-full-inputs.json) · [Entradas H-S2](../../benchmarks/hsf_cap/records/inputs.json)

## Pendências para fechar o gate executável

1. Selecionar e preservar o binário de campanha, a toolchain, o lockfile e o ambiente verificável. Vincular seus hashes ao inventário de execução. O SHA da base identifica fontes. O SHA-256 do binário escolhido ainda está indefinido. [Build](BUILD.md) · [Plano de execução](RESUME.md)
2. Materializar os cenários, traços, políticas HSF e demais controles conforme os casos lógicos. Fixar integralmente o mapa por semente em H-P1, as configurações normalizadas, os contadores por janela, os SHA-256 de cada entrada e a tabela de vinculação aos IDs dos subplanos. Demonstrar restauração dessas entradas e execução de negativos por adulteração antes de autorizar coleta. Os traços materializados nesta verificação são controles históricos.
3. Qualificar a análise em carga de H-S2. O agregador P2-STAT exige SHA-256 idêntico do arquivo de traço em qualquer par. O baseline usa v1 e a projeção HSF usa v2. No controle de 6.937 ofertas, os hashes íntegros verificados foram `0933c395355b8b516691f657d190a0219d4d48dc1dea25e1537d2b5795e2511c` e `1cb5577662c73e3e4bf468247df81f10e7ccf0af6b1655e734c5b614d03756be`. Uma versão futura da análise deve verificar os dois pins e a equivalência da projeção canônica por ID, ciclo, origem, destino e tamanho, com operação autorizada e política HSF fixadas. Tratar o braço divergente como erro. O inventário mantém os pares lógicos, sem emitir um subplano H-S2 executável incompatível. [Comparador P2-STAT](../../tools/scientific_statistics.py) · [Projeção H-S2](../../benchmarks/hsf_cap/prepare.py)
4. Validar de ponta a ponta a associação dos recibos aos hashes dos subplanos e do plano raiz. Demonstrar retomada, auditoria, publicação integral e custódia durável dentro do orçamento vigente. Concluir a revisão técnica independente do plano executável exato antes de coletar. B-CI01, os gates de capacidade e as condições científicas continuam aplicáveis. [Impedimentos](../../BLOCKERS.md)
