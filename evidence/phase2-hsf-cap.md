# Evidência de capacidade HSF

Executável `e1b33e333691e0c06fbe736e64b64512124dbeed` compilado com Rust 1.85.1, Linux x86-64, dependências travadas e cache local. O Technical Coordinator confrontou 51 blobs do código, ferramentas, testes e documentos da execução com o GitHub. [Dados por caso](../benchmarks/hsf_cap/records/results.json) · [Reprodução](../benchmarks/hsf_cap/README.md)

| Perfil HSF | Ofertas | Entregas com efeito | Recusas | RSS de pico, KiB | Tempo de parede, s | Saída, bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| H-S2 M0 XY 8×8, carga 0,01, semente 0 | 6.937 | 6.937 | 0 | 8.576 | 0,170–0,225 | 18.397.907 |
| H-S2 M0 XY 8×8, carga 0,25, semente 29 | 175.483 | 135.309 | 40.174 | 8.576 | 3,486–3,639 | 384.978.141 |
| Ensaio exploratório M0 XY 16×16, carga 0,25, semente 29 | 703.522 | 267.342 | 436.180 | 16.256 | 14,581–15,760 | 1.324.289.520 |

Os casos H-S2 preservam a origem, destino, ID, tamanho, ciclo, janela e semente do traço pré-registrado. A projeção autorizada associa cada origem a um contexto confiável. Cada oferta escreve um marcador igual ao próprio ID em 16 bytes simbólicos do scratchpad do destino. O perfil unidirecional usa atrasos HSF de um ciclo no ingresso e dois no destino. A coorte de alta carga tem 159.480 ofertas. O ensaio de 16×16 reaproveita o traço M0 integral do protocolo e tem caracterização exploratória fora do contraste H-S2.

Cada caso rodou duas vezes no baseline e duas no HSF, com `cmp` de saídas por perfil. O ledger conferiu estados, efeitos autorizados e commits por ID, janelas, ordem, contagem e digest. Em alta carga, as 40.174 recusas foram contabilizadas como `injection_full`. Todos os IDs terminaram até o horizonte. [Entradas congeladas](../benchmarks/hsf_cap/records/inputs.json) · [Validador](../benchmarks/hsf_cap/verify.py)

O coletor e o fluxo concordaram nos **115.090 eventos, 6.937 estados por ID e 6.937 commits** do H-S2 de carga baixa. O adaptador coletor, com serialização de seu resultado completo, registrou 225.076 KiB de RSS e 0,830 s. A CLI em fluxo registrou 8.576 KiB e 0,170–0,225 s, com saída NDJSON que inclui proveniência. Os dois tempos incluem seus respectivos caminhos de entrada e saída. O teste de alta carga e a escala exploratória excedem o limite de 65.536 ofertas do coletor original. [Pareamento integral de carga baixa](../benchmarks/hsf_cap/compare_low.py)

As medidas de RSS e tempo são do subprocesso e incluem o trabalho das duas passagens de digest, simulação e publicação. O checker roda separadamente. Para os 175.483 pedidos, o limite lógico dos spools privados é 45.993.908 bytes, usando os bytes do traço v2 mais 73 bytes por ID. Para 703.522, é 187.105.105 bytes. Esses limites se somam ao staging da saída e aos artefatos que coexistem durante a comparação. O RSS não inclui o cache de arquivos do host.

O gate local exercitou 73 testes Rust, 12 testes Python preexistentes, 177 comparações 2.5, cinco testes de dependências, quatro testes de mutação e preflight, 21 comparações HSF dirigidas e sete negativas. Formatação, Clippy, release e smoke passaram. Os casos dirigidos comparam revogação, reset, replay, política, scratchpad, respostas, censura e confirmação ao coletor. A preservação da publicação anterior inclui digest inválido, alias e mutação após rewind. [Resultados dirigidos](../benchmarks/hsf_cap/records/directed-parity.json) · [Parecer](../reviews/phase2-hsf-cap.md)

A campanha ainda precisa da verificação de retomada do formato HSF v2, capacidade de armazenamento e preflight para todas as sementes. [Escopo e gates](../docs/phase2/CAPACITY.md)
