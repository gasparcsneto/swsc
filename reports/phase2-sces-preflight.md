# SCES-04/06 · Preflight de capacidade e transporte

A campanha de referência mantém **9.600 execuções, 30 sementes, 160 estratos e 1.732.052.880 ofertas**. O SCES avalia a preservação integral em objetos cifrados de até 10 MiB. Em 2026-11-26, o proprietário declarou diretamente 5 TB totais, 0,07 GB usados e cerca de 4.999,93 GB livres no Google One. Essa declaração atende ao dimensionamento preliminar. A operação tem uma reserva provisória autorizada de 1.000 GB, equivalente a 20% dos 5.000 GB nominais. A medição de saldo pelo conector segue indisponível. B-REGEN-DURABLE, B-P2-6-CAP e C07 continuam aplicáveis à rota integral. B-REGEN-POLICY se aplica se houver proposta formal de retenção híbrida. [Preflight P2-EFF](phase2-eff-preflight.md) · [Preflight do conector](phase2-native-drive-preflight.md) · [Impedimentos](../BLOCKERS.md)

## Volume e objetos

A base histórica estima 61,88 / 146,26 / 673,81 GB de saídas integrais em Zstd L1. Com entradas, manifestos científicos, E, ferramentas e índice, o subtotal parcial é **63,84 / 148,42 / 676,88 GB**. Os subtotais usam GB decimais. [Orçamento anterior](phase2-drive-preflight.md) · [Envelope histórico](../benchmarks/preflight/measured-envelope.json) · [P2-EFF](../benchmarks/eff_preflight/projected-envelope.json)

| Banda | Subtotal parcial | Fração do saldo declarado | Folga projetada após reserva de 1.000 GB |
| --- | ---: | ---: | ---: |
| Baixa | 63,84 GB | 1,28% | 3.936,09 GB |
| Central | 148,42 GB | 2,97% | 3.851,51 GB |
| Alta | 676,88 GB | 13,54% | 3.323,05 GB |

A reserva deixa **3.999,93 GB** do saldo declarado para dimensionamento. Cada folga resulta de subtrair o subtotal da banda desse valor. No cenário central, **4.999,93 − 1.000 − 148,42 = 3.851,51 GB**. São projeções sobre um saldo informado pelo proprietário. A folga operacional ainda depende do custo completo dos objetos SCES, das evidências auxiliares, da contingência D, das cópias e dos órfãos. A banda alta é uma sensibilidade do subtotal histórico. Para admitir um lote, falta orçar o acervo completo com margem verificável.

O limite de 10 MiB aplica-se ao objeto cifrado completo. O protótipo Rust lê entradas em blocos de até 9 MiB e comprime cada bloco. Há três contas distintas. A primeira é um piso aritmético se o volume histórico parcial ocupar objetos completos de 10 MiB. A segunda usa o Zstd histórico já produzido como entrada do encapsulamento, contando apenas resultados primários. A terceira aplica a divisão diretamente ao NDJSON bruto e conta partes de entrada, sem usar o tamanho compactado como divisor. A política de armazenamento vigente permanece aplicável. A linha intermediária é uma sensibilidade aritmética sobre o volume histórico. O piloto remoto gerou os objetos nativos a partir da fixture sintética local sob o contrato SCES. [Política de armazenamento](../docs/phase2/STORAGE.md) · [REGEN](phase2-regen-budget.md)

| Base de cálculo, antes das fronteiras das execuções | Baixo | Central | Alto |
| --- | ---: | ---: | ---: |
| Subtotal parcial histórico ÷ 10 MiB de objeto | 6.089 | 14.155 | 64.553 |
| Zstd dos resultados primários ÷ 9 MiB de entrada | 6.557 | 15.499 | 71.400 |
| NDJSON bruto dos resultados primários ÷ 9 MiB de entrada | 103.725 | 245.433 | 1.115.623 |
| Subtotal parcial ÷ 10 MiB, mais 9.600 manifestos SCES | 15.689 | 23.755 | 74.153 |
| Zstd dos resultados ÷ 9 MiB, mais 9.600 manifestos SCES | 16.157 | 25.099 | 81.000 |
| NDJSON bruto ÷ 9 MiB, mais 9.600 manifestos SCES | 113.325 | 255.033 | 1.125.223 |

