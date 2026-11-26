# Infraestrutura Rust do SWSC 2.0

O CLI valida metadados de cenário e publica um manifesto de reprodução. Os limites lógicos seguem o [protocolo da Fase 2](../phase1/PROTOCOL.md#8-limites-saturação-e-fechamento). O manifesto contém os parâmetros e orçamentos declarados. As fases seguintes implementarão topologia em memória, motor, traços, resultados e interpretação experimental.

## Uso

```sh
cargo run --locked -- validate --scenario tests/fixtures/minimal.json
cargo run --locked -- publish --scenario tests/fixtures/minimal.json --output manifest.json --commit "$(git rev-parse HEAD)"
cargo fmt --all -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
```

A resolução usa o `Cargo.lock` e a toolchain `1.85.1` fixada em `rust-toolchain.toml`. Acrescente `--offline` aos comandos Cargo que usam dependências quando os pacotes já estiverem no cache. A validação bem-sucedida é silenciosa. Em caso de erro, o CLI escreve diagnóstico no stderr e devolve código 1. A biblioteca oferece `parse_scenario`, `read_scenario` e `publish_manifest`. A publicação só aceita um `ValidatedScenario`.

## Cenário JSON versão 1

O arquivo é JSON UTF-8, com no máximo 4 MiB (4.194.304 bytes), contando espaços. Campos desconhecidos e duplicados são erros. Os números são inteiros não negativos representáveis por `u64`. Todos os campos são obrigatórios, exceto `queues.response` e `policy.replay`, cuja omissão equivale a `null`. As listas podem ser vazias se suas restrições permitirem.

| Campo | Formato e unidades |
| --- | --- |
| `schema_version` | Inteiro 1. |
| `geometry` | `width` e `height`, em tiles, cada eixo de 1 a 64. Até 4.096 posições. ID de tile `y × width + x`, a partir de zero. |
| `tiles` | Um objeto por posição, com `id` único e `kind` em `compute`, `memory`, `security` ou `io`. |
| `links` | Um registro `{from,to,bytes_per_cycle,latency_cycles}` por direção de cada par de vizinhos ortogonais. `from` e `to` são IDs de tile. Largura positiva em bytes por ciclo e latência de 1 a 2³² ciclos. |
| `queues` | `admission`, `injection`, `directional`, `reception`, `service` e `response`. Capacidades em slots de pacote. Admissão e serviço têm um slot cada por tile. Injeção e recepção por tile, entrada por direção e a fila de resposta opcional por tile têm de 1 a 256 slots. `response: null` desabilita respostas. |
| `max_packet_bytes` | Tamanho total em bytes, de 1 a 65.536, incluindo cabeçalho. |
| `routing` | `xy` ou `up_down`. |
| `faults` | `tiles` lista IDs de tiles indisponíveis. `links` lista arcos indisponíveis, cada um `{from,to}`. IDs e arcos precisam existir e não podem se repetir. Em `up_down` toda falha de arco exige o arco inverso na lista. |
| `timing` | `duration_cycles` positiva e `drain_cycles`, `ingress_cycles`, `service_cycles` possivelmente zero, todos em ciclos, cada um até 2³². A duração mais drenagem também tem limite de 2³² ciclos. |
| `traffic` | `traffic_seed`, `fault_seed` em `u64`, `algorithm: "splitmix64"`, `algorithm_version: 1`, `pattern` em `uniform`, `hotspot` ou `explicit`, fração de carga `load_numerator` entre 0 e 100 sobre `load_denominator: 100` em tentativas por tile por ciclo, `packet_bytes` entre 1 e `max_packet_bytes` e `attempt_limit` entre 0 e 2²⁴. A entrega 2.0 valida a declaração, inclusive para o padrão explícito. A validação do traço materializado pertence a incrementos posteriores. |
| `policy` | `mode` em `baseline` ou `hsf`, `initial_epoch`, `replay`, `contexts`, `objects`, `rules` e `revocations`. Em `baseline`, reproduzir `initial_epoch: 0`, `replay: null` e listas vazias de contextos, regras e revogações. Objetos são permitidos em ambos os modos. |

Cada `policy.replay` obrigatório em `hsf` declara `contexts_per_destination` entre 1 e 256 e `window` entre 1 e 1.024 números de sequência. Cada contexto usa `{id,source,domain,generation,destinations}`, com ID único, `source` um tile e `destinations` uma lista não vazia de IDs de tiles distintos. O número de contextos declarados para cada destino respeita o limite configurado. Cada objeto usa `{id,tile,size_bytes}`, com ID único, posição válida e tamanho em bytes positivo. Cada regra usa `{domain,object,operation,start_byte,end_byte,start_epoch,end_epoch}`, com domínio e objeto declarados, operação `read` ou `write`, intervalos semiabertos não vazios e intervalo de bytes contido no objeto. Regras idênticas são inválidas. Cada revogação usa `{cycle,epoch}`, com ciclo único dentro do horizonte e épocas estritamente crescentes em ordem de ciclo, começando depois da inicial.

## Orçamentos, reprodução e publicação

O manifesto possui `schema_version`, `commit`, `toolchain`, `scenario_sha256`, `scenario` e `budgets`. O commit provém do chamador. A validação sintática exige 40 dígitos hexadecimais minúsculos. O CLI aceita essa declaração sem consultar o Git. A toolchain no manifesto indica a versão fixada pelo projeto. Comandos de reprodução devem usar essa versão e o lockfile.

- `tile_count` e `directed_link_count` incluem posições e direções no mapa físico para fazer estimativa conservadora. Falhas preservam o orçamento configurado.
- `total_queue_slots` soma as quatro filas locais por tile, a fila de resposta por tile se habilitada e as entradas direcionais por enlace físico dirigido. A contagem deve ficar entre 1 e 2²⁰.
- `max_buffered_packet_bytes` é `total_queue_slots × max_packet_bytes`. É uma envoltória lógica de bytes de pacotes nos slots, sem metadados. O teto implícito é 2³⁶ bytes. Ela não estima RAM instalada, memória do processo ou bytes físicos no enlace.
- `replay_bitmap_bits` é zero no controle, ou `tile_count × contexts_per_destination × window` em HSF, com teto de 2²⁶ bits. Inclui a capacidade reservável e exclui metadados.
- `horizon_cycles` soma a duração e a drenagem. Usar `u64` e aritmética verificada para a soma e para os produtos agregados. A validação aloca apenas dados de configuração e índices de validação limitados pelo arquivo de entrada. Slots, pacotes, grafo, armazenamento dos objetos e bitmaps são orçamentos calculados.

A normalização ordena tiles, contextos, objetos e destinos de contexto por ID, links e falhas de link por `(from,to)`, falhas de tile por ID, regras por `(domain,object,operation,start_byte,end_byte,start_epoch,end_epoch)` com `read` antes de `write`, e revogações por ciclo. A codificação usa JSON compacto com chaves em ordem lexicográfica e um único LF final. `scenario_sha256` é SHA-256 em hexadecimal minúsculo dos bytes dessa codificação do objeto `scenario` isolado, incluindo o LF. O manifesto não inclui data, hora ou duração de parede.

O publicador valida a entrada, calcula o digest e gera todo o conteúdo antes de criar um temporário exclusivo no diretório de saída. Em Linux, grava e sincroniza o temporário e publica por uma única renomeação atômica no mesmo sistema de arquivos. Um erro antes da renomeação preserva o arquivo de saída anterior. Um erro de publicação aciona limpeza do temporário. Publicações bem-sucedidas concorrentes para o mesmo caminho substituem o destino na ordem em que concluem a renomeação. Use um diretório sob controle do operador. Queda do processo pode deixar um temporário órfão. A garantia é de visibilidade atômica no Linux testado. Durabilidade da renomeação após perda de energia não faz parte do contrato.
