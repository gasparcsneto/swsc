# Motor determinístico do SWSC 2.1

O motor executa transições de pacotes com rotas explícitas para validar a ordem, a capacidade e a contabilidade antes de introduzir roteamento automático. O [contrato de eventos](../phase1/EVENTS.md) é a referência normativa. Os testes de integração chamam a biblioteca pública com fixtures pequenas e oráculos manuais.

## Executar

```sh
cargo test --locked --test engine
cargo test --locked --test engine v02_matches_analytic_three_hop_serialization
cargo fmt --all -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
```

Os comandos Cargo com dependências aceitam `--offline` depois de preencher o cache travado. O CLI de 2.0 continua a validar cenários e publicar manifestos. A entrada do motor 2.1 é a API Rust.

```rust
use swsc::engine::{run, EngineConfig, Link, Offer};

fn main() -> Result<(), String> {
    let config = EngineConfig {
        width: 2,
        height: 1,
        links: vec![Link { from: 0, to: 1, bytes_per_cycle: 8, latency_cycles: 2 }],
        injection_slots: 1,
        directional_slots: 1,
        reception_slots: 1,
        ingress_cycles: 0,
        service_cycles: 0,
        horizon_cycles: 10,
    };
    let offers = vec![Offer { cycle: 0, source: 0, destination: 1, bytes: 8, route: vec![0, 1] }];
    let result = run(&config, &offers)?;
    assert_eq!(result.counts.delivered, 1);
    print!("{}", String::from_utf8_lossy(&result.canonical_json()?));
    Ok(())
}
```

## Entrada e calendário

O ID de tile é `y × width + x`. As dimensões aceitam 1 a 64 tiles por eixo. A fixture fornece enlaces dirigidos ortogonais e únicos, com banda positiva em bytes/ciclo e latência de 1 a 2³² ciclos. A lista pode conter só os arcos usados. Rotas não vazias incluem ambos os endpoints, referenciam enlaces disponíveis e não repetem tiles. Rota vazia é uma tentativa sem caminho e recebe recusa. A posição da oferta na lista é o ID. Ofertas têm 1 a 65.536 bytes no total e devem ocorrer antes do horizonte exclusivo. O limite de ofertas é 2²⁴. Ingresso e serviço aceitam zero a 2³² ciclos e cada estágio tem um slot por tile. As demais capacidades aceitam 1 a 256 slots. O orçamento agregado da fixture usa tiles e enlaces definidos e tem teto de 2²⁰ slots. As filas e o traço crescem conforme a ocupação efetiva.

- Controle opcional é processado antes da primeira chegada. Chegadas têm ordem por tile de destino, tile de origem e ID. Cada chegada converte uma reserva em ocupação. Ela pode disputar ejeção nesse ciclo, e disputa um enlace a partir do seguinte.
- O destino, em ordem crescente de tiles, conclui o serviço devido, tenta ejeção com a capacidade então disponível e transfere a cabeça da recepção para serviço. Serviço de duração zero pode concluir nessa fase. A fila de entrada respeita sua cabeça. Autoenvio pode ejetar a partir do ciclo seguinte à admissão.
- Ingresso conclui admissões pendentes antes das novas ofertas em ordem de tile fonte e ID. Falta de slot de admissão ou de injeção gera recusa explícita. Uma admissão inicial com rota remota pode disputar enlace no mesmo ciclo.
- Arbitragem avalia tiles pela posição do roteador que possui a saída, depois portas N, E, S e W. Cada porta usa round-robin nas cinco entradas N, E, S, W e injeção. O cursor começa na primeira entrada e só avança após concessão. As concessões observam a ocupação e as reservas congeladas no início da fase. Remoção da origem, reserva remota e serialização são aplicadas após formar a lista de concessões.
- O estado final registra cada ID uma vez. Os eventos de concessão e chegada marcam a abertura e o consumo de uma reserva. O traço registra mudanças de estado em vez de repetir snapshots em ciclos ociosos. O motor salta ciclos sem transições agendadas e sem mudanças que possam tornar uma fila elegível.

`link_timing` usa o teto inteiro de bytes/banda e soma de ciclos verificada. Se o início for `t`, o enlace aceita nova partida a partir de `t + serialização` e o pacote chega em `t + serialização + latência − 1`. A janela executada é `[0, horizon_cycles)`. IDs pendentes permanecem no estado do estágio ou trânsito, com ciclo devido quando aplicável. O resultado distingue tentativas, admissão, recusa, pendência de admissão, entrega, descarte e tráfego em trânsito. O motor verifica as duas identidades de conservação antes de retornar o resultado. Erro devolve diagnóstico e a API não publica arquivo.

## Controle sintético

`run_with_controls` aceita eventos explícitos de reset, restauração e revogação. O reset fecha o endpoint e avança a geração antes do serviço do mesmo ciclo, mantendo reservas, filas e efeitos anteriores. A restauração reabre o endpoint em ciclo posterior. Revogações avançam uma época global do ensaio. Os endpoints começam abertos na geração zero e a época começa em zero. A oferta em endpoint aberto captura as duas gerações e a época. Admissão pendente e serviço revalidam esse estado. Fechamento, geração antiga e época antiga produzem razões explícitas. Comandos concorrentes usam ordem reset, restauração e revogação, com desempate por alvo e ID de controle. Dois comandos para o mesmo endpoint no mesmo ciclo, revogações simultâneas e restauração sem reset anterior são erros de configuração.

`EngineResult` expõe transições de pacotes e comandos de controle em listas separadas com uma sequência global conjunta. Controles têm ID pela posição da lista de comandos. `packets` preserva a ordem de oferta. `canonical_json` ordena as chaves e emite JSON compacto com LF final. O teste de repetibilidade compara bytes tomando o mesmo traço de ofertas e permutando apenas a lista de enlaces.

## Evidência e limites

V02, com banda de 8 bytes/ciclo, latência de dois ciclos e serviço zero, tem saídas em 0, 3 e 6 para 8 bytes e conclui no ciclo 8. Para 16 bytes, sai em 0, 4 e 8 e conclui no ciclo 11. Esses tempos são ciclos abstratos do modelo.

O motor desta entrega usa entrega abstrata como terminal do serviço. O perfil de controle testa ordem e censura. A malha com rotas calculadas, as políticas de falha, a verificação de dependências, scratchpads, geração de resposta, HSF real, replay e a comparação com o segundo motor estão previstos nos incrementos correspondentes. Uma fixture de rotas explícitas pode produzir bloqueio estrutural, conservado como pendência até o horizonte. A entrega não avalia desempenho físico.
