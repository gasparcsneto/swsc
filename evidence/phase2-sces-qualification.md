# SCES · Qualificação operacional

Base operacional `43313495ccdbd15b76a4f4db5381b7ef0980229b`. A reserva provisória é de 1.000 GB. O saldo inicial de 4.999,93 GB foi declarado pelo proprietário. O conector nativo não anunciou uma ação de leitura de cota. A API oficial oferece `about.get` para clientes autorizados. O controle vigente debita por ID físico e reconcilia por corte de extrato e nova declaração. A qualificação usa a pasta privada de testes, os recursos existentes e envelopes de até 10 MiB. [Preflight](../reports/phase2-sces-preflight.md) · [Rotas](../docs/phase2/NATIVE-DRIVE.md)

## Validação cruzada e custódia

O Codex releu os arquivos de **1 MiB e 10 MiB** originados no ChatGPT. Os tamanhos e SHA-256 coincidiram com os pins registrados. O arquivo monolítico de 100 MiB recebeu conferência de tamanho e metadados. A prova histórica estabelece o teto de 32 MiB na materialização desse percurso. Os dois sintéticos originados no Codex foram relidos pelo Codex. O Supervisor relatou a releitura independente dos dois sintéticos do Codex no ChatGPT. Os tamanhos e os SHA-256 coincidem com os pins registrados no catálogo e em `benchmarks/native_drive/receipts.json`. O aceite bidirecional cobre os sintéticos de 1 MiB e 10 MiB. A recuperação cifrada integral em outra VM tem um gate próprio. [Prova anterior](phase2-native-drive.md)

O catálogo `SWSC-SCES-cross-check-20261126.json` foi colocado na área privada de testes já autorizada. Contém referências, tamanhos e SHA-256 das amostras disponíveis e indica quando o pin integral está ausente. Inclui os hashes e IDs dos envelopes do piloto sintético SCES. A releitura autorizada confirmou os 2.701 bytes do catálogo e seu SHA-256. O registro público contém apenas o nome e o resultado da conferência.

Os portais disponíveis nesta sessão apontam para a VM da tarefa. O ambiente não ofereceu acesso verificável a uma segunda VM nem a custódia separada autorizada. Um novo processo e um CAS vazio exercitam a reconstituição na mesma VM. A qualificação independente exige que catálogo, objetos e chave venham exclusivamente das fontes persistentes autorizadas, com custódia de chave separada. [Impedimentos](../BLOCKERS.md)

| Arquivo recuperado pelo Supervisor | Tamanho | SHA-256 conferido |
| --- | ---: | --- |
| Sintético de 1 MiB | 1.048.576 bytes | `b5fe43cbed697a0ddbfc9b7a43ca2af588019bbc4b1239fccbb59fd79cf24244` |
| Sintético de 10 MiB | 10.485.760 bytes | `01d9bac79e64138b2b47b56b7c9631dc264ab07762c0f163a59776209f64a613` |

Fonte do aceite de 2026-11-27 é o relato direto do Chief Architect Supervisor. [Pins dos sintéticos](../benchmarks/native_drive/receipts.json)

## Controles reais fora da campanha

Os cinco NDJSON são resultados integrais de controles históricos REGEN H-P1, HSF H-S2 e CAP-04. Foram conferidos contra SHA-256 anteriores e preservados. Nenhum dado deste ensaio entra nos 9.600 resultados de 2.6. O ensaio agrupa artefatos completos e mede os limiares em **bytes brutos acumulados**. O volume cifrado efetivamente enviado é registrado à parte. [REGEN](phase2-regen.md) · [HSF](phase2-hsf-cap.md) · [CAP-04](cap-04.md) · [Medições](../benchmarks/sces/operational-pilot.json)

| Limiar solicitado | Bruto real acumulado | Objetos locais distintos | Bytes Zstd em CAS local | Resultado |
| ---: | ---: | ---: | ---: | --- |
| 100 MiB | 134.516.852 | 15 | 9.814.460 | Empacotado e restaurado localmente. Publicado, relido e reconstruído a partir de readbacks do Drive na mesma VM. |
| 500 MiB | 537.892.900 | 58 | 37.232.029 | Empacotado e restaurado localmente. Concluído após retomada e reconstrução na mesma VM. |
| 1 GiB | 1.074.241.918 | 116 | 73.632.785 | Empacotado e restaurado localmente. Tentativa remota parcial, com interrupção por retorno de política ou revisão. |

