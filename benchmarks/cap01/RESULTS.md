# CAP-01 · linha de base sintética da 2.4

A base medida corresponde ao código em `880878b74d9d60b3b7cd1cd7a69a19d9f8d1a4b2`. A coordenação conferiu os 20 blobs de código, testes e manifestos no GitHub. O perfil de revisão checou de forma independente os 14 arquivos de build e a correspondência entre os logs, tabelas e hashes. O harness foi compilado como exemplo em cópia isolada. [Checksums da base](BASELINE.sha256)

## Configuração e medição

- Malha bidirecional intacta 16 × 16, IDs em ordem de linhas, B=16 bytes/ciclo, L=2 ciclos. Quatro slots por fila de injeção, entrada direcional e recepção. Ingresso e serviço de zero ciclos. Sem falhas, HSF, respostas ou acesso a scratchpad.
- 65.536 ofertas de 32 bytes, 16 por ciclo, ciclo `id / 16`, origem `id mod 256`, destino `origem xor 0x88`. A drenagem é de 10.000 ciclos após os 4.096 ciclos de oferta. São 256 pares distintos, cada um com 16 saltos planejados. A soma de 1.048.576 chega exatamente ao teto atual.
- O método mede três execuções separadas por roteamento. `plan` cria o planejador, verifica dependências e calcula e descarta as rotas. `engine` chama `run_routed`, incluindo seu planejamento e seus registros em RAM. `json` acrescenta `canonical_json()` em memória e SHA-256. Os tempos de subprocesso incluem arranque e término. Os tempos internos isolam planejamento, consultas ou codificação. O JSON completo foi contado e hasheado em memória.
- Linux x86_64, Rust 1.85.1 compilado em release com Cargo offline e locked, glibc 2.41. Quota de CPU de quatro núcleos e teto de cgroup de 16 GiB. A máquina é compartilhada. O pico de RSS em KiB vem de `wait4` no Linux, equivalente ao campo de residência máxima do GNU time indisponível. A varredura teve uma coleta não instrumentada por célula e uma execução diagnóstica separada com instrumentação.
- O contador diagnóstico em C usa `LD_PRELOAD` apenas no executável isolado. Soma bytes solicitados em `malloc`, `calloc` e `realloc` com contagem de cada pedido inteiro de `realloc`. Pode incluir bibliotecas ligadas e não cobre interfaces de alocação que não passam pelos símbolos interceptados. A soma não mede memória viva, RSS ou cópias efetivas. O interpositor é uma ferramenta diagnóstica externa, confinada ao processo do benchmark. Ele chama símbolos privados de glibc, tem portabilidade limitada e fica fora do código Rust e do build de produção. A revisão técnica conferiu seu escopo e os logs. Tempos da coleta instrumentada ficam nos logs, separados das medições principais.

Executar `bash reproduce.sh` a partir deste diretório em um checkout Git com Rust 1.85.1, cache Cargo preenchido, Python 3, gcc e Linux glibc. O script recompila offline, preserva os logs originais e verifica rejeição de 65.537 ofertas. Os registros daquela execução sintética já estão em [logs](logs). O script também aceita o caminho de uma cópia materializada e confere seus hashes. A medição usa a API de biblioteca diretamente.

## Resultados medidos

| Modo e etapa | Elapsed, s, sem hook | Pico RSS, KiB, sem hook | Bytes totais solicitados, com hook |
|---|---:|---:|---:|
| XY · planejamento | 0,161078 | 7.680 | 50.956.651 |
| XY · motor | 0,834109 | 180.956 | 925.446.837 |
| XY · motor, JSON e hash | 6,174320 | 4.388.904 | 5.332.350.879 |
| up*/down* · planejamento | 0,423127 | 7.680 | 895.147.935 |
| up*/down* · motor | 0,679344 | 112.800 | 1.356.592.617 |
| up*/down* · motor, JSON e hash | 3,732137 | 2.444.020 | 3.751.487.072 |

