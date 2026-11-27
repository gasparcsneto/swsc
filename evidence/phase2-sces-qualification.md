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
| 1 GiB | 1.074.241.918 | 116 | 73.632.785 | Empacotado e restaurado localmente. Viabilidade avaliada. Ensaio remoto pendente. |

O binário SCES fixou a ordem dos segmentos de até 9 MiB brutos. Para cada controle, a CLI `pack` verificou a origem, `publish` verificou o manifesto e `restore - | cmp -- origem -` verificou a reconstrução sem criar uma segunda cópia densa. Os resultados registram tempos, RSS por processo e espaço livre amostrado. [Contrato SCES](../docs/phase2/SCES.md)

## Primeira janela no Drive

O controle REGEN de 134.516.852 bytes produziu 15 segmentos cifrados e um manifesto final cifrado. O agente usou as operações oficiais de listagem, upload, consulta por ID e download, seguidas da materialização em workspace. Os 16 envelopes totalizaram **9.818.070 bytes**, sem ultrapassar o limite de objeto. Houve **64 ações do conector e 16 materializações**, sem reenvios observados. A janela completa durou 287,457 s. As chamadas de upload somaram 147,958 s. Metadados, download e materialização dos readbacks somaram 69,065 s. A vazão de bytes publicados incluindo toda a janela foi de aproximadamente 0,033 MiB/s.

O manifesto foi publicado após a confirmação do SHA-256 e AEAD de todos os segmentos. O ensaio usou uma invocação do fluxo pelo agente e uma invocação separada de recuperação. Não houve intervenção humana durante a transferência. Um CAS vazio recebeu os segmentos dos readbacks autenticados, sem usar o CAS original. A restauração com `cmp` consumiu 0,819 s além das leituras e da publicação do CAS de recuperação. O menor saldo de disco amostrado na etapa de transferência foi 1.109.803.008 bytes. Os RSS registrados pertencem aos auxiliares locais. O conector não expõe telemetria de RAM ou quota sustentada. A recuperação independente e a qualificação de produção continuam pendentes. [Recibos sanitizados](../benchmarks/sces/operational-pilot.json)

## Interrupção observada no nível de 500 MiB

O controle HSF de 384.978.141 bytes tem 41 segmentos. Foram enviados, relidos e autenticados 39. O próximo envelope, de 633.340 bytes, falhou duas vezes no upload nativo. A retentativa anotada levou 7,542 s e o erro não identificou a causa. A listagem após a tentativa encontrou 55 objetos do piloto, todos associados aos readbacks registrados, com 34.884.249 bytes cifrados. O nome opaco do envelope pendente não tinha correspondência. A reserva local preservou exatamente o mesmo SHA-256 e tamanho, e nenhum manifesto foi publicado para o controle incompleto.

O percurso bem-sucedido dos 55 objetos usou 220 ações do conector e 55 materializações. As duas tentativas falhas e as conciliações adicionais pertencem ao registro de incidente. O valor de 34.884.249 bytes descreve objetos verificados no destino de teste. A reserva de 633.340 bytes continua no livro até conciliar a tentativa pendente. Esses valores ajudam no controle do saldo declarado. O conector não forneceu uma medição de saldo nem identificou limite operacional. A progressão remota para 1 GiB ficou pausada e os cinco controles permanecem com validação local.

A pausa preservou a identidade e o envelope reservado no estado privado do piloto. Confirme a pasta e o objeto por título opaco e ID exato com as ações oficiais. Verifique SHA-256 e AEAD antes de confirmar. Essa conciliação se aplica a futuras interrupções na mesma rota. Em caso de duplicidade ou ausência de diagnóstico, preserve a reserva, o extrato e os resultados confirmados. [Recibo sanitizado](../benchmarks/sces/operational-pilot.json) · [Impedimentos](../BLOCKERS.md)

## Retomada concluída do nível de 500 MiB

A listagem completa no início da retomada não retornou o título opaco do envelope pendente. A reserva local conservou o envelope de 633.340 bytes com seu SHA-256 original. Uma nova tentativa o publicou. O readback conferiu pasta, ID, privacidade, SHA-256 e AEAD. Os 39 segmentos anteriores permaneceram vinculados aos seus recibos. O último segmento foi conferido com o mesmo procedimento. A publicação final exigiu os 41 segmentos. O controle HSF de 384.978.141 bytes foi reconstruído e comparado integralmente. Um terceiro controle levou o bruto acumulado a 537.892.900 bytes. A causa das duas falhas da janela anterior permanece indeterminada.

A rotina de retomada usada na sessão reconsulta o destino antes de cada tentativa. Ela limita a três tentativas uma sequência com resposta transitória identificada, aplicando 5 s e 10 s de espera exponencial com jitter inferior a 1 s. Uma espera exigida pelo servidor acima da janela de 50 s, uma restrição ou um erro sem classificação encerra a sequência. Nenhuma espera de backoff foi acionada na retomada observada.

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