O binário SCES fixou a ordem dos segmentos de até 9 MiB brutos. Para cada controle, a CLI `pack` verificou a origem, `publish` verificou o manifesto e `restore - | cmp -- origem -` verificou a reconstrução sem criar uma segunda cópia densa. Os resultados registram tempos, RSS por processo e espaço livre amostrado. [Contrato SCES](../docs/phase2/SCES.md)

## Primeira janela no Drive

O controle REGEN de 134.516.852 bytes produziu 15 segmentos cifrados e um manifesto final cifrado. O agente usou as operações oficiais de listagem, upload, consulta por ID e download, seguidas da materialização em workspace. Os 16 envelopes totalizaram **9.818.070 bytes**, sem ultrapassar o limite de objeto. Houve **64 ações do conector e 16 materializações**, sem reenvios observados. A janela completa durou 287,457 s. As chamadas de upload somaram 147,958 s. Metadados, download e materialização dos readbacks somaram 69,065 s. A vazão de bytes publicados incluindo toda a janela foi de aproximadamente 0,033 MiB/s.

O manifesto foi publicado após a confirmação do SHA-256 e AEAD de todos os segmentos. O ensaio usou uma invocação do fluxo pelo agente e uma invocação separada de recuperação. Não houve intervenção humana durante a transferência. Um CAS vazio recebeu os segmentos dos readbacks autenticados, sem usar o CAS original. A restauração com `cmp` consumiu 0,819 s além das leituras e da publicação do CAS de recuperação. O menor saldo de disco amostrado na etapa de transferência foi 1.109.803.008 bytes. Os RSS registrados pertencem aos auxiliares locais. O conector não expõe telemetria de RAM ou quota sustentada. A recuperação independente e a qualificação de produção continuam pendentes. [Recibos sanitizados](../benchmarks/sces/operational-pilot.json)

## Interrupção observada no nível de 500 MiB

O controle HSF de 384.978.141 bytes tem 41 segmentos. Foram enviados, relidos e autenticados 39. O próximo envelope, de 633.340 bytes, falhou duas vezes no upload nativo. A retentativa anotada levou 7,542 s e o erro não identificou a causa. A listagem após a tentativa encontrou 55 objetos do piloto, todos associados aos readbacks registrados, com 34.884.249 bytes cifrados. O nome opaco do envelope pendente não tinha correspondência. A reserva local preservou exatamente o mesmo SHA-256 e tamanho, e nenhum manifesto foi publicado para o controle incompleto.

O percurso bem-sucedido dos 55 objetos usou 220 ações do conector e 55 materializações. As duas tentativas falhas e as conciliações adicionais pertencem ao registro de incidente. O valor de 34.884.249 bytes descreve objetos verificados no destino de teste. A reserva de 633.340 bytes ficou no livro até a conciliação descrita na próxima seção. Esses valores ajudam no controle do saldo declarado. O conector não forneceu uma medição de saldo nem identificou limite operacional. A progressão remota para 1 GiB ficou pausada e os cinco controles permanecem com validação local.

A pausa preservou a identidade e o envelope reservado no estado privado do piloto. Confirme a pasta e o objeto por título opaco e ID exato com as ações oficiais. Verifique SHA-256 e AEAD antes de confirmar. Essa conciliação se aplica a futuras interrupções na mesma rota. Em caso de duplicidade ou ausência de diagnóstico, preserve a reserva, o extrato e os resultados confirmados. [Recibo sanitizado](../benchmarks/sces/operational-pilot.json) · [Impedimentos](../BLOCKERS.md)

## Retomada concluída do nível de 500 MiB

A listagem completa no início da retomada não retornou o título opaco do envelope pendente. A reserva preservou o envelope de 633.340 bytes com seu SHA-256 original. Uma nova tentativa o publicou. O readback conferiu pasta, ID, privacidade, SHA-256 e AEAD. Os 39 segmentos anteriores permaneceram vinculados aos seus recibos. O último segmento foi conferido com o mesmo procedimento. A publicação final exigiu os 41 segmentos. O controle HSF de 384.978.141 bytes foi reconstruído e comparado integralmente. Um terceiro controle levou o bruto acumulado a 537.892.900 bytes. A causa das duas falhas da janela anterior permanece indeterminada.

A rotina de retomada reconsulta o destino antes de cada tentativa. Ela limita a três tentativas uma sequência com resposta transitória identificada, aplicando 5 s e 10 s de espera exponencial com jitter inferior a 1 s. Uma espera exigida pelo servidor acima da janela de 50 s, uma restrição ou um erro sem classificação encerra a sequência. Nenhuma espera de backoff foi acionada na retomada observada.

