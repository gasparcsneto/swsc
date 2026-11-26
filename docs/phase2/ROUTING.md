# Roteamento estático e dependências (2.2)

O módulo de biblioteca `swsc::routing` implementa o [ADR de NoC](../phase1/NOC.md) e a parte aplicável do [contrato de dependências](../phase1/DEPENDENCIES.md). O motor de [rotas explícitas](ENGINE.md) continua disponível para testes de transições. O CLI continua a validar cenários e publicar manifestos.

## Uso

- `RoutePlanner::new(&config, RoutingMode::Xy, &failed_tiles)` e `RoutingMode::UpDown` leem a geometria e os enlaces dirigidos do `EngineConfig`. Remova enlaces com falha da lista e informe as falhas de tiles por ID. O planejador remove todos os enlaces incidentes em tiles falhos. O modo `UpDown` exige a presença dos dois sentidos em cada enlace ativo. O modo `Xy` aceita falhas assimétricas.
- `route(source, destination)` retorna a lista de IDs incluindo origem e destino ou `None` se a rota inexiste. Um autoenvio em tile ativo tem caminho de um ID. Um ID fora da geometria é erro. `physically_reachable` consulta o grafo dirigido e independe da existência de rota XY. Registre ida e volta separadamente quando a aplicação precisar de ambas.
- `verify_dependencies()` verifica todas as rotas emitidas para o mapa, incluindo os autoenvios. `run_routed(&config, mode, &failed_tiles, &offers)` faz essa verificação antes de gerar as rotas e executar o motor. As ofertas contêm ciclo, origem, destino e bytes. Quando a oferta chega à decisão de admissão, a falta de rota gera `NoRoute` sem admissão nem reserva de enlace. Uma oferta pode ser recusada antes dessa decisão se o estágio de admissão estiver ocupado.

Em XY, a rota percorre X antes de Y e termina sem rota ao encontrar uma falha. Em up*/down*, cada componente bidirecional recebe uma árvore BFS enraizada no menor ID ativo. Uma transição para menor `(profundidade, ID)` é up e uma transição para maior ordem é down. A busca BFS usa estados de tile e fase, proíbe up após down e desempata saltos de comprimento igual pela ordem N, E, S, W. O motor recebe o caminho inteiro, preservando a escolha de fase entre saltos. A árvore dá um caminho válido entre quaisquer dois tiles da mesma componente.

## Dependências

A verificação agrega as esperas de todas as rotas escolhidas em um único grafo de recursos físicos. A transição de admissão consulta a injeção. O grafo inclui essa dependência por precaução. O motor atual recusa a oferta quando a fila de injeção está cheia. A saída de injeção ou de entrada dirigida pode esperar pela serialização e pelo slot de entrada seguinte. O motor concede os dois atomicamente. A serialização é sumidouro no grafo pois tem liberação agendada, assim como a propagação com slot já reservado. O último recurso do caminho pode esperar pela recepção e esta pelo estágio de serviço. No autoenvio, a origem da espera pela recepção é a injeção local. Serviço e ejeção seguem o contrato do motor. Este incremento cobre pedidos unidirecionais. Uma futura fila de resposta acrescentará dependências à injeção e deverá liberar o serviço mesmo quando estiver cheia, conforme o contrato.

A ordenação topológica ocorre antes da primeira oferta. O diagnóstico contém uma cadeia fechada de recursos e um par origem–destino que gerou cada aresta. Um grafo estrutural acíclico dá evidência sobre esperas circulares sob os recursos modelados. A vivacidade exige ainda arbitragem justa, eventos finitos de liberação e serviço terminal. A verificação não substitui testes de autorização, calibração física ou análise de reconfiguração dinâmica.

## Limites de trabalho

O planejador aceita até 256 posições geométricas, mesmo se parte estiver indisponível. Esse teto limita o custo da verificação exaustiva a 65.536 pares. A busca up*/down* visita até dois estados por tile em cada origem na verificação. Os caminhos são visitados individualmente para formar a união de arestas. O grafo armazena uma testemunha por dependência distinta.

Uma chamada a `run_routed` aceita até 65.536 ofertas e até 1.048.576 saltos planejados, somados por oferta mesmo quando várias ofertas usam a mesma rota. Os limites do esquema de cenário e do motor explícito continuam os mesmos. Exceder um limite do planejador retorna erro antes de executar a bancada, sem truncamento. Na campanha pré-registrada de 16×16 em carga 0,25, 11.000 ciclos de oferta correspondem a aproximadamente 704.000 tentativas esperadas, acima deste incremento. A Fase 2.6 ainda depende de validar capacidade para as condições pré-registradas, incluindo ingestão e saída em fluxo com orçamento, contabilidade e cadência determinística.

## Compartilhamento de rotas (CAP-02)

Cada execução roteada cria uma única tabela vinculada ao mapa estático e ao modo do planejador. A tabela indexa pares dirigidos por origem e destino e internamente guarda fatias imutáveis, carregadas apenas para os pares das ofertas. A busca ocorre uma vez por par demandado. Requisição e resposta usam a mesma tabela com chaves independentes para cada sentido. Um caminho vazio representa par sem rota, inclusive endpoint falho. Autoenvio ativo contém um único ID. As ofertas conservam ordem e ID. Os mesmos caminhos e o grafo completo continuam determinando as transições.

Para V tiles, o índice usa V² slots. Se D pares forem demandados, os caminhos ocupam a soma de seus comprimentos em IDs, limitada por D × V e por 2²⁴ IDs em qualquer geometria admitida. Cada ID de rota ocupa oito bytes. Os limites do índice e dos caminhos pertencem ao armazenamento compartilhado e são distintos dos limites de trabalho por oferta. A biblioteca mantém as APIs explícita, roteada, de memória e HSF e os respectivos formatos de saída. Eventos, estados e JSON coletados ainda demandam memória proporcional ao volume produzido.
