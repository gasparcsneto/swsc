# Especificação do simulador Rust v0.1

Status proposto para revisão da Fase 1. A implementação pertence à Fase 2. Todos os valores abaixo são parâmetros de bancada, em unidades abstratas, e não representam um wafer.

## ADR-001 — Rust e eventos discretos

Adotar Rust estável no host, biblioteca de simulação separada do CLI, execução determinística de uma só thread e formato JSON versionado. A biblioteca recebe uma configuração validada e retorna um resultado serializável. O CLI lê arquivos e escreve resultados, sem acesso a rede. Alternativas avaliadas: um laço por ciclo é mais simples como oráculo pequeno, mas custa ciclos ociosos. BookSim fornece uma referência independente com microarquitetura distinta. Um simulador ISA ou RTL adicionaria detalhes ausentes do contrato de rede. Na Fase 2, fixar toolchain, dependências, licença e algoritmo do gerador no manifesto de execução.

## Modelo e contratos

- Coordenadas inteiras `(x,y)` com origem `(0,0)`. Posições podem representar computação, memória, segurança ou I/O. Cada vizinhança física dá dois enlaces dirigidos configuráveis. Enlaces e tiles inicialmente indisponíveis entram no mapa estático antes do cálculo de rotas. Aceitar dimensões positivas, incluindo malhas unitárias, retangulares e as configurações de comparação e teste. Separar componentes alcançáveis, pares alcançáveis por política de roteamento e capacidade efetivamente entregue.
- Pacote inteiro store-and-forward, com tamanho total incluindo cabeçalho e payload. Uma fila de entrada por direção e uma fila de injeção por roteador, cada uma com capacidade finita em pacotes e tamanho máximo por pacote. FIFO em cada fila, round-robin por saída entre cabeças elegíveis, no máximo uma saída por entrada por ciclo. Resolver conflitos em ordem fixa de portas e atualizar o cursor apenas quando há concessão. Reserva de slot na entrada remota antes da partida. Filas cheias ou enlace ocupado causam backpressure. Nenhum descarte implícito associado à congestão interna.
- O [contrato de eventos](EVENTS.md) define serialização, ordem total de eventos simultâneos, estágio de destino, arbitragem e tratamento de reset. É normativo para o simulador principal e para a comparação independente.
- O pacote carrega identificadores e metadados do [contrato HSF](HSF.md). Apenas o contexto protegido determina identidade. O perfil `baseline` desativa a política para fins de controle e mantém o modelo de recursos. O perfil `hsf` exige autorização no ingresso, revalidação de época e replay no commit. A fila de respostas é dedicada e finita. Uma resposta é tráfego separado, pode ser recusada e jamais bloqueia ou reverte o commit. As dependências constam no [contrato da rede](DEPENDENCIES.md).
- Modos `xy` e `up_down`. No primeiro, caminho X depois Y, sem desvio. No segundo, rotas pré-computadas de acordo com o ADR de NoC. Empates determinísticos e matriz de alcançabilidade por modo. A primeira comparação usa mapas fixos e falhas simétricas. Enlaces unidirecionais isolados ficam fora da comparação up/down. Mudança de topologia em voo requer ADR próprio com drenagem ou isolamento e regras explícitas de reserva, descarte e época de rota. Exercitar reset como cenário de parada e descarte explícito seguido de nova execução.
- Scratchpads particionados por tile e objeto. A versão inicial pode representar conteúdo por valores simbólicos em intervalos, mantendo um log ordenado que permita verificar a última escrita observada pelos testes. Uma operação bem-sucedida aparece no log somente no commit autorizado. IDs de operação e referência de resposta permitem observação por domínio sem inferir uma ordenação global observável pelos clientes.

## Entradas, saídas e execução

| Contrato JSON versão 1 | Campos mínimos |
| --- | --- |
| Cenário | `schema_version`, geometria, tiles, enlaces, slots por fila, bytes/ciclo, latência em ciclos, tamanho máximo, roteamento, mapa de falhas, duração e limite de drenagem |
| Geração | semente de tráfego, semente de falhas, algoritmo e versão, distribuição e carga oferecida em tentativas/tile/ciclo, tamanho e padrão de destino |
| Política | modo, identidades de portas, regras por domínio/objeto/operação, época inicial, eventos de revogação com ciclo, tempos de serviço |
| Resultado | versão de esquema, commit e toolchain, cenário resolvido e hash, sementes, contadores, latências, mapas, eventos opcionais e motivo de término |

O [protocolo de verificação e experimentos](PROTOCOL.md) fixa traces, cargas, sementes, mapas, duração, limites, denominadores, comparação independente e análise. O término por horizonte preserva a coorte censurada e seus estados.

Separar `oferecidos = admitidos + recusados_antes_da_admissão + pendentes_de_admissão` de `admitidos = entregues + descartados_após_admissão + em_trânsito`. O último termo inclui filas, reservas em trânsito, serviço e espera de commit, contando cada ID uma vez. Classificar destino inválido e falta de caminho na admissão entre as recusas antes da admissão, assim como política, entrada inválida e falta de capacidade, com subtipos próprios, antes de reservar o primeiro slot. Publicar taxa de entrega por tentativa e por admissão, vazão útil em bytes/ciclo e pacotes/ciclo, distribuição de ocupação, tempo bloqueado e latências em ciclos da tentativa ao commit e à confirmação (percentis pelo posto mais próximo, nulo na ausência de amostras) e motivos de recusa/descarte. Para vazão em regime, usar completudes na janela de medição divididas por sua duração. Para latência da coorte, incluir tentativas da janela que concluem durante a drenagem, com número das não concluídas. Separar eventos de auditoria dos contadores de tráfego.

Comandos propostos para a Fase 2, ainda sem execução:

```text
cargo fmt --all -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo run --locked --release -- run --scenario scenarios/mesh4.json --output results/mesh4.json
```

Erros de esquema, intervalo, capacidade, identificador, topologia, regra e aritmética devem retornar código diferente de zero e diagnóstico contextual. O CLI deve preservar a saída anterior quando a execução falha. JSON de resultado canônico omite hora de execução e ordena mapas, de modo que configurações idênticas e binário idêntico gerem resultados equivalentes byte a byte. Registrar o ambiente de execução em manifesto separado se incluir data ou tempo de parede. A UI futura consome o JSON exportado.

## Limites e decisões pendentes

A abstração cobre topologia, fluxo, política, serviço e ocupação. Não converte ciclos em segundos sem frequência validada, bytes/ciclo em largura de banda física, ou comutação em energia. Não simula RV64, firmware, Duke, coerência global, criptografia, erros analógicos, calor ou empacotamento. Métricas de custo no v0.1 são ciclos e contadores. Validação dimensional, prova do modelo de espera, novos modos de resposta, dimensionamento físico da política e auditoria de produção exigem revisões posteriores.
