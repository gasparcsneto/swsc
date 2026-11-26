# P2-PREFLIGHT-V3 · Piloto local e orçamento provisório

O piloto integra as ferramentas de P2-EFF no mesmo overlay. A prova de recuperação em destino durável, o orçamento integral e o congelamento de C07 seguem pendentes. A política de retenção integral e o bloqueio de 2.6 permanecem vigentes. [Evidência do piloto](../evidence/phase2-eff-preflight.md) · [Destinos](phase2-durable.md)

## Medições do lote

| Controle técnico | Ofertas | Bruto (bytes) |
| --- | ---: | ---: |
| Baseline 8×8, M1, hotspot, carga 5/100, 128 bytes, up*/down*, semente 7 | 1.618 | 1.809.873 |
| Baseline 8×8, M3, hotspot, carga 25/100, 32 bytes, up*/down*, semente 15 | 8.284 | 5.458.740 |
| HSF V06, replay antes e após commit | 3 | 5.321 |
| HSF V06, congestão no retorno | 6 | 12.503 |

O ensaio levou **1,94 s**, com máximo de RSS dos filhos de **29.400 KiB**. O diretório ocupou 16.326.656 bytes alocados ao fim, com os índices original e recuperado, as entradas, os arquivos lossless e os brutos. Essa leitura final mede a ocupação retida. O maior staging histórico amostrado continua em 1.326.510.080 bytes para HSF 16×16. A margem de 4 GiB do exemplo do RESUME v2 continua no seu escopo. [Recibos e tempos](../benchmarks/eff_preflight/pilot-results.json) · [Staging REGEN](../benchmarks/regen/validation-results.json)

Cada bruto conferiu com o SHA de referência. O experimento enviou SIGTERM durante o segundo append, depois de inserir a primeira linha do lote e antes de ler a segunda. A auditoria com a âncora anterior verificou dois resultados. A retomada e a recuperação do índice em outro caminho reconstruíram o checkpoint de quatro resultados. A auditoria integral conferiu recibos, cadeia e artefatos no filesystem local. O lote usa controles curtos para provar integração, incluindo replay e resposta. A bancada de codec fornece âncoras maiores e diversidade adicional. [Bancada de codec](phase2-codec.md) · [Índice](../docs/phase2/EFF_INDEX.md)

## Sensibilidade de capacidade e tempo

A projeção mantém **9.600 execuções, 160 estratos, 30 sementes e 1.732.052.880 ofertas**. Para o núcleo, aplica mínimo, média e máximo da relação codec + Zstd / Zstd direto nos dois controles baseline integrais de 8×8 e 16×16 aos envelopes baixo, central e alto do preflight. Os controles curtos ampliam cobertura funcional e têm horizonte diferente. HSF e H-P1 ficaram fora desse quociente para o núcleo. A fração de 1/15 aproxima por bytes a escolha dos 640 traços. A massa efetiva depende do estrato e da semente. Os valores são cenários de sensibilidade em GB decimais. [Cálculo e dados](../benchmarks/eff_preflight/projected-envelope.json) · [Método](../benchmarks/eff_preflight/budget.py)

| Componente do núcleo | Baixo | Central | Alto |
| --- | ---: | ---: | ---: |
| Política integral, somente resultados principais com codec + Zstd | 19,20 GB | 47,92 GB | 232,44 GB |
| Proposta híbrida, 640 resultados, codec + Zstd | 1,28 GB | 3,19 GB | 15,50 GB |
| Entradas materiais v1 compactadas | 1,02 GB | 1,23 GB | 1,43 GB |
| Manifestos de execução brutos | 0,28 GB | 0,28 GB | 0,77 GB |
| Objetos científicos E brutos | 0,08 GB | 0,09 GB | 0,29 GB |
| Soma parcial híbrida, com índice, recibos e build Cargo | 2,69 GB | 4,82 GB | 18,02 GB |

O modelo de manifestos usa os baselines do lote e o maior manifesto baseline REGEN. O modelo E usa os dois baselines do lote e o prefixo H-P1. O índice de 23.482.368 bytes e os 7.715.593 bytes de recibos correspondem à bancada sintética. O executável piloto tem 1.483.736 bytes e as dependências Cargo verificadas totalizam 2.047.147 bytes. A árvore pré-instalada de toolchain ocupa 545.418.894 bytes aparentes. Sua cópia separada e as bibliotecas nativas ficam fora da soma apresentada. [Índice](../evidence/phase2-eff-index.md) · [Build](../evidence/phase2-build.md) · [Estatística](../evidence/phase2-scientific-statistics.md)

Ainda faltam o acervo dirigido e auxiliar, evidências D, metadados de entradas, cópias, revisão independente, transferências e staging concorrente e órfão. A taxa de anomalias e seu volume permanecem desconhecidos. A reserva precisa cobrir um resultado divergente e seu diagnóstico além do staging simultâneo. O espaço livre na leitura do orçamento foi **1,82 GB**, frente aos **7,49 GB** históricos. Até a soma parcial baixa excede a capacidade livre desta sessão. [Destinos](phase2-durable.md) · [Impedimentos](../BLOCKERS.md)

O subtotal sequencial para simular, codificar e decodificar com SHA é **2,82 / 6,95 / 34,48 horas**. Geração de entradas, objetos E, transferência, recuperação em nova sessão, reexecução e contingência ficam fora desses valores. A projeção REGEN de uma reconstrução auditada dos brutos do núcleo é **17,35 / 42,73 / 201,44 horas** em separado. A bancada INDEX mediu append de 3,60 s para os 9.600 recibos sintéticos. A verificação de artefatos reais depende dos bytes, do destino e da frequência de auditoria. [Orçamento REGEN](phase2-regen-budget.md) · [Bancada INDEX](../evidence/phase2-eff-index-batch8.json)

## Dez critérios de liberação

| Critério | Evidência disponível e requisito pendente |
| --- | --- |
| 1. Política formalmente aceita | A proposta segue sujeita a ratificação por SHA. Vigora retenção integral. |
| 2. Armazenamento durável | Recuperação local passou. Cota, restauração de acervo e segunda VM seguem pendentes. |
| 3. Orçamento integral | Existem bandas parciais e staging local. Classe D, acervo completo, réplicas e transferências precisam de orçamento. |
| 4. Reconstrução verificável | Seis controles REGEN e 16 traços do codec passaram. Recuperação fora do host continua pendente. |
| 5. Indexação incremental | 9.600 recibos sintéticos e lote local passaram. Adaptador de produção, âncora externa e auditoria no destino estão pendentes. |
| 6. Estatística equivalente | Histogramas e bootstrap foram comparados com oráculos. A orquestração completa por condição e C07 continuam pendentes. |
| 7. Ferramentas e dependências | Dois builds offline em raízes distintas da mesma VM coincidiram. Recuperação do perfil nativo em outro ambiente continua pendente. |
| 8. Auditoria end-to-end | Lote local passou execução, publicação, interrupção, retomada e auditoria. Faltam destino durável, escala e sessão independente. |
| 9. C07 congelado | Universo e seletor candidato preservados. Entradas materiais, hashes, envelope de análise e ratificação seguem pendentes. |
| 10. Zero Additional Cost | O piloto usou recursos existentes. A prova de custo do ciclo durável completo segue pendente. |

B-REGEN-DURABLE, B-REGEN-POLICY, B-P2-6-CAP e B-CI01 permanecem abertos. A campanha 2.6 segue suspensa. [Estado](../PROJECT_STATE.json) · [Fila](../TASK_QUEUE.json)
