# Scratchpad e confirmações do SWSC 2.3

A API `swsc::engine::run_memory` executa pedidos de memória simbólica no motor comum. O serviço de um slot de cada tile serializa os efeitos em seus objetos. O [contrato de eventos](../phase1/EVENTS.md) regula ciclo e subfase, e os [contratos do HSF](../phase1/HSF.md#4-commit-resposta-e-conhecimento-do-emissor) e de [dependências](../phase1/DEPENDENCIES.md) distinguem efeito protegido, resposta e conhecimento do emissor. A entrega 2.3 implementa o percurso funcional dessa distinção e valida legitimidade estrutural dos pedidos. A autorização por vínculo, época e replay é parte de 2.4.

## Usar e reproduzir

A entrada usa `EngineConfig` e `RoutingMode` do motor anterior, a lista estática de tiles indisponíveis, objetos `MemoryObject`, tentativas `MemoryOffer` e uma capacidade de fila de respostas opcional. Cada objeto declara `id` global único, `owner` como tile, `size_bytes` positivo e marcador `initial_value`. Cada tentativa declara ciclo, origem, destino, tamanho total do pacote e uma operação com objeto, deslocamento, tamanho e comando `Read` ou `Write { value }`. A opção `response_bytes` habilita uma resposta por pedido com o tamanho total fornecido. Cenários sem fila de respostas aceitam apenas pedidos que não solicitem resposta.

```sh
cargo test --locked --test memory
cargo test --locked --test memory h_m1_write_confirmation_then_read_observes_the_committed_value
cargo fmt --all -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
```

Com o lockfile e o cache preenchido, use `--offline` nos comandos Cargo que o aceitam. O CLI da infraestrutura permanece com os comandos de cenário e manifesto. Os testes de integração são fixtures executáveis da API de memória.

## Validação e efeito no destino

O ingresso identifica o objeto e seu proprietário. Recusa objeto inexistente, proprietário diferente do destino, tamanho zero e faixas para as quais `offset > capacity || size > capacity - offset`. A verificação usa subtração protegida e impede overflow para offsets e capacidades de até `u64::MAX`. A recusa ocorre antes da admissão e não gera efeito. O intervalo é semiaberto, com offsets absolutos em bytes lógicos.

O objeto começa com um único intervalo cobrindo todos os bytes. Uma escrita substitui apenas a faixa indicada por um marcador `u64` e combina vizinhos de mesmo valor. A leitura captura a interseção ordenada entre sua faixa e os intervalos comprometidos. O valor capturado no serviço é imutável no log, mesmo quando uma escrita posterior ocorre enquanto a resposta está em trânsito. O tamanho da região não determina a memória alocada. A instrumentação conserva até 2²⁰ segmentos simbólicos entre estado vivo e capturas registradas. O tamanho autorizado de cada pacote é 1 a 65.536 bytes, e o tamanho lógico solicitado independe do tamanho serializado no perfil abstrato. As rotas respeitam os limites do planejador 2.2, incluindo 256 tiles e o orçamento agregado de 1.048.576 saltos planejados de pedidos e retornos, somados por oferta. Caminhos repetidos compartilham uma tabela imutável por mapa de execução.

A conclusão do serviço aplica o efeito ou captura o valor, registra o `Commit` da requisição e libera o estágio. Somente a tentativa de resposta é condicionada à disponibilidade de fila e de caminho. O destino calcula a rota de retorno independentemente da ida, usando o mapa ativo do 2.2. Um pedido cuja ida falhe não produz commit. Uma resposta cuja volta falhe vira recusa própria depois do commit do pedido.

## Respostas e contabilidade

A porta de injeção de resposta é uma FIFO dedicada por tile, de 1 a 256 slots, depois da injeção de pedidos na ordem das entradas round-robin. O orçamento de filas inclui essa capacidade e preserva o teto de 2²⁰ slots configurados. Resposta produzida no ciclo `t` pode disputar rede ou ejeção local a partir de `t+1`. Ela usa as mesmas portas direcionais, reservas, ejeção e serviço da classe de pedidos. O consumidor de resposta conclui sem gerar nova resposta.

Falta de rota de retorno e fila de resposta cheia produzem respectivamente `no_route` e `response_queue_full` antes de admitir a resposta. Quando as duas forem aplicáveis prevalece `no_route`. O serviço jamais espera pela injeção de resposta. O grafo 2.2 inclui a nova entrada, caminhos físicos compartilhados e consumo terminal, sem dependência de serviço para entrada de resposta. Falha de configuração e esgotamento de orçamento retornam erro. Censura por horizonte conserva a distinção entre uma resposta recusada, pendente na fila ou ainda em trânsito.

O `MemoryResult` fornece os observáveis abaixo.

- `commits` registra separadamente o ID de pedido, ciclo, tile, operação e efeito `Read` ou `Write`. A lista segue a ordem efetiva de conclusão.
- `responses` associa um ID próprio ao pedido e registra direção, bytes e estado de transporte. O ID é `2⁶³ + request_id`. Apenas respostas oferecidas aparecem nessa lista, inclusive as recusadas.
- `knowledge` é indexado por pedido. Um resultado só se torna `Confirmed` quando o destinatário da resposta conclui seu serviço. O método `confirmed_commit` recupera o efeito correspondente, incluindo o snapshot de leitura. Antes disso o estado é `Unknown`. A presença de um commit no log de instrumentação indica efeito no destino.
- `engine.packets` conserva o vetor indexado por ID de pedido. `engine.events` e `engine.counts` incluem as duas classes. `request_counts` e `response_counts` são reconstruídos dos estados finais e conferidos com os contadores do motor. A serialização canônica preserva a ordem das listas e ordena chaves. Ela se destina à comparação de fixtures.

## Oráculos e limites de aceite

H-M1 usa uma malha 2×1, pedido e resposta de 32 bytes, 16 bytes/ciclo, latência fixa de dois ciclos e serviço zero. A escrita oferecida em 0 compromete-se em 3. Sua confirmação é entregue em 7. A leitura oferecida no primeiro ciclo seguinte compromete-se em 11 e recebe confirmação em 15. Os ensaios variam o momento das escritas concorrentes do proprietário. O oráculo da leitura é a última escrita no log de commits antes do serviço da leitura. V07 testa faixa interna, fim exato, faixa que ultrapassa a região e soma que excederia o tipo. A variante de retorno sem caminho e a de FIFO cheia preservam o commit e deixam o emissor sem confirmação.

A variante de negação por política de H-M1, a invalidação autenticada de sessão e a proteção da resposta contra replay e divulgação são testes de 2.4. O modelo independente e as campanhas continuam previstos para 2.5 e 2.6. As unidades são ciclos e bytes lógicos do modelo.
