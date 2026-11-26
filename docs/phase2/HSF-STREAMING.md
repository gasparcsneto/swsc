# Execução HSF em fluxo

`swsc hsf-stream` executa o horizonte inteiro com o calendário do motor de eventos. A configuração validada determina topologia, falhas, rota, capacidades e tempos. O sidecar de política determina os vínculos de ingresso, escopos, épocas, scratchpads, controles confiáveis e capacidade de respostas. O perfil coletor continua disponível para comparar fixtures pela API Rust. [Transições HSF](HSF.md) · [Ordem normativa](../phase1/EVENTS.md)

```sh
cargo build --locked --release
target/release/swsc hsf-stream --scenario scenario.json --policy policy.json \
  --trace offers-v2.jsonl --trace-sha256 SHA64 --output results-v2.jsonl --commit SHA40
```

## Entrada e proveniência

- O cenário v1 declara o envelope de transporte com política baseline e fila de resposta nula. As configurações específicas do HSF ficam no sidecar. O SHA-256 no resultado cobre o cenário canônico e os bytes do sidecar.
- O sidecar v1 contém `schema_version`, `objects` e `hsf`. Sua lista de controles usa a ação tipada `reset`, `restore` ou `revoke`. A lista de contextos associa ID autoritativo, origem, domínio, geração e destinos. As regras autorizam domínio, operação, objeto e intervalos semiabertos de região e época.
- O NDJSON v2 tem cabeçalho com `record: "header"` e `schema_version: 2`. A oferta externa tem `id`, `cycle`, `ingress`, `destination`, `bytes`, `operation` e `response_bytes` opcional. `ingress` representa a associação feita pelo harness confiável. `source` é uma alegação opcional do pacote, ignorada ao associar identidade e vetor de rota.
- Um replay contém `id`, `cycle` e `replay_of`. A referência aponta para pedido original de ciclo estritamente anterior. IDs são contíguos desde zero e o envelope efetivo deve chegar em ordem de ciclo, tile confiável e ID. O replay recupera o payload original e seu carimbo histórico, inclusive quando a tentativa carimbada ficou sem fila. A repetição sem carimbo produz uma recusa explícita.
- A política tem suas capacidades e controles validados antes da leitura do traço. O preflight incremental valida formato, ordem, identidade, contagem, pares de rota e SHA-256. A execução consome o traço novamente com conferência de hash e contagem. Um índice privado em disco liga o ID à posição de seu pedido original. Os carimbos também usam arquivo temporário privado e registros de 57 bytes por oferta. Limites de campo, índice, janela de replay, fila e segmentos têm diagnóstico explícito.

## Resultado e integridade

O artefato é NDJSON v2 com cabeçalho, eventos de transporte, controles, commits, descritores de respostas, confirmações, estados finais por ID e rodapé. Um commit de leitura contém seu snapshot simbólico. Uma resposta tem ID `2^63 + request_id`. Uma confirmação indica que a resposta correlacionada foi entregue sob a autorização vigente. Os demais pedidos ficam com conhecimento desconhecido. Controles e eventos ocupam a mesma sequência global. Commits, descritores, confirmações e estados são registros da transição e não avançam essa sequência. O rodapé inclui contagem de pedidos e respostas de maneira separada, total de eventos e controles sequenciados, estados publicados, horizonte e pico de pacotes ativos.

O estado ativo é mantido até desfecho ou censura. Filas, reservas de trânsito, controles, regras, epochs, memória, janelas de replay e arbitragens pertencem a uma execução única. Os logs são emitidos ao longo do processamento. O resultado anterior é preservado se o esquema, o digest, o motor ou a escrita falharem. A validação de alias recusa sobrescrever entradas. Em Unix, staging e saída HSF usam permissões privadas `0600`. O publicador encerra o staging e renomeia a saída somente após validação completa.

## Uso na campanha

O perfil H-S2 em alta carga usa 175.483 ofertas do traço pré-registrado. Fixtures próprias exercitam respostas, recusa, replay, revogação, reset e censura. A saída v2 tem mais tipos de registro que o formato baseline v1. A integração da retomada ao formato v2 e o orçamento agregado de armazenamento pertencem ao preflight. Uma captura de leitura pode ser maior que um registro de transporte, sujeita ao orçamento simbólico do motor. Preserve todos os registros brutos conforme o protocolo. [Reprodução H-S2](../../benchmarks/hsf_cap/README.md) · [Plano de capacidade](CAPACITY.md)
