# P2-REGEN · Evidência técnica e gate científico

Base do trabalho `129a443f5a187552cb1b2405a9fa15253dab8e81`. Conferência dos PRs #24–#31 e da Issue #15 antes do incremento; o preflight vigente registra 9.600 execuções principais, 30 sementes e 1.732.052.880 ofertas. A arquitetura de retenção técnica separa o manifesto fixado, entradas materiais, binário ou reconstrução exata, evidência bruta normativa, observáveis científicos e diagnóstico de divergências. [Preflight](../reports/phase2-preflight.md) · [Issue #15](https://github.com/gasparcsneto/swsc/issues/15)

## Protocolo do piloto

Os quatro controles CAP-06 reutilizam cenário, mapa, semente e gerador originais. Os controles HSF usam o envelope de segurança publicado. Os dois traços de carga têm respostas desabilitadas e não contêm ofertas de replay. A fixture HSF dirigida da suíte cobre respostas. Os ensaios de replay, reset e autorização no efeito dos incrementos 2.4 e 2.5 mantêm sua evidência própria. A prova gera novamente os traços de entrada e verifica seus hashes, depois compara as referências integrais com execuções completas em processos novos. As cópias baseline disponíveis vêm da reprodução CAP-06, conferida byte a byte com o SHA-256 bruto histórico publicado. As referências HSF são as cópias locais preservadas dos ensaios publicados. Verifica SHA-256 do arquivo inteiro e dos subconjuntos de registros, igualdade dos observáveis e `cmp` direto. Eventos, controles, IDs, efeitos, estados terminais, respostas, confirmações e censura usam os contratos v1 e v2. As cópias de referência foram preservadas. [Reprodução](../benchmarks/regen/README.md) · [Contratos](../docs/phase2/REGEN.md)

Os dois binários foram compilados de novo em árvores e targets separados, reutilizando o cache de dependências padrão. Os hashes coincidiram com os dos binários de referência. As fontes Rust e manifests de build foram conferidos contra os blobs das revisões publicadas. O caso CAP-06 contém no cabeçalho o identificador histórico `dcb5d2f6934bca134f24075912d053443360edba`, que não foi recuperável como commit Git pelo conector. A árvore que reproduziu o CAP-06 vem de `7cc3216577f02bb0f730094691a900b7a2bfcbb2`. O digest do executável baseline se refere ao binário preservado usado no piloto e à compilação que o reproduziu, pois o registro CAP-06 histórico não fixava aquele digest. No HSF, o commit da fonte e o identificador de cabeçalho são `e1b33e333691e0c06fbe736e64b64512124dbeed`, e o SHA do binário coincide com o índice histórico. [Árvores](../benchmarks/regen/source-anchors.json) · [CAP-06](cap-06.md) · [HSF](../benchmarks/hsf_cap/records/results.json)

## Resultados medidos

| Caso | Ofertas | Eventos | NDJSON (bytes) | Captura (s) | Reconstrução (s) | Pico RSS na reconstrução (KiB) | Staging observado (bytes) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CAP-06 H-P1 prefixo | 65.536 | 876.772 | 134.516.852 | 7,71 | 8,90 | 29.344 | sem amostra |
| CAP-06 H-P1 disperso | 70.156 | 934.535 | 143.511.625 | 8,50 | 9,56 | 29.344 | 145.092.608 |
| CAP-06 baseline 8×8 | 175.483 | 1.304.690 | 204.243.404 | 12,24 | 13,03 | 29.276 | 205.721.600 |
| CAP-06 baseline 16×16 | 703.522 | 3.812.864 | 621.708.059 | 39,40 | 42,82 | 29.344 | 623.292.416 |
| HSF H-S2 8×8 semente 29 | 175.483 | 2.352.624 | 384.978.141 | 43,64 | 42,54 | 29.340 | 386.826.240 |
| HSF 16×16 exploratório semente 29 | 703.522 | 8.149.406 | 1.324.289.520 | 132,77 | 143,54 | 29.212 | 1.326.510.080 |

