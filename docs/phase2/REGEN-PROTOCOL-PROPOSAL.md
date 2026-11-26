# Proposta de revisão científica · Retenção por reconstrução na Fase 2

**Estado:** proposta ainda sem aceite científico. Aplica-se prospectivamente a uma eventual campanha com plano congelado. A precedência continua com o protocolo vigente e o ADR de retenção integral. O gate 2.6 e os bloqueios atuais permanecem em vigor. [Protocolo vigente](../phase1/PROTOCOL.md) · [ADR vigente](STORAGE.md) · [ADR candidato](REGEN-ADR.md)

## Escopo normativo

A cláusula candidata altera a representação retida de uma classe estrita de resultados brutos. Conserva as 9.600 execuções principais, as 30 sementes, mapas, geometrias, geradores e cargas, os tamanhos de pacote, o pareamento entre rotas, as janelas, a drenagem, os denominadores, a regra de percentis e bootstrap e os critérios de refutação e inconclusão. As comparações completas de 2.5 e os requisitos C01–C08 continuam aplicáveis. A amostragem proposta seleciona evidências brutas para auditoria. Os resultados estatísticos usam a população pré-registrada completa. [Pré-registro existente](../phase1/PROTOCOL.md#7-campanhas-pré-fixadas) · [Gate de entrada](../phase1/PHASE2_GATE.md)

Reter permanentemente na classe A todos os brutos dirigidos e controles normativos, casos HSF e de memória/resposta, todas as saídas selecionadas para comparação independente, ensaios auxiliares da campanha fora da matriz principal e os brutos da seleção abaixo. A, D e E permanecem obrigatórias também quando houver sobreposição com classe B. Uma matriz congelada incompleta é insuficiente para coleta ou para construir um subconjunto substituto.

## Seleção estratificada pré-fixada de auditoria

**Unidade:** par de execuções da campanha principal com a mesma tupla `(N, mapa, padrão, carga_numerador, bytes_totais, semente)` e as duas rotas. Estratificar por `(N, mapa, padrão, carga_numerador, bytes_totais)`. Cada um dos 160 estratos possui 30 pares de sementes. A retenção mandatória seleciona dois pares de sementes por estrato, totalizando **640 brutos** na campanha principal completa antes das inclusões obrigatórias A e D. Não há troca de semente para compensar casos perdidos.

**Regra candidata v1:** para cada estrato, use os valores de N em `8,16`, mapas `M0..M4`, padrões `uniform,hotspot`, numeradores `1,5,10,25` com denominador 100 e tamanhos `32,128`. Para cada semente inteira `0..29`, como ASCII decimal sem zeros iniciais, calcule:

```text
SHA256("SWSC-P2-REGEN-v1|129a443f5a187552cb1b2405a9fa15253dab8e81|"
       + N + "|" + mapa + "|" + padrão + "|" + carga_numerador + "|"
       + bytes_totais + "|" + semente)
```

A concatenação é ASCII literal em uma única sequência, sem aspas, espaços ou LF. Ordene os 30 digests pelos 32 bytes em ordem lexicográfica crescente, desempate por semente crescente, e selecione as sementes das duas menores chaves. Para cada semente selecionada, preserve ambos os brutos, XY e up*/down*. A seleção depende apenas dos fatores fixados e da semente de auditoria publicada nesta proposta. Não consulta tamanho de saída, latência, sucesso, completude ou resultados. A ordem da lista de entradas e a infraestrutura de execução são irrelevantes para a seleção. O hashing serve como ordenação determinística anterior à coleta e não estima uma distribuição experimental. Na conferência da regra em toda a matriz, `(8,M0,uniform,1,32)` selecionou, em ordem de digest, `17,8`. `(16,M4,hotspot,25,128)` selecionou `9,12`. São vetores do seletor e ainda não constituem um manifesto C07.

O Verification Engineer deve gerar e congelar o manifesto de seleção com o valor de todos os fatores, semente, digest de seleção e IDs de cada par. O manifesto liga essa lista à matriz completa, ao SHA da regra e ao plano C07. Uma execução integrante da amostra permanece obrigatória quando tiver recusa, censura, ausência de entrega ou falha. Nenhuma dessas ocorrências permite substituição. Casos adicionais de A ou D são acumulados de modo auditável, sem recalcular a amostra primária.

## Evidência de cada execução

- Todos os resultados têm o mesmo processamento e as mesmas checagens anteriores à classificação A–E. Reter metadados permanentes, proveniência, contadores e resultados científicos completos mesmo para resultados candidatos B. Reter traços materiais de entrada, políticas, mapas e utilitários necessários em representações íntegras e verificadas. Reutilização de um objeto idêntico por digest exige verificar integridade e capacidade de recuperar seu conteúdo.
- Para cada bruto candidato B, registrar primeiro tamanho e SHA-256 imutáveis do resultado emitido, digest de eventos na ordem normativa, digest dos registros finais com identificador, na ordem publicada e no esquema fixado, contadores e métricas reproduzíveis. Comparar uma reconstrução efetiva, em staging isolado e sem usar o bruto como entrada, com o resultado original e suas referências. A evidência deve mostrar igualdade byte a byte, contabilidade, horizonte, motivos e censura. A versão do normalizador é parte do manifesto. Registre também diferença de metadados quando ela for suficiente para mudar bytes.
- Classificar como D qualquer discordância, corrupção, alteração de entrada, perda de acesso a toolchain, binário ou artefato, violação de conservação, resultado inconsistente com o protocolo ou diagnóstico único negativo. Os casos marcados D ficam retidos com as entradas e saídas disponíveis. Os observáveis científicos nulos, negativos, inconclusivos e censurados ficam em E e seguem as regras originais de inferência. Ausência de dados é registrada sem reposição de semente ou alteração de denominador.
- Em divergência, parar o avanço do caso; guardar bruto e reconstrução, se disponíveis; anotar primeiro offset ou evento, ciclo e ID verificáveis e isolar mudança de ambiente, entrada, codificação ou modelo. Se o bruto estiver indisponível, preservar candidato e digest esperado, limitar o diagnóstico ao que os registros permitem e marcar a cadeia como não reproduzida. Após corrigir, repetir o caso e as regressões afetadas. Mudanças em código ou configuração que alterem bytes requerem novo identificador e registro do desvio, sem recalcular o resultado histórico como se fosse a mesma execução. [Fluxo de recuperação](REGEN-ADR.md#identidade-e-recuperação)

## Gate C07 e decisão de adoção

| Evidência exigida antes da coleta | Verificação objetiva |
| --- | --- |
| Protocolo revisado e aprovado | Registrar protocolo, ADR, regra de seleção, escopo A–E, parecer técnico separado da autoria e aceite explícito do proprietário por SHA. Distinguir revisão técnica por IA de revisão humana conforme a governança. A autorização de entrada na Fase 2 e o merge técnico do piloto não aprovam este protocolo. |
| Plano completo e manifesto prévio | Fixar as variantes principal e auxiliares, IDs, estratos, pares, 30 sementes, entradas concretas com hashes e acesso verificado, separação de regulares e dirigidas, versões de ferramentas, modelos, binários, esquema e comandos. Verificar 9.600 IDs únicos da matriz principal e suas multiplicidades, 160 estratos completos de 30 sementes e seleção determinística de 640 brutos antes de aplicar A/D adicionais. |
| Auditoria de reconstrução | Executar os casos técnicos fixados, confronto de tamanho/hashes e observáveis, repetição determinística, falha controlada, preservação do original/diagnóstico e recuperação de dependências em ambiente separado. Registrar recursos consumidos, resultados e limitações. Os traços de prova existentes não substituem a campanha nem os 30 pares por condição. |
| Capacidade durável e reprodutível | Demonstrar orçamento de retenção para classes permanentes, entradas e ferramentas, reconstruções completas, staging, spools, contingência e revalidação em lotes. Incluir evidência de restauração, acesso no período do estudo, custos end-to-end de revisão independente e testes sob Zero Additional Cost. Escolher destino e autorização de acesso antes de criar evidência nova dependente dele. |
| Autorização da coleta | Registrar revisão e decisão no estado e na fila. Se qualquer condição faltar, manter B-P2-6-CAP e a campanha bloqueados. A capacidade e a política de retenção precedem a entrada em 2.6. |

A decisão do proprietário deve dizer qual revisão aceita, quais artefatos a política abrangerá, como a pressão de capacidade e divergências serão tratadas e quais ações de retenção terão autorização. Até lá, manter a retenção corrente e a evidência existente sob os registros aprovados. A proposta não materializa o plano científico do C07 nem concede autorização para descartar saídas. [Governança](../../GOVERNANCE.md) · [Estado e impedimentos](../../PROJECT_STATE.json) · [Preflight](../../reports/phase2-preflight.md)
