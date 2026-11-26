# CAP-06 · Validação inicial de escalabilidade

Ambiente local Linux x86-64, Rust 1.85.1 e dependências `--locked --offline`, sem custo adicional. O perfil Verification Engineer gerou as entradas a partir do pré-registro, comparou as saídas e registrou as observações. A coordenação verificou 24 blobs do snapshot de execução contra o código, testes e manifestos do head `7cc3216577f02bb0f730094691a900b7a2bfcbb2`. [Dados e hashes](../benchmarks/cap06/evidence/capacity-v1.json)

| Caso | Ofertas | RSS máximo, KiB | Tempo, s | Saída, MiB | Ofertas/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| H-P1 disperso, prefixo técnico | 65.536 | 8.576 | 1,47–1,93 | 128,29 | 33.961–44.546 |
| H-P1 disperso, integral | 70.156 | 8.576 | 1,18–1,25 | 136,86 | 56.134–59.468 |
| 8×8 M0, integral | 175.483 | 8.576 | 1,12–1,30 | 194,78 | 134.720–157.144 |
| 16×16 M0, integral | 703.522 | 8.576 | 3,86–4,46 | 592,91 | 157.619–182.440 |
| H-P1 concentrado, integral | 70.156 | 8.576 | 0,38–0,38 | 23,68 | 185.020–186.440 |

Cada linha usa duas execuções sequenciais. `cmp` confirmou igualdade integral entre repetições. O RSS vem de `getrusage` do subprocesso. O tempo inclui leitura, duas passagens de digest, simulação e publicação. A vazão divide o número completo de ofertas pelo tempo de parede, em ofertas por segundo do programa. O medidor deixa a validação externa de ledger fora desses tempos. Cada execução foi contínua até seu horizonte, preservando a ordem entre janelas.

As saídas retidas somaram 1128809604 bytes. O maior caso produziu 621708059 bytes em um arquivo. Antes da comparação, o verificador reteve as duas cópias, totalizando 1243416118 bytes de saída, além das entradas e dos artefatos dos demais casos. Essa contagem cobre os dois arquivos observados. O staging do publicador é o arquivo que recebe a segunda saída antes do rename. Todos os hashes e contadores por ID estão no relatório.

O caso de 65.536 é o prefixo inicial do H-P1 disperso da semente 0, com 59.144 ofertas na coorte do prefixo e 63.764 na coorte do traço integral. Essa divisão é de teste de fronteira. O programa executa todo o traço selecionado como uma unidade e o caso integral está na linha seguinte. Os outros três volumes são traços completos com mapas, janelas, sementes e carga do pré-registro. O caso concentrado usa o mesmo traço H-P1 do disperso. Foram 70.156 recusas explícitas por ausência de rota e a coorte manteve seu denominador de 63.764.

No prefixo, o coletor original e a via otimizada concordaram nos 876.772 eventos ordenados, em 65.536 terminais por ID, em censura e nos observáveis. A comparação canônica normalizada teve SHA-256 de eventos `c085d0d4c31a9cb61f1decf6c174b5cf983795af5d2cb66b720ed680b667502c` e de terminais `12aff23c7af74f292a069d87d5a4548e122dcbd6357eb207742545188771f651`. O original usou 79.572 KiB de pico. A fronteira original de 65.537 ofertas foi recusada e o fluxo aceitou as entradas maiores. A regressão do CLI cobre caminho de saída equivalente a cenário ou traço, digest inválido e preservação do resultado anterior.

O CAP-04 preservou as fixtures de política e replay. A preparação para a comparação integral tem como próximo trabalho o segundo motor por ciclos. A escala do perfil HSF na carga alta de H-S2 e o orçamento das 30 sementes e das 9.600 execuções principais ainda exigem preflight. O HSF continua pela API coletora neste pacote. Verificações de capacidade em um host compartilhado não estimam desempenho de wafer. [Reprodução](../benchmarks/cap06/README.md) · [Layout CAP-04](../benchmarks/cap04/REPRODUCTION.md)

A fixture [HSF pareada](../benchmarks/cap06/hsf_parity.rs) foi executada no coletor original e no candidato. Conferiu dois commits, uma recusa por política, dois descartes de pedido, uma confirmação válida e uma resposta obsoleta recusada. `cmp` retornou 0 no resultado canônico completo, com SHA-256 `ed4ee5798af3164cd92e30d176484b5601fefa418c9227ff731a5213bb6e3009`. O resultado atesta os casos de identidade, replay, revogação e reset modelados pela fixture.