| Modo | Dependências, ms | Consultas de rota, ms | Entregues | Recusadas | Eventos | Codificação, ms | Bytes canônicos |
|---|---:|---:|---:|---:|---:|---:|---:|
| XY | 146,951 | 11,332 | 65.536 | 0 | 2.424.832 | 5.289,998 | 298.524.559 |
| up*/down* | 147,990 | 273,247 | 34.451 | 31.085 | 1.336.857 | 2.917,052 | 164.243.279 |

Não restou pacote pendente ou em trânsito. O tráfego sintético causou mais contenção no up*/down* e, com as recusas, produziu menos eventos. Os tempos do motor não constituem uma comparação de eficiência de roteamento com igual trabalho realizado. O primeiro ensaio exploratório expôs uma asserção excessiva do harness, que exigia entrega total também para up*/down*. As medições tabuladas foram repetidas com contabilidade e entrega total exigida apenas em XY. O SHA-256 do JSON coincidiu nas execuções com e sem hook para cada modo.

- XY: `2458313f70ac28c5cb156041a6d8818e298e4294d88dc7b4d80145b8f4ec113e`
- up*/down*: `ad7a9fcdefcabd01162378590b930bd20ad115940449726029346a6fb1103032`
- A tentativa 65.537 recebeu `routing offers: exceeds 65536`, saída 1.

## Gargalos do código e critérios para evolução

1. **Serialização e retenção.** `src/lib.rs` materializa uma árvore inteira de `serde_json::Value`, ordena os objetos e materializa o buffer do JSON. O motor conserva eventos e estados em memória até finalizar. O RSS observado em XY com JSON chega a 4,19 GiB com apenas 65.536 ofertas. Os componentes crescem com eventos, estados e bytes codificados. Validar um gravador em fluxo de memória limitada com ordem canônica, equivalência de hashes e publicação atômica. Se o esquema de saída mudar, registrar a versão e verificar equivalência normalizada do contrato.
2. **Roteamento e dependências.** Com V tiles, A arcos, H saltos por caminho e P ofertas, XY calcula cada caminho em O(H) sobre grau limitado. Up*/down* refaz BFS em estados de fase por oferta e reconstrói o caminho, O(V + A + H) por oferta. A verificação de dependências já reutiliza uma BFS por origem e percorre caminhos de todos os pares, com O(V(V+A) + Σ H) para busca e enumeração, além do custo das estruturas do grafo. `run_routed` guarda rotas completas por oferta, O(P + Σ H) de dados do traço roteado. Avaliar compartilhamento por origem ou par sob mapa e modo imutáveis. Verificar desempate e grafo completo, inclusive caminhos ausentes, sem reutilizar estados internos no modelo independente.
3. **Entrada, estados, temporários e negativos.** O CLI da base valida cenário e publica manifesto. Ele tem teto de 4 MiB para o cenário, sem execução de traço materializado pelo CLI avaliado. Medir separadamente ingestão, pico do motor, codificação, rastreamento de estados, bytes de disco, temporários e publicação sob falha. Retestar os limites de oferta, soma de saltos, contador, censura e saída anterior intacta. Registrar contabilidade por oferta, ciclo e estado. Autorizar campanhas apenas após preflight representativo e comparação diferencial obrigatória.

Este teste sintético fornece medições isoladas da base. Ele não executou traços nem coortes do protocolo, não mediu I/O de exportação, HSF ou simulador independente, e não estabelece capacidade para a campanha nem desempenho físico.

A execução integral de `bash reproduce.sh` foi confirmada em [rerun-logs](rerun-logs). Em cada modo o tamanho e SHA-256 do JSON coincidiram nas quatro execuções. As contagens do interpositor coincidiram em cada célula. A repetição alterou os tempos de parede, com 8,026 s para XY com JSON e 6,692 s para up*/down* com JSON. Os picos correspondentes permaneceram em 4.388.764 e 2.444.056 KiB. A repetição confirma a ordem de grandeza do pico sob essa configuração.
