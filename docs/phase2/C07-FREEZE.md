# C07 · Congelamento lógico do protocolo e da análise

O inventário v1 fixa a enumeração de execuções, as condições, a ordem das sementes e a derivação dos subplanos estatísticos a partir da base `43313495ccdbd15b76a4f4db5381b7ef0980229b`. Ele vincula 23 fontes versionadas pelo SHA-256 de seus bytes e usa os critérios do protocolo documental aceito. O SHA-256 do inventário é `45fa6f84cb8247f613f055551b9ec3e8b5efdebd42366a3c59248ffca7bf6283`. O catálogo posterior de entradas fixa seus SHA-256 e documenta a geração em fluxo. O plano executável ainda depende de custódia, recuperação e vinculação ao binário de campanha. Nenhuma execução da campanha foi iniciada. [Protocolo](../phase1/PROTOCOL.md) · [Inventário v1](../../benchmarks/c07/freeze-v1.json) · [Gate](../phase1/PHASE2_GATE.md)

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

## Mapas H-P1 materializados

O catálogo v1 vincula **390 IDs lógicos** ao mapa físico e a `scenario_faults_sha256`, o hash do campo canônico `faults` da futura configuração. São 360 condições positivas e 30 controles comuns sem falhas. Os mapas usam 256 tiles e 480 arestas físicas não direcionadas. Os três níveis positivos têm respectivamente 3, 13 e 26 tiles ou 5, 24 e 48 arestas falhos. Em cada semente, tipo e arranjo, a verificação exige prefixos estritamente aninhados. Os mapas concentrados respeitam a distância e o desempate do protocolo. Os dispersos usam a permutação Fisher–Yates com SplitMix64 e a semente derivada por tipo. Duas configurações históricas de arestas a 5% para a semente zero também reproduziram os SHA-256 registrados no CAP-06. [Catálogo](../../benchmarks/c07/hp1-maps-v1.json) · [Âncoras históricas](../../benchmarks/cap06/evidence/capacity-v1.json)

O SHA-256 do catálogo canônico é `afa24f6f6f98d1e4937d3345213c6427bedc695d76560ff64dcdbe75e537978f`. Para materializar um cenário, selecione pelo ID, use seus tiles falhos e expanda cada par de aresta em dois arcos ordenados por origem e destino. Compare o SHA-256 do objeto canônico com o campo `scenario_faults_sha256`. A execução usa os hashes do catálogo de configuração completa e traços por semente. O binário de execução permanece sujeito à qualificação do candidato. A geração do catálogo não executa o simulador nem produz tráfego.

```sh
python3 -B benchmarks/c07/freeze.py --check
python3 -B benchmarks/c07/hp1_maps.py --check
```

## Pendências para fechar o gate executável

1. Preservar e recuperar em ambiente independente o binário já selecionado, a toolchain, o lockfile e as dependências verificáveis. Compare a identidade restaurada com o plano fixado. [Build](BUILD.md) · [Plano de execução](RESUME.md)
2. Publicar e recuperar as entradas dos casos lógicos sob custódia autorizada. Usar o catálogo de entradas calculado em fluxo para conferir configurações completas, mapas H-P1, políticas, traços, contadores por janela e IDs dos subplanos. Demonstrar a recuperação e executar negativos por adulteração antes de autorizar coleta. O cálculo do catálogo foi local.
3. Validar no ambiente de campanha a leitura auditável dos vínculos H-S2 antes da coleta, usando controles autorizados. O agregador P2-STAT exige SHA-256 idêntico do arquivo de traço em qualquer par. O baseline usa v1 e a projeção HSF usa v2. No controle de 6.937 ofertas, os hashes íntegros verificados foram `0933c395355b8b516691f657d190a0219d4d48dc1dea25e1537d2b5795e2511c` e `1cb5577662c73e3e4bf468247df81f10e7ccf0af6b1655e734c5b614d03756be`. O adaptador H-S2 verifica os dois pins e a equivalência da projeção canônica por ID, ciclo, origem, destino e tamanho, com operação autorizada e política HSF fixadas. A validação com resultados está restrita aos controles históricos. Tratar o braço divergente como erro. O inventário mantém os pares lógicos. A análise H-S2 usa vínculos e recibos próprios ancorados ao plano v2. [Comparador P2-STAT](../../tools/scientific_statistics.py) · [Projeção H-S2](../../benchmarks/hsf_cap/prepare.py)
4. Validar de ponta a ponta a associação dos recibos aos hashes dos subplanos e do plano raiz. Demonstrar retomada, auditoria, publicação integral e custódia durável dentro do orçamento vigente. Concluir a revisão técnica independente do plano executável exato antes de coletar. B-CI01, os gates de capacidade e as condições científicas continuam aplicáveis. [Impedimentos](../../BLOCKERS.md)