Os seis casos totalizaram **1.893.702 ofertas**. Todos tiveram igualdade de SHA-256, observáveis e comparação integral por bytes. A amostragem de staging coletou a cada 0,2 s blocos alocados nos diretórios privados, com possibilidade de picos curtos entre amostras. RSS e tempo cobrem o processo de reconstrução, incluindo a releitura Python e o simulador filho, com dependências já disponíveis. A coleta de staging começou após o prefixo de 65.536 ofertas. Os tempos refletem este ambiente e podem incluir disputa por CPU e disco. [Registros brutos das medições e hashes](../benchmarks/regen/validation-results.json) · [Manifestos](../benchmarks/regen/manifests)

Recriamos os seis insumos e dois recibos de fonte em outro diretório sem consultar os resultados de referência. Um build offline iniciado pela CLI recompilou o prefixo baseline de 65.536 ofertas e regenerou os mesmos bytes. Conferimos 21 arquivos de dependências contra Cargo.lock em um segundo CARGO_HOME. O caminho diferente alterou o SHA dos binários e a CLI recusou o executável incompatível. O teste verificado usou Linux x86_64, Rust e Cargo 1.85.1. A equivalência em outra arquitetura ou versão do compilador permanece sem verificação.

Os 16 testes de regeneração incluíram baseline e HSF Rust em release, adulteração de manifesto e recibo, fonte suja com digest atualizado, divergência autenticada com quarentena, semente/lockfile/versão incoerentes, traço corrompido, executável incompatível, colisão de armazenamento, interrupção e retomada. Em um ensaio Linux adicional, uma limitação real de 3 MiB por arquivo interrompeu o simulador e a ferramenta recusou publicar o resultado. As fixtures de processo induziram timeout e falha parcial. Esses testes preservaram as referências locais. [Suíte](../tests/regen_test.py) · [Parecer técnico](../reviews/phase2-regen-tools.md)

## Critérios para liberar B-P2-6-CAP

| Critério | Estado e evidência |
| --- | --- |
| 1. Execução dentro dos limites disponíveis | Seis controles dentro do ambiente medido. Capacidade end-to-end da campanha completa segue sem demonstração. |
| 2. Retenção suficiente e durável | Aberto. A projeção central só para os 640 brutos normativos da proposta excede o espaço livre do preflight. Entradas materiais, classes A/D/E, staging e recuperação têm custos adicionais. Não foi identificado destino durável comprovado a custo zero. |
| 3. Reconstrução determinística validada | Passou para os seis controles usando versões e pin de executável fixados. Outra ABI, perda do ambiente e variação em versões de ferramentas continuam fora da evidência. |
| 4. Evidências obrigatórias preservadas | Originais dos controles preservados. Recuperação dos artefatos da campanha em destino durável continua pendente. |
| 5. Protocolo revisado formalmente aceito | Pendente. ADR e proposta foram revisados tecnicamente por IA. Alteração de retenção requer decisão científica explícita do proprietário vinculada ao SHA. |
| 6. Campanha interrompível e retomável | Publicação, falhas e retomada de uma execução verificados. Ainda falta observar recuperação em nova sessão e demonstrar auditoria incremental e recuperação do destino durável no plano híbrido integral. |
| 7. Zero Additional Cost | Nenhuma despesa adicional para piloto, compilação ou análise. A suficiência operacional permanente com essa política permanece sem demonstração. |
| 8. Auditoria viável | Auditoria integral demonstrada por caso. O plano completo ainda precisa de orçamento executável, evidências de recuperação e tratamento de diagnósticos parciais. |
| 9. Plano C07 congelado antes da coleta | Pendente. Universo, sementes e seletor candidato estão documentados. Faltam a aceitação científica, o plano completo com hashes e acesso verificado e a validação de todas as dependências, classes e regras de retenção no destino. |

B-P2-6-CAP permanece aberto e nenhuma coleta da Fase 2.6 foi iniciada. Continuam aplicáveis a retenção integral e o gate de entrada atuais. Os casos da verificação 2.5 conservam suas evidências; o piloto REGEN reproduz o mesmo modelo com insumos pinados. B-CI01 permanece aberto, com gate de software executado localmente no SHA de cada PR elegível. [Orçamento](../reports/phase2-regen-budget.md) · [Impedimentos](../BLOCKERS.md) · [Auditoria C01–C08](../reviews/phase2-regen-tools.md)