| Medida até o nível de 500 MiB | Observado |
| --- | ---: |
| Volume acumulado bruto reconstruído | 537.892.900 bytes |
| Volume cifrado e conferido na pasta privada | 37.245.551 bytes |
| Segmentos e manifestos confirmados | 58 + 3 |
| Ações do conector e materializações no percurso bem-sucedido | 244 + 61 |
| Mediana das chamadas de upload bem-sucedidas | 9,139 s |
| Mediana de metadados, download e materialização do readback | 4,023 s |
| Soma das latências de upload bem-sucedido | 566,843 s |
| Soma das latências de readback | 280,765 s |
| Janelas medidas da retomada | 19,570 s, 32,286 s e 46,228 s |
| Restauração local com cmp dos três controles | 2,914 s |
| Pico de RSS por processo local de restauração | 11.840 KiB |

As somas por operação mantêm separadas as duas falhas anteriores e as listagens de conciliação. A vazão das chamadas de upload bem-sucedidas foi de aproximadamente 0,063 MiB/s. O ensaio incluiu duas sequências de retomada operadas pelo agente e nenhuma intervenção humana de transferência. Não houve execução de campanha. A restauração dos artefatos usou os segmentos dos readbacks autenticados na mesma VM. [Recibos sanitizados](../benchmarks/sces/operational-pilot.json)

## Tentativa remota de 1 GiB

A execução usou controles históricos autorizados na pasta privada de infraestrutura, sem coleta de 2.6. A janela iniciou a partir de 61 envelopes conferidos no piloto de 500 MiB. O quarto artefato, baseline H-S2 de 175.483 ofertas, completou 36 segmentos e um manifesto. A releitura autenticada recompôs seus 333.072.279 bytes em uma raiz nova da mesma VM. O quinto controle chegou a 10 de 22 segmentos confirmados.

| Medida | Resultado |
| --- | ---: |
| Conferido cumulativamente por SHA-256 e AEAD | 108 envelopes, dos quais 104 segmentos e quatro manifestos |
| Volume cifrado cumulativo no escopo | 66.027.865 bytes |
| Bruto dos quatro artefatos reconstituídos na mesma VM | 870.965.179 bytes |
| Novos envelopes confirmados nesta janela | 47, somando 28.782.314 bytes |
| Ações bem-sucedidas do conector e materializações nesta janela | 195 e 47 |
| Releituras bem-sucedidas com duas páginas de listagem | 7 |
| Tempo da janela pela criação e última escrita do log | 854 s, com resolução de 1 s |
| Vazão útil cifrada na janela, incluindo verificação e pausa | 33.703 bytes/s, sem extrapolação de vazão sustentada |
| Uploads bem-sucedidos | 404,733 s somados e mediana de 8,551 s |
| Metadados, download e materialização bem-sucedidos | 233,684 s somados e mediana de 3,938 s |
| Publicação do quarto artefato | 665,026 s |
| Verificação AEAD na janela e restauração do quarto bruto | 18,922 s somados de AEAD e 2,538 s da restauração local |
| Menor saldo livre amostrado no overlay | 657.170.432 bytes |
| Intervenção | Uma janela operada pelo agente, zero intervenções humanas de transferência |

O 11º segmento do quinto artefato tinha 658.800 bytes. Sua primeira tentativa de upload durou 14,392 s e retornou a classe sanitizada `policy_or_review`, sem status HTTP, `Retry-After` ou causa específica preservada. A conciliação em quatro páginas não encontrou uma cópia. Depois da pausa, a releitura do escopo privado em duas páginas confirmou 108 envelopes e zero correspondências para o envelope reservado. Não houve segunda tentativa, troca de rota ou publicação do quinto manifesto. Os bytes selados reservados e os originais foram preservados. Backoff e jitter ficam reservados às falhas transitórias identificadas e às ações permitidas. O registro não permite atribuir a interrupção à cota.

O piloto mediu progresso real e deixou o limiar remoto de 1 GiB incompleto. A VM também executava preparação C07. O saldo amostrado não mede pico de staging exclusivo, e a janela não aferiu pico de RAM do conector, TTL de sessão ou disponibilidade sustentada. O ensaio local de Rclone documentou confirmação de integridade na presença de conflito de nomes. Nenhum OAuth foi configurado e nenhum Pi foi usado. [Telemetria sanitizada](../benchmarks/sces/operational-pilot.json) · [Contingência](../docs/phase2/DRIVE.md#contingência-de-transporte-do-sces-v1-no-pi-existente)
