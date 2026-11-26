# HSF abstrato no simulador

O perfil HSF de P2-4 usa o motor de rotas e scratchpads do P2-3. A API Rust `engine::run_hsf` recebe topologia, objetos de memória, ofertas e política tipada. O perfil anterior permanece acessível por `engine::run_memory`. A API coletora conserva os limites do perfil 2.4. Para traços maiores, o comando `hsf-stream` usa entrada versionada e a mesma sequência de fases. [Fluxo HSF](HSF-STREAMING.md)

## Identidade e política

O harness confiável fornece o contexto de ingresso de cada `HsfOffer::Request`. A configuração associa uma identidade única a um tile de origem, domínio, geração de provisionamento e destinos permitidos. O motor substitui o campo de origem da oferta pela origem derivada desse vínculo antes de calcular rotas. Um ID de ingresso desconhecido é erro de fixture. Um ingresso conhecido sem sessão para o destino gera recusa. Diferentes contextos do mesmo domínio têm sequências e estado de repetição independentes.

O ingresso valida objeto, destino proprietário, intervalo e autorização antes de reservar a fila de injeção. Uma regra autoriza um domínio e uma operação para um objeto quando cobre integralmente o intervalo de bytes requerido e está ativa na época corrente. Os limites superiores dos intervalos são exclusivos. A API limita a configuração a 2¹⁶ regras e rejeita duplicatas exatas. Na ausência de regra aplicável, a solicitação é recusada. O destino revalida sessão, época e regra imediatamente antes do efeito. Eventos de controle antecedem o commit e a admissão do mesmo ciclo.

## Repetição e transição de sessão

A identidade protegida inclui contexto, destino, geração de provisionamento, gerações de reset das duas pontas e sequência por sessão origem–destino. As sequências são atribuídas na tentativa de ingresso bem vinculada e podem apresentar lacunas quando a tentativa é recusada. O estímulo confiável `HsfOffer::Replay` copia o carimbo de uma solicitação original de ciclo anterior e usa outro ID de transporte. A cópia pode partir de uma tentativa carimbada que ficou sem espaço na fila. Sem carimbo disponível, a tentativa recebe recusa. O perfil preserva o conteúdo original da cópia para testar repetição de transporte.

Cada sessão provisionada tem uma janela circular de largura configurada e um maior número consumido. A proteção permite sequência inédita dentro da janela, rejeita duplicatas conhecidas e rejeita números abaixo da janela. A verificação precede o efeito e a marcação bem-sucedida ocorre na mesma transição simulada. O limite de contextos por destino e o produto de capacidade de bits são validados antes da execução. A representação usa palavras de 64 bits, com arredondamento por sessão e metadados limitados pelo número de sessões provisionadas.

Revogação troca a época e preserva a janela. Reset fecha a ponta, avança a geração e reinicia contadores e janelas das sessões associadas. Só um evento confiável posterior reabre o endpoint. Carimbos anteriores mantêm suas gerações antigas e são rejeitados no primeiro ponto de decisão alcançado. Um contador de sequência esgotado impede novas emissões da sessão corrente. As gerações de provisionamento e de reset são componentes separados, com contador de reset monotônico e avanço verificado.

## Efeitos, respostas e conhecimento

Um commit registra o efeito da operação. A resposta opcional é um novo pacote com identificador próprio e correlação protegida com o pedido. Ela usa uma fila finita separada e pode ser recusada por fila cheia ou ausência de rota. Isso preserva o efeito já registrado. No destino da resposta, o HSF usa o carimbo e a autorização do pedido original para revalidar a entrega. Só uma resposta entregue e válida confirma o commit ao solicitante. Sem entrega válida, o estado de conhecimento permanece desconhecido. Os resultados separam estados, contagens e logs de pedidos e respostas.

O harness controla a linhagem de pacotes, as regras e o estado confiável. A v0.1 não modela criptografia, autenticação do enlace, provisionamento físico, efeitos de memória física, canais laterais ou persistência do contador após falta de energia. Diagnósticos da simulação podem revelar identidades, endereços e motivos detalhados e devem ser tratados como saída privilegiada de avaliação. O custo do bitmap e dos controles refere-se à implementação do modelo.

```sh
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo test --locked --offline --all-targets
```
