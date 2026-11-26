# Capacidade para a comparação e a campanha

A análise consultiva do NoC Engineer e do Physical Design Engineer identificou dois custos independentes. O adaptador atual materializa um caminho por oferta e o motor mantém eventos, estados e serialização canônica em memória. A [contagem de volume](../../evidence/phase2-volume-preflight.md) confirma que 175.483 ofertas do caso obrigatório 8×8 excedem as 65.536 suportadas. Os casos de 16×16 precisam do mesmo gate, incluindo 703.522 ofertas na semente 29. Cada semente deve ser conferida no pré-processamento. A contagem mede entradas.

## Sequência proposta para P2-CAP

1. Reutilizar uma rota imutável por par de origem e destino no mapa e modo fixados. Manter o desempate, os autoenvios, a ausência de rota e o orçamento explícito. Preservar as APIs de coleta em memória para os casos existentes.
2. Definir formato versionado de traço e resultados em fluxo. Materializar antes da execução, validar ordem, IDs, quantidade e hash em uma passagem e conferir novamente o conteúdo consumido. Separar o contador global de sequência da retenção dos eventos. Respostas e replay mantêm a identidade original. Publicar apenas após a verificação completa por staging transacional.
3. Comparar coletores em memória e em fluxo nos casos normativos antes de usar traços longos. Exercitar censura, capacidade, entrada modificada, falha de escrita e preservação da publicação anterior. Conferir equivalência semântica, IDs, ordem e contabilidade. Registrar hashes dos bytes de cada formato.
4. Antes da comparação integral, processar a entrada completa de 8×8 da semente 29 e as demais entradas obrigatórias. Antes da campanha, processar o caso 16×16 de alto volume, medir o envelope para as 30 sementes e validar disco, memória, tempo, retomada e multiplicidades. Registrar reprodutibilidade sem descartar ofertas, mudar os denominadores ou reduzir as condições predefinidas.

O aceite de P2-CAP depende de execução registrada, com checksums, contagens, pico de RAM, disco incluindo temporários, tempo e limites do ambiente. Campanha e comparação com o segundo motor permanecem trabalhos próprios. [Bloqueios e escopo](../../BLOCKERS.md) · [Protocolo](../phase1/PROTOCOL.md)
