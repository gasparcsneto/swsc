# SWSC Research Edition — dossiê do Debian Research Node

**Tarefa de referência:** `debian-research-node`

**Data das atividades:** 5 de dezembro de 2026 (UTC).

O proprietário reproduziu o ELF no ambiente Debian u4 e executou os seis casos públicos de qualificação. O dossiê consolida esses resultados e a comparação documental com a bancada Cloud. Os recibos registram evidências da tarefa. O estado operacional da tarefa continua sob a governança da fila.

| Recibo versionado | Roteiro efetivamente executado | Evidência de execução |
| --- | --- | --- |
| [Preparação científica](preparacao.json) | [`0bfed81452162f23704543cdbf8f053a069ba4b6`](https://github.com/gasparcsneto/swsc/blob/0bfed81452162f23704543cdbf8f053a069ba4b6/reports/swsc-debian-ambiente-isolado.sh) | [Relato do proprietário no PR #86](https://github.com/gasparcsneto/swsc/pull/86#issuecomment-7433583294) |
| [Qualificação pública](qualificacao-publica.json) | [`ce41e1a6242ea632b8c21813250adaea6049e4c9`](https://github.com/gasparcsneto/swsc/blob/ce41e1a6242ea632b8c21813250adaea6049e4c9/reports/swsc-debian-u4-seis-casos.sh) | [Relato do proprietário no PR #87](https://github.com/gasparcsneto/swsc/pull/87#issuecomment-7433953052) |

## Preparação científica

A reprodução usou o checkout científico `d93dda55af78ab90b2b8b404b4178e0505f7b75e` e a fonte congelada do simulador `787740ebe6dd2b03b870bc03944b0ae4eafd9740`. O resumo de bootstrap tem carimbo `2026-12-05T06:36:46+00:00` e estado final `READY`. O carimbo identifica o recibo e não mede a duração da preparação. O proprietário confirmou dez pacotes nativos pinados, Rust 1.85.1 com três componentes verificados, 21 dependências Cargo e resolução offline. Confirmou também o checkout somente leitura. O laboratório ocupou cerca de 1,2 GiB e restavam aproximadamente 21 GiB no convidado. [Registro da preparação](https://github.com/gasparcsneto/swsc/pull/86#issuecomment-7433583294)

| Artefato | SHA-256 informado pelo proprietário |
| --- | --- |
| ELF | `38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8` |
| Manifesto | `3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8` |
| SBOM | `f347626fa31b201d647c66196e8878c50753cc8fa0a9bc15a7fe97a80f815359` |

A conferência documental dos três SHA-256 encontrou os mesmos pins no roteiro executado. O manifesto congelado vincula o ELF e o SBOM. A verificação dos arquivos no Debian é atestada pelo proprietário. [Manifesto congelado](https://github.com/gasparcsneto/swsc/blob/d93dda55af78ab90b2b8b404b4178e0505f7b75e/benchmarks/c07/binary-candidate/manifest.json) · [Roteiro preservado](https://github.com/gasparcsneto/swsc/blob/0bfed81452162f23704543cdbf8f053a069ba4b6/reports/swsc-debian-ambiente-isolado.sh)

## Execução dos seis casos públicos

O proprietário iniciou o piloto em `2026-12-05T07:02:17+00:00`. Relatou igualdade de insumos, identidades, hashes e tamanhos em relação ao Cloud nos seis casos (71.218 ofertas). O relatório do proprietário também registra recusa por capacidade, interrupção controlada, retomada, retry sem nova produção, reprodução serial, restauração de um bruto e reconstrução local do SQLite.

A conferência documental encontrou no recibo Cloud os mesmos totais e os mesmos hashes de plano e checkpoint informados para o Debian. Os dois ambientes registraram **231.218.758 bytes brutos** e **15.270.331 bytes em Zstandard**, com razão bruto/comprimido de **15,14×**.

- Plano — `4ac862b57823261de0790704225fe56e768c4f5ac0a155019d293a7017f8028c`
- Checkpoint — `4b544355b1da31be5d2723b8cc687ed39519475e59e322700bb32c921dcc84c6`

A execução, as medições e a igualdade por caso são evidências fornecidas pelo proprietário. A conferência independente desta consolidação abrange os valores publicados e os cálculos. [Registro da qualificação Debian](https://github.com/gasparcsneto/swsc/pull/87#issuecomment-7433953052) · [Recibo Cloud integrado do PR #82](https://github.com/gasparcsneto/swsc/blob/ed1a7dd8c2c57c1894276daf12397c276e35cb6a/benchmarks/research/qualification-v1.json)

## Desempenho em janelas equivalentes

| Janela | Debian parede (s) | Debian CPU (s) | Cloud parede (s) | Cloud CPU (s) | Debian ofertas/s | Cloud ofertas/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Produção, seis chamadas bem-sucedidas | 125,515831 | 124,777605 | 34,313076 | 35,375079 | 567,40 | 2.075,54 |
| Reprodução serial | 33,171695 | 33,523360 | 10,247645 | 10,734556 | 2.146,95 | 6.949,69 |
| Retry de verificação | 29,215132 | 29,068078 | 8,845549 | 9,047950 | — | — |
| Tentativa interrompida | 12,882084 | 12,659518 | 2,991486 | 3,010509 | — | — |

| Medida | Debian, proprietário | Cloud, PR #82 |
| --- | ---: | ---: |
| Maior RSS registrado dos filhos (KiB) | 24.484 | 17.524 |
| Pico amostrado na árvore de saídas (bytes alocados) | 248.029.184 | 185.286.656 |
| Insumos alocados (bytes) | 58.146.816 | 58.146.816 |
| Área retida (bytes alocados) | 72.265.728 | 72.265.728 |
| Área final (bytes alocados) | 172.859.392 | 172.859.392 |

O tempo de parede do Debian foi **3,66×** o valor Cloud na produção e **3,24×** na reprodução serial. O Debian tinha quota de duas CPUs e limite de 2 GiB, com Python 3.13.5 e SQLite 3.46.1. A bancada Cloud, iniciada em `2026-12-04T03:24:14+00:00`, tinha quota de quatro CPUs e limite de 16 GiB, com Python 3.12.14 e SQLite 3.53.1. [Metodologia da bancada Cloud](https://github.com/gasparcsneto/swsc/blob/ed1a7dd8c2c57c1894276daf12397c276e35cb6a/reports/swsc-research-edition-qualification.md)

## Limitações científicas e operacionais

- As medições descrevem essas duas execuções. A comparação não isola os efeitos do hardware, da virtualização, do sistema de arquivos ou do software. Os seis casos caracterizam apenas o lote público delimitado e não sustentam extrapolação para a campanha.
- A produção inclui as releituras do prefixo nas seis chamadas bem-sucedidas. A reprodução serial é uma chamada separada. Parede e vazão usam essas janelas e incluem o trabalho do produtor. CPU é a soma dos tempos de usuário e sistema dos filhos recolhidos. O RSS é a marca acumulada dos filhos, sem agregar processos concorrentes, cache de páginas ou uso do convidado.
- O pico de disco representa blocos alocados na árvore de saídas e pode perder picos entre amostras. A área retida pode incluir staging parcial. A área final inclui também a cópia de reprodução e a restauração. Os limites de cgroup e as reservas operacionais são parâmetros de admissão. A reserva de 4 GiB no Debian é distinta da reserva de 100 GiB no APFS, cuja conferência cabe ao proprietário.
- A restauração do bruto e a reconstrução do SQLite ocorreram na mesma instância. A recuperação independente permanece pendente. Os arquivos brutos de execução do Debian e os hashes por caso não fazem parte do dossiê público.

## Pareceres e proveniência

- **PR #86.** O parecer do supervisor sobre `58e88d1f95f21e38e358d7498e0efa911c69cb5e` examina a versão documental anterior. O parecer técnico independente por IA sobre o SHA executado examina estaticamente o roteiro administrativo. [Parecer do supervisor](https://github.com/gasparcsneto/swsc/pull/86#pullrequestreview-6200989148) · [Parecer estático do SHA executado](https://github.com/gasparcsneto/swsc/pull/86#pullrequestreview-6201054451)
- **PR #87.** O parecer técnico independente por IA examina estaticamente o roteiro executado, o qualificador e a referência Cloud. O relato do proprietário documenta a execução posterior. [Parecer estático](https://github.com/gasparcsneto/swsc/pull/87#pullrequestreview-6201216232)
- **Consolidação.** O Codex Cloud compilou os resumos e revalidou os pins públicos, os totais e a aritmética. O perfil de verificação por IA fez conferência consultiva de proveniência, métricas e limitações, em leitura. O dossiê segue para revisão independente.

Os dois JSON usam `schema_version: 1` e `receipt_type`. Em ambos, `owner_report`, `documentary_verification` e `independent_reviews` separam relato, conferência publicada e parecer. Os sufixos dos campos numéricos indicam unidades. `null` em vazão indica uma janela sem nova produção. Esses resumos contêm metadados sanitizados para futura consulta. A comparação usa o recibo Cloud original, preservado no commit integrado do PR #82.

Zero Additional Cost permanece obrigatório. C07 permanece inativo e a Fase 2.6 segue bloqueada.