## Prova das entradas dos controles H-S2

O verificador `hs2_projection.py` valida os SHA-256 integrais e contextos de dois traços de cada par, as configurações e a política HSF. A comparação em fluxo exige IDs contíguos, igualdade da projeção por ciclo, origem, destino e tamanho, operação prevista, ingresso autorizado e término coincidente. Os controles históricos de 6.937 e 175.483 ofertas passaram. A prova fixa os dois hashes completos e um digest da projeção comum. Os sete testes de regressão incluem tentativas de substituir um pin histórico e adulterar metadados, ordem ou conteúdo. Nenhum resultado da campanha foi coletado. [Recibo dos controles](../../benchmarks/c07/hs2-projection-controls.json) · [Testes](../../tests/hs2_projection_test.py)

A próxima fase precisa preservar as entradas e a política de cada semente e carga, recuperar e conferir os mesmos invariantes para os 120 pares completos e vincular os recibos de execução ao plano estatístico. Obtenha os pins do catálogo canônico de entradas, derivado do gerador por semente. A prova de projeção continua como pré-requisito para a análise do par com formatos distintos.

## SHA-256 de todos os grupos de entrada

O [catálogo v1](../../benchmarks/c07/input-pins-v1.json) fixa os hashes de 11.070 cenários e 177 fixtures dirigidas. Cada SHA-256 de família vincula um índice canônico dos pins por ID. O [registro de traços](../../benchmarks/c07/trace-pins-v1.tsv) contém os SHA-256 integrais de 960 grupos de malha, 30 de H-P1 e 120 HSF, incluindo o digest de projeção H-S2. Cada linha TSV contém o ID, as ofertas, as ofertas no aquecimento, os bytes, o SHA-256 e o digest de projeção ou `-`. O catálogo também fixa o SHA-256 da política definida para a projeção HSF. Os 9.600 casos primários compartilham grupos de traço entre mapas e rotas. A sensibilidade reutiliza os mesmos grupos correspondentes. Os cenários permanecem identificados separadamente por caso.

O cálculo de 183.973.928 ofertas em fluxo percorreu 13.552.025.908 bytes canônicos de traços sem armazenar esses bytes em disco. Mediu 26,72 s e pico de 8.576 KiB de RSS. A derivação dos pins de cenário e do índice completo mediu 7,43 s e pico de 36.864 KiB. Os cenários completos somariam 439.262.029 bytes brutos e o maior grupo de traço ocuparia 48.822.167 bytes se materializado individualmente. O índice canônico tem 2.833.070 bytes e SHA-256 `91553dc715c0f14caabaa8367ff75d0cfca30352e88aa47839bb02aae7f5b98d`. A conferência recompôs os hashes históricos de 2.5 e dos controles H-P1 e H-S2. Cada cenário do catálogo tem o SHA-256 dos bytes canônicos de entrada. A publicação independente das entradas, do binário e dos recibos continua necessária para executar a campanha.

Uma segunda geração produziu o mesmo TSV e o mesmo índice completo byte a byte. Quatro grupos adicionais coincidiram com o oráculo Python do CAP-06 em hash integral, bytes, contagem e aquecimento. Esses grupos exercitaram hotspot em 8×8 e 16×16, pacotes de 128 bytes e uma nova semente H-P1.

```sh
cargo build --offline --locked --release --example c07_trace_pins
target/release/examples/c07_trace_pins > "$trace_pin_file"
cmp benchmarks/c07/trace-pins-v1.tsv "$trace_pin_file"
python3 -B benchmarks/c07/input_pins.py --check --index-out "$input_index"
```