Em cada linha, arredonda-se a divisão para cima. Dividir as 9.600 entradas separadamente acrescenta até 9.599 partes à conta agregada dos primários. Os 9.600 manifestos SCES são uma premissa de um por execução e complementam a trilha científica. Cada operação precisa conservar as associações entre execução, semente, estrato, versão, artefato e recibo mesmo quando reutiliza uma parte. Os números assumem zero economia por deduplicação. Medir ganho com um inventário de partes autenticadas e sua presença no destino. Fronteiras, ordem, criptografia, compressão independente, política de vinculação e reprocessamentos influenciam o reaproveitamento. Confirmar no teste que diferenças de origem e contexto preservam identidade, autenticidade e disponibilidade. Um bloco reaproveitado ainda pode exigir leitura para verificação. Numa unidade compartilhada Workspace sujeita ao limite de 500.000 itens, a banda alta de NDJSON excederia o teto mesmo antes de diretórios e órfãos. O proprietário declarou Google One. A aplicabilidade do limite de unidade compartilhada e os limites do conector exigem confirmação própria. [Índice e auditoria](../docs/phase2/EFF_INDEX.md) · [Limite de unidade compartilhada](https://support.google.com/a/users/answer/7338880)

## Custo de transporte e auditoria

No percurso do conector, publicar e verificar implica um upload, uma consulta do binário e uma materialização por objeto. A recuperação posterior em sessão independente acrescenta uma consulta e uma materialização. O manifesto cifrado de commit também precisa ser publicado, verificado e recuperado. Resultam **cinco operações do aplicativo por objeto** no cenário simples. A conta exclui metadados, paginação, espera, repetição, listagem e a coordenação do catálogo. Operações do aplicativo e requisições internas do fornecedor têm métricas distintas. [Bancada nativa anterior](phase2-native-drive-preflight.md)

| Cenário completo, com os 9.600 manifestos | Operações centrais no aplicativo | Horas centrais se o ciclo serial por objeto durar 16,492 s | Horas centrais a 20,844 s |
| --- | ---: | ---: | ---: |
| Piso de volume histórico, objetos de 10 MiB | 118.775 | 108,82 | 137,54 |
| Resultados Zstd históricos como entradas de 9 MiB | 125.495 | 114,98 | 145,32 |
| Resultados NDJSON brutos como entradas de 9 MiB | 1.275.165 | 1.168,33 | 1.476,64 |

Esses tempos são cenários aritméticos seriais. Os custos por objeto vêm de duas observações nativas anteriores, somando upload e duas vezes consulta mais materialização. Para 1 MiB são 8,404 + 2 × (2,473 + 1,571) = 16,492 s. Para 10 MiB são 10,088 + 2 × (2,728 + 2,650) = 20,844 s. As observações são pontuais. Faltam distribuição de latência, limites e vazão sustentada. Em particular, muitos blocos brutos comprimem para objetos menores, e os tempos desses objetos no conector seguem desconhecidos. Para estimar o prazo, medir latências por faixa de tamanho, validar reutilização e contar retentativas, períodos de quota e operações concorrentes. Os totais em horas excluem a criação dos resultados, processamento local e períodos sem execução. [Tempos nativos](phase2-native-drive-preflight.md)

A recuperação remota de uma execução deve verificar o manifesto e cada parte a partir da fonte durável, autenticar, descomprimir e conferir SHA-256 do artefato inteiro. O custo computacional de auditoria ainda inclui o REGEN como reconstrução independente quando aplicável. A faixa histórica de **17,35 / 42,73 / 201,44 h** representa reconstrução auditada do núcleo nas hipóteses anteriores. Ela permanece separada dos downloads. O orçamento completo precisa somar C07, controles e contingência sem descontar cobertura científica. [Orçamento REGEN](phase2-regen-budget.md)

## Evidência do SCES

### Bancada local

O writer Rust empacotou, publicou, restaurou por fluxo e verificou quatro fixtures sintéticas em processos separados da mesma VM. Todas passaram comparação byte a byte e conservaram o SHA-256 da origem. A bancada usa arquivos esparsos com faixas determinísticas repetidas. O resultado exercita fronteiras, ordem e reutilização de partes em conteúdo altamente compressível. Os tempos em segundos são de parede por etapa, e a restauração inclui o `cmp`. [Recibo local](../benchmarks/sces/local-results.json)

| Entrada lógica | Partes / partes distintas | Zstd lógico antes da cifra | Empacotar / publicar / restaurar / verificar |
| --- | ---: | ---: | ---: |
| 100 MiB | 12 / 12 | 792.361 bytes | 0,658 / 0,282 / 0,274 / 0,191 s |
| 250 MiB | 28 / 12 | 1.849.321 bytes | 0,686 / 0,475 / 0,765 / 0,533 s |
| 500 MiB | 56 / 12 | 3.698.601 bytes | 1,316 / 1,096 / 1,496 / 1,033 s |
| 1 GiB | 114 / 12 | 7.529.449 bytes | 2,651 / 1,996 / 2,891 / 2,287 s |

O RSS máximo relatado para processos filhos foi 10.732 KiB e a alocação do CAS compartilhado após os quatro casos somou 1.159.168 bytes. A maior parte comprimida tinha 66.048 bytes. A saída restaurada foi consumida por pipe, e o material esparso ocupa menos disco que seu tamanho lógico. A bancada demonstra o writer e a restauração local. Para dimensionar a campanha, faltam casos representativos com cifra, armazenamento de saída completo e transporte.

### Bancada remota

A fixture pública sintética de 11 MiB gerou dois objetos cifrados e um índice publicado ao fim. O SHA-256 e a comparação byte a byte da recuperação conferiram com a origem. A restauração local levou 0,540 s, depois da materialização, em um CAS novo e sessão POSIX isolada. A VM e a conversa Codex continuaram as mesmas. A recuperação em outro ambiente Codex permanece pendente. [Recibo remoto sanitizado](../benchmarks/sces/remote-pilot.json)

| Unidade remota | Bytes cifrados | Upload | Metadados, consulta e materialização iniciais |
| --- | ---: | ---: | ---: |
| Primeiro objeto | 9.437.682 | 13,133 s | 5,909 s |
| Segundo objeto | 2.097.314 | 8,974 s | 4,366 s |
| Índice de commit | 607 | 7,987 s | 2,964 s |

O piloto confirmou **11.535.603 bytes cifrados** e materializou **23.071.206 bytes** nas duas leituras registradas. Houve 15 operações na sequência canônica de publicação, nove na releitura fria e uma listagem de conciliação da retomada do segundo objeto. A publicação canônica usou upload, listagem, metadados, consulta e materialização para cada unidade. A releitura fria usou metadados, consulta e materialização. Isso encontrou oito operações por unidade antes de conciliações. Aplicar oito ao piso central de 23.755 unidades dá 190.040 operações condicionais, acima da conta mínima de cinco operações. O conector não forneceu regra de conversão dessas operações em consumo de quota.

A primeira tentativa de retomada consultou o campo bruto `name` em vez de `title` do conector e criou uma cópia adicional de 9.437.682 bytes. O ID exato anteriormente retornado foi reconfirmado, a cópia adicional foi preservada e o total enviado ficou em **20.973.285 bytes cifrados**. O segundo objeto foi reutilizado após pausa entre upload e confirmação. A evidência de retomada cobre a conciliação de um objeto concluído. A retomada de bytes em trânsito e a eliminação de ambiguidades sob concorrência permanecem pendentes.

A árvore de recuperação somou 23.071.312 bytes lógicos. Com um conjunto de materializações de 11.535.603 bytes, o piso de staging observado é **34.606.915 bytes lógicos**, antes da origem, de leituras simultâneas ou de outros temporários. O teste não aferiu o pico de disco da campanha, cota residual, limite diário, taxa sustentada nem recuperação em VM distinta.

O conector anterior comprovou leitura e escrita de 1 e 10 MiB. A tentativa de materializar 100 MiB recebeu o teto de 32 MiB desse percurso. O novo teto de 10 MiB define a unidade versionada do formato SCES e preserva cada artefato científico completo após a recuperação. Um êxito pontual com blocos dentro desse teto qualifica as operações observadas. A escala exige contabilizar cota residual, duração, bytes cifrados, limites de objetos, chamadas e reuso em uma sessão independente. [Preflight do conector nativo](phase2-native-drive-preflight.md)

O overlay local tinha 1.606.828.032 bytes livres na inspeção inicial e o maior staging REGEN observado foi 1.326.510.080 bytes. A diferença de 280.317.952 bytes antecede novas entradas, buffers, falhas, arquivos de verificação e contingência D. O maior bruto HSF observado, de 1.324.289.520 bytes, equivale a 141 partes de entrada de 9 MiB antes de deduplicação. O auxiliar de recuperação recebe as materializações cifradas em disco e grava as partes Zstd abertas em um armazenamento local antes de produzir o resultado inteiro. O pico precisa incluir essas cópias coexistentes, catálogo e temporários. Medir RAM e ocupação inclusive após interrupção. Preservar a margem de 4 GiB do exemplo RESUME v2 no seu escopo. O espaço remoto não altera a necessidade local de simular, validar e recuperar o arquivo inteiro. [Staging REGEN](../benchmarks/regen/validation-results.json) · [Retomada](../docs/phase2/RESUME.md)

## Controle operacional do saldo

1. **Fixar a âncora.** Registrar, em GB decimais ou bytes e com a precisão disponível, o saldo, o horário de referência, o escopo da conta e a fonte autorizada. A primeira âncora aqui é a declaração de aproximadamente 4.999,93 GB. Solicitar conferência periódica do proprietário antes de abrir cada janela de publicação e após alterações de uso concorrente ou incidentes que afetem o saldo. O conector segue sem leitura automática de saldo.
2. **Manter o extrato após o corte.** Debitar bytes cifrados de cada novo objeto físico pelo ID retornado, incluindo commits, evidências auxiliares, órfãos e duplicatas. Duas cópias remotas em IDs distintos consomem duas vezes os bytes, mesmo com hash igual. Reutilizar o mesmo ID preserva suas referências científicas e evita novo débito de armazenamento. Conferência por download e tentativas de transferência entram no medidor de tráfego e operações. Reservar o custo das gravações em andamento até verificar se deixaram objetos duráveis ou cópias incompletas.
3. **Reancorar sem dupla contagem.** Pausar gravações, conciliar objetos e pendências e registrar uma nova leitura do proprietário com seu horário de corte. Confirmar quais débitos anteriores já integram esse saldo. Guardar o extrato histórico e calcular a nova janela a partir da nova âncora, incluindo somente débitos que ainda não estão refletidos. Um objeto já incorporado ao saldo reancorado fica fora da nova subtração. Aguardar a conciliação se houver atraso da leitura ou dúvida sobre a inclusão dos objetos.
4. **Admitir volume com margem.** Calcular `saldo operacional = saldo da âncora − débitos ainda não refletidos`. Exigir que esse saldo cubra os **1.000 GB de reserva** e o envelope conservador do acervo restante, incluindo evidências auxiliares, contingência D, replicação, duplicatas, órfãos, staging remoto previsto e margem para falhas. Os débitos e a projeção do restante devem cobrir conjuntos distintos de objetos. Verificar em separado o staging local para o maior caso, a janela de transferência, as operações, o tempo de auditoria e a recuperação independente. Se a conferência ou alguma margem estiver indisponível, pausar a publicação da janela.

Qualifique a validação cruzada ChatGPT/Codex com objetos cifrados de teste e SHA-256 fixado, restaure em outra VM sem o CAS anterior usando chave e âncoras em custódia separada e compare fluxo manual e automatizado sob limites medidos. Até concluir o orçamento end-to-end, a verificação de durabilidade, C07 e os demais gates científicos, **a campanha 2.6 permanece bloqueada**. [Gate C01–C08](../docs/phase1/PHASE2_GATE.md)

## Piloto com traços reais

A primeira janela usou 134.516.852 bytes brutos de um controle histórico e publicou 9.818.070 bytes cifrados em 80 operações, incluindo as materializações. A reconstituição verificou os bytes a partir dos readbacks em CAS vazio na mesma VM. Os níveis acumulados de 500 MiB e 1 GiB já foram exercitados localmente. Esses resultados ajudam a dimensionar o componente de transporte e staging de uma janela. A primeira janela de 500 MiB pausou após dois erros de upload. A retomada preservou o recibo e completou 58 segmentos e três manifestos, com 37.245.551 bytes cifrados. Os três controles somaram 537.892.900 bytes brutos reconstruídos na mesma VM. A custódia separada e os custos completos de auditoria continuam por verificar. [Qualificação](../evidence/phase2-sces-qualification.md)

O primeiro percurso completo tomou 17,966 s por envelope na média aritmética desta janela. Aplicar essa média ao piso central de 23.755 envelopes resulta em 118,55 h de publicação e verificação inicial. O cálculo é uma sensibilidade de operações. O piso de objetos, a recuperação independente, os controles auxiliares, os custos de auditoria e o ritmo de sessões continuam por qualificar.

## Viabilidade do nível de 1 GiB e da campanha

Os controles locais do nível de 1 GiB acrescentam 58 segmentos e dois manifestos aos 61 objetos já verificados. Acrescentariam aproximadamente 36,4 MB de payload compactado antes dos envelopes. Uma passagem com o mesmo desenho teria pelo menos 300 ações somadas do conector e de materialização, além da paginação extra depois de 100 objetos e das conciliações. Se as seis unidades medidas na retomada e as dezesseis da primeira janela forem usadas como duas referências de tempo, 60 unidades adicionais tomariam cerca de 16,3 a 18,0 minutos. O ensaio remoto e a restauração independente nessa escala continuam pendentes. [Medições](../benchmarks/sces/operational-pilot.json)

O piloto estabelece a integridade da rota nativa para 500 MiB brutos e evidencia variação de latência e falhas. Mesmo o piso de 23.755 envelopes da projeção central requer ao menos 118.775 operações desse percurso, sem auditoria independente, repetições ou paginação. O conector não estabeleceu quota de operações, vazão sustentada ou orçamento de intervenção. A rota nativa não está qualificada como sustentável para as 9.600 execuções.

A contingência de menor custo incremental estimado é Rclone no Raspberry Pi já existente, se o proprietário autorizar a identidade e a pasta dedicadas e a quota vigente confirmar custo adicional zero. Rclone usa a API oficial e reduz o trabalho de implementação de retomada, controle de vazão e logs. Um cliente próprio da API oficial permite inspecionar `about.get`, sessão resumível e offsets, com maior trabalho de integração. Ambas as rotas exigem autenticação autorizada, limites confirmados, cifra SCES, recibos, custódia separada e qualificação operacional. Nenhuma dessas alternativas foi executada neste ensaio. A prova independente em VM é um gate separado, inclusive se o Pi operar o transporte. [Rclone Drive](https://rclone.org/drive/) · [API de upload resumível](https://developers.google.com/workspace/drive/api/guides/manage-uploads) · [API de quota](https://developers.google.com/workspace/drive/api/reference/rest/v3/about/get)
