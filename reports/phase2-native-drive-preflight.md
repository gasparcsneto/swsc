# P2-DRIVE · Preflight do conector nativo

O proprietário informou 5 TB de capacidade nominal existente. A cota efetivamente disponível, o consumo compartilhado e os limites aplicáveis à área SWSC precisam de confirmação. As bandas abaixo são projeções de capacidade. B-REGEN-DURABLE, B-P2-6-CAP e C07 permanecem abertos. [Preflight anterior](phase2-drive-preflight.md) · [Impedimentos](../BLOCKERS.md)

## Evidência de qualificação

**Modo A · plugin nativo no Codex.** A sessão autenticada leu a pasta dedicada criada em sessão ChatGPT pelo supervisor. O conector encontrou as referências de 1, 10 e 100 MiB, e o executor materializou 1 e 10 MiB. No objeto de 100 MiB, a consulta binária emitiu uma referência em 8,763 s. O materializador recusou a transferência com teto explícito de 32 MiB. Falta SHA-256 local desse objeto. O perfil e os metadados consultados ficaram sem cota residual e sem os checksums SHA-256 e MD5 solicitados.

O teste de escrita do Codex publicou fixtures sintéticas de 1 e 10 MiB na pasta dedicada, releu os bytes com o conector e conferiu identidade exata com as fontes via `cmp`. Foram **22 MiB úteis dessas idas e voltas** e **11 MiB de entrada do supervisor**, totalizando **33 MiB úteis nas operações comprovadas**. Esse total contabiliza tamanhos lógicos e exclui metadados, retransmissões e tráfego interno do provedor.

| Fixture | Upload | Consulta do binário | Materialização | Resultado |
| --- | ---: | ---: | ---: | --- |
| Codex 1 MiB | 8,404 s | 2,473 s | 1,571 s | Idêntica à fonte |
| Codex 10 MiB | 10,088 s | 2,728 s | 2,650 s | Idêntica à fonte |
| Supervisor 10 MiB | — | 3,640 s | 2,919 s | Materializada |
| Supervisor 100 MiB | — | 8,763 s até a referência | Recusada | Sem bytes locais |

Os uploads do Codex correspondem a cerca de 0,12 e 0,99 MiB/s úteis nas duas operações. Somar consulta e materialização dá cerca de 0,25 e 1,86 MiB/s nas duas recuperações respectivas. São tempos isolados de chamada e materialização. Faltam séries, amostras grandes e evidência de vazão sustentada. A bancada P2 de 100 MiB ou mais fica bloqueada no caminho aferido, com teto de **32 MiB por arquivo**. O backend P3 fica condicionado à qualificação. A estrutura P4 foi criada vazia e permaneceu privada na releitura. Publicação científica, cota, retomada e restauração em ambiente novo continuam pendentes.

**Modo B · referência intermediada pelo ChatGPT.** A visibilidade entre sessões foi observada pelo Google Drive em comum. A recuperação independente pelo percurso de referência intermediada permanece sem prova. Para qualificá-la, o ambiente consumidor deve materializar uma referência oficialmente acessível, em sessão nova e sem cache anterior, e conferir tamanho e SHA-256 por recibo separado. Registrar validade, permissões e método em cada ambiente.

## Capacidade para retenção integral

O perfil já aprovado de armazenamento mantém os resultados em Zstd L1 e a identidade dos bytes restaurados. Preservar os brutos, manifestos, entradas materiais, software de auditoria, estatísticas, controles e divergências. P2-REGEN permanece um mecanismo complementar de auditoria e reconstrução. A seleção híbrida candidata não altera os gates da retenção atual. [Política de armazenamento](../docs/phase2/STORAGE.md) · [Orçamento REGEN](phase2-regen-budget.md)

| Componente | Baixo | Central | Alto |
| --- | ---: | ---: | ---: |
| Resultados das 9.600 execuções, Zstd L1 | 61,88 GB | 146,26 GB | 673,81 GB |
| Subtotal parcial com entradas, E, manifestos, índice e ferramentas | 63,84 GB | 148,42 GB | 676,88 GB |
| Fração da capacidade nominal de 5 TB | 1,28% | 2,97% | 13,54% |
| Unidade de 32 MiB, contagem ideal sem fronteiras de artefatos | 1.903 | 4.424 | 20.173 |

O subtotal exclui contingência D, controles dirigidos adicionais, réplicas, órfãos e overhead. As unidades de 32 MiB dão apenas escala aritmética do teto. Um upload e dois downloads por unidade corresponderiam a 5.709 / 13.272 / 60.519 operações ideais antes de metadados e retentativas. Artefatos completos acima do teto continuam inelegíveis no percurso testado. A contagem de chamadas do conector tem escopo próprio. [Orçamento P2-EFF](../benchmarks/eff_preflight/projected-envelope.json) · [Cenários de transferência](phase2-drive-preflight.md)

Para qualificar o uso durável, confirmar a cota residual da conta ou alocação, a reserva do projeto, o tamanho máximo, limites de requisições e transferência e o custo nulo no plano existente. Registrar a duração e o desempenho em volumes representativos e em sessão independente. O espaço local continua um limite separado. A inspeção inicial encontrou **1.644.089.344 bytes livres**, enquanto REGEN mediu **1.326.510.080 bytes** para seu maior staging histórico. A diferença de **317.579.264 bytes** antecede arquivos de certificação, buffers, retentativas e contingência de erro. O armazenamento remoto não aumenta o espaço local necessário para simulação, compressão ou reconstituir um artefato completo. [Staging REGEN](../benchmarks/regen/validation-results.json) · [Retomada](../docs/phase2/RESUME.md)

## Critérios de avanço

- Limitar a qualificação à pasta autorizada e usar somente dados públicos sintéticos nos primeiros testes de escrita. Validar o destino e preservar credenciais e chaves fora do Git, do Drive e dos logs.
- Associar bytes originais e ciphertext verificado a SHA-256, IDs retornados e índice de recuperação. Publicar o recibo final depois de confirmar todos os volumes. Na restauração, autenticar e revalidar bytes inclusive após interrupção. O planejamento depende também de controles para colisões, duplicidade e objetos incompletos.
- Demonstrar uma recuperação de outra sessão ou host independente sem usar a cópia original ou seu cache. Medir cota e tempo total, incluindo chamadas, controle de fluxo e verificação. Ensaio sintético pequeno valida uma função observada. O custo e a recuperação da campanha exigem volumes representativos e reuso observável após interrupção.
- Manter C07 e a Fase 2.6 bloqueados até comprovar persistência, integridade, recuperação, escopo, capacidade, contingência, auditoria e custo zero, além dos gates científicos. [Gate C01–C08](../docs/phase1/PHASE2_GATE.md)