Use o índice para recuperar um cenário por ID com `input_pins.py --scenario ID`, um traço por grupo com `c07_trace_pins --trace GRUPO` e a política comum com `input_pins.py --hsf-policy`. O comando `input_pins.py --directed ID` emite uma fixture dirigida com o hash histórico conferido. Compare os SHA-256 das saídas com os pins correspondentes antes de registrar recibos. Os comandos emitem entradas e metadados sem executar simulações. [Gerador de traços](../../examples/c07_trace_pins.rs) · [Índice de entradas](../../benchmarks/c07/input_pins.py)


## Plano candidato e prova local de vinculação

O plano candidato v2 vincula 11.070 IDs aos hashes de cenários, traços, sementes, políticas e ao binário de referência. As 177 fixtures dirigidas permanecem no catálogo de verificação. A fonte do binário candidato é `787740ebe6dd2b03b870bc03944b0ae4eafd9740`. Seu SHA-256 é `38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8`. Dois builds offline e locked, em diretórios e caches separados da mesma VM, produziram executável, manifesto e SBOM idênticos. Os controles pequenos baseline e HSF coincidiram. O pin adulterado foi recusado antes de publicar. [Recibo de build](../../benchmarks/c07/binary-candidate/candidate-qa.json)

O plano v2 e o índice de recibos aceitam a mesma enumeração. O genésico contém 11.070 identidades e zero recibos de campanha. O verificador aceita um vínculo correto numa fixture sintética temporária e recusa seis adulterações de plano, ID, cenário, traço, política e binário. O SHA do plano e a raiz Merkle constam do recibo canônico. [Plano candidato](../../benchmarks/c07/execution-candidate-v1.json) · [Contrato P2-INDEX](EFF_INDEX.md)

```sh
python3 -B benchmarks/c07/plan_candidate.py --check
python3 -B benchmarks/c07/plan_candidate.py --check --plan-out "$workspace_c07/candidate-plan.json"
```

Os comandos rederivam os pins e validam o plano localmente. A opção de saída grava somente o JSON candidato. A custódia local do binário e o cálculo completo dos hashes em fluxo ainda precisam de recuperação independente dos insumos, binário e dependências. A identidade foi selecionada em D-GOV-032. Ativar a execução continua condicionado aos gates. [Impedimentos](../../BLOCKERS.md)

## Validação da análise H-S2

O adaptador vincula os resultados aos dois traços integrais e ao plano de entrada v2. Os quatro resultados históricos, dois por controle, passaram pela validação de recibo, projeção e observações. As métricas e o bootstrap dos pares de campanha seguem o P2-STAT. O escopo histórico produz diferenças descritivas com intervalos de confiança nulos. O escopo de campanha exige as 120 provas de entrada materializadas, além dos recibos autoritativos correspondentes. Não houve coleta de campanha. [Adaptador](../../benchmarks/c07/hs2_analysis.md) · [Evidência dos controles](../../benchmarks/c07/hs2-analysis-controls.json)

## Seleção de identidade e qualificação dos 120 pares H-S2

A decisão D-GOV-032 seleciona a identidade de execução reconstruída offline, com os pins de hipóteses, sementes, denominadores, cenários e traços já versionados. O SHA do `swsc` selecionado é `38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8` e o SHA do plano é `91bbb10c9873cea6b24acf3765afe98231de96ef96f96980ab15cb41ce917b6a`. A raiz P2-INDEX é `7fda7d786b140c64be6f298186a5563ff2d3e934912ce53555cd981fd7d52bed` e o checkpoint inicial permanece vazio. A seleção não altera a evidência histórica de build em custódia local.

Os 120 pares de entrada passaram na ordem fixada. Cada recibo verifica os dois hashes integrais de traço, o SHA de cenários e política, o digest da projeção e a vinculação à raiz. A análise de resultados está exercitada nos controles históricos e tem testes sintéticos separados. A campanha definitiva tem zero recibos. Antes de ativá-la, valide os vínculos operacionais e a auditoria em um lote recuperado de custódia independente. [Provas de entrada](../../benchmarks/c07/hs2-all-projections.md) · [Decisões](../../DECISIONS.md) · [Plano](../../benchmarks/c07/execution-candidate-v1.json)
