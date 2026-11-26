# Traços e resultados em fluxo

A entrega CAP-03 executa o perfil unidirecional do protocolo no mesmo motor de eventos usado pelos coletores em memória. O modo dispõe de rotas compartilhadas por par em um mapa fixo. A API de memória e HSF e os comandos `validate` e `publish` continuam disponíveis. A opção em fluxo aceita cenários `baseline` com objetos vazios e respostas desabilitadas.

```sh
cargo run --locked --release -- stream \
  --scenario scenario.json \
  --trace offers.jsonl \
  --trace-sha256 "$(sha256sum offers.jsonl | cut -d' ' -f1)" \
  --output result.jsonl \
  --commit "$(git rev-parse HEAD)"
```

Use o SHA congelado do traço pré-materializado nas campanhas. O SHA de commit fornecido pelo chamador tem validação sintática e deve identificar a implementação que o executa. O CLI é silencioso em caso de sucesso e retorna erro no stderr com código diferente de zero em caso de falha.

## Traço de ofertas, versão 1

O traço contém JSON UTF-8 por linha com LF final, inclusive no cabeçalho e na última linha. Cada linha tem no máximo 1.024 bytes, incluindo LF. O SHA-256 fornecido é o dos bytes integrais do arquivo. A primeira linha útil é o cabeçalho e as seguintes são ofertas individuais. Um arquivo com só cabeçalho representa zero ofertas.

```jsonl
{"record":"header","schema_version":1}
{"bytes":32,"cycle":0,"destination":1,"id":0,"source":0}
```

Os campos de oferta são inteiros não negativos. Cada ID é a posição original da oferta, a partir de zero. A ordem é `(cycle,source,id)`. Fonte e destino devem estar na geometria. O ciclo de oferta deve preceder `duration_cycles` e o tamanho total deve estar entre 1 e `max_packet_bytes`. O total deve caber em `traffic.attempt_limit`, sujeito ao teto do cenário. Referências a tiles indisponíveis podem ser ofertas válidas e seguem a classificação de admissão. As rotas XY e up/down e o grafo de dependências seguem o planejador 2.2. O comando aceita um traço explícito para o cenário e não gera tráfego a partir das sementes.

## Resultado, versão 1

O formato usa JSON compacto com LF, ordem determinística de campos da implementação e quatro tipos de registro. Os campos são identificados por nome.

| Tipo | Campos e semântica |
| --- | --- |
| Header | `record: "header"`, `schema_version: 1`, `commit`, `scenario_sha256` da forma canônica do cenário 2.0 incluindo LF e `trace_sha256` do arquivo de entrada. |
| Evento | `record: "event"` e `event`, com os mesmos campos, tipos e sequência global da API do [motor](ENGINE.md). A emissão segue a ordem das transições. |
| Estado final | `record: "terminal"`, `packet` e `state` com o mesmo conteúdo de `PacketState`. Entregas, recusas e descartes emitem um registro após o evento terminal. No horizonte, os IDs em admissão pendente ou em trânsito recebem o estado censurado em ordem crescente de IDs. Cada oferta possui exatamente um registro deste tipo. |
| Footer | `record: "footer"`, `counts`, `event_count`, `terminal_count`, `last_progress_cycle`, `horizon_cycles` e `peak_active_packets`. O contador de estados finais confere com as ofertas. O pico é um diagnóstico do armazenamento ativo e inclui o candidato corrente de ingresso. |

A primeira linha é o cabeçalho e a última é o footer. No meio, estados finais podem estar intercalados com eventos. Para comparar com o coletor em memória, filtre registros de evento na ordem em que aparecem e ordene os estados finais por ID. O footer conserva o número de tentativas, admissões, recusas, pendências, entregas, descartes e pacotes em trânsito. `last_progress_cycle` é nulo se não houve evento.

## Memória, publicação e retomada

O pré-processamento percorre o arquivo para validar ordem, quantidade, hash e a tabela de pares efetivamente referenciados. A execução rebobina o mesmo arquivo aberto e repete a validação durante o consumo. Um par ausente da tabela de pré-processamento e qualquer divergência de hash impedem publicação. Há um candidato de lookahead, buffers de leitura e escrita de 64 KiB e um limite de 1.024 bytes por linha. Os estados de pacotes finalizados saem da memória na emissão. Os demais ocupam uma entrada por pacote ativo, limitada por slots locais, slots direcionais e candidato de ingresso. Eventos já emitidos não permanecem no motor.

A publicação grava no temporário exclusivo do mesmo diretório, confere hash e conservação, escreve o footer, sincroniza o arquivo e renomeia. Erros de leitura, escrita ou validação preservam o resultado anterior. Uma interrupção abrupta pode deixar um arquivo temporário órfão. Resultados parciais permanecem no temporário. A retomada reexecuta a unidade de trabalho por traço; não persiste estado no meio de ciclos. A renomeação tem a garantia de visibilidade atômica do sistema de arquivos local, com as limitações de durabilidade já descritas na [infraestrutura](INFRASTRUCTURE.md).

As medições de capacidade, os traços de volume completo e a comparação científica pertencem às tarefas de verificação previstas. A equivalência de coletores em uma fixture não demonstra equivalência de um motor independente.
