# SWSC Research First — proposta de arquitetura

**Proponho adotar a Research Edition como caminho principal da pesquisa e preservar a Hardened Edition como linha experimental de infraestrutura.** A Research Edition usa o simulador atual, um executor local por vez, arquivos Zstandard sem perdas, manifestos SHA-256 e o índice SQLite existente. Os dois perfis compartilham protocolo, código científico, insumos, oráculos e critérios de aceitação. Podem coexistir no mesmo repositório. A proposta não cria uma segunda implementação, um serviço ou uma dependência. C07 aguarda ativação formal e a Fase 2.6 segue bloqueada. [Arquitetura vigente](../ARCHITECTURE.md) · [Governança](../GOVERNANCE.md) · [Matriz de liberação](../docs/phase2/PHASE26-UNLOCK.md)

O inventário usa a `main` confirmada no GitHub em `e8df86d0eae0312dd7946bdc6bca86b0043c96d8`, que inclui o motor experimental do PR #80. As medições abaixo vêm de recibos integrados. A proposta está em branch local separada e não foi submetida ao GitHub. [Revisão de referência](https://github.com/gasparcsneto/swsc/commit/e8df86d0eae0312dd7946bdc6bca86b0043c96d8) · [PR #80](https://github.com/gasparcsneto/swsc/pull/80)

## Auditoria de complexidade

| Componente | Research Edition | Hardened Edition |
| --- | --- | --- |
| Simulador, entradas, referência independente e análise | Reutilizar integralmente. Fixar versão, insumos, parâmetros, sementes, denominadores e oráculos. | Mesma base científica. |
| Execução e retomada | Processo em primeiro plano, um escritor e lotes pequenos. Checkpoint por execução completa. Retomada pela mesma ordem e pelo mesmo plano. | Preservar pilotos de matriz e particionamento. Distribuição ponderada, workers, filas e leases ficam para quando o ganho puder ser medido. |
| Identidade, entrega e recuperação | Identidade por plano e execução. Publicar depois de validar. Recibos e âncora independente sustentam auditoria e reconstrução do SQLite. | Preservar experimentos de recibos distribuídos e recuperação em outro runner. Adiar automação de coordenação, atestação distribuída, testemunhas e rotação de diário operacional. |
| Armazenamento | Arquivar cada resultado integral em Zstandard. Índice derivado e raiz local persistente. Capacidade, recuperação independente e autorização são gates de coleta. | Preservar SCES v1, Container Layer e SWSCST01. Deduplicação entre contêineres e reconciliação especializada permanecem experimentais. |
| Confidencialidade e transporte | Aplicar a classificação abaixo. Começar com fixtures sintéticas já públicas ou autorizadas. Rota remota só depois de autorização específica. | Preservar os procedimentos de chaves por época, catálogos privados e custódia SCES. Nenhuma nova camada de segurança integra esta proposta. |
| Operação e CI | Testes oficiais no SHA exato em runner padrão gratuito. Execução local dentro do envelope qualificado. | Preservar provas anteriores. Serviços persistentes, publicação automática e campanha em infraestrutura de CI ficam fora do escopo. |

O paralelismo reduz tempo de simulação quando CPU é o gargalo. A evidência atual indica que disco, retenção, validação e recuperação podem dominar o prazo. Uma fila distribuída tampouco cria capacidade física ou resolve a autorização de um destino. O ponto de partida com um escritor evita duplicar estados entre coordenador, trabalhador, coletor e armazenamento. [Piloto distribuído](distributed-execution-feasibility.md) · [Caminho crítico anterior](phase26-critical-path.md) · [Motor experimental](sces-storage-engine-remediation.md)

## Fluxo científico e inventário reutilizável

```text
Plano v2 e insumos com pins externos
  → CLI Rust e verificação semântica do resultado integral
  → arquivo Zstandard verificado e checkpoint por execução
  → recibo canônico e transação P2-INDEX
  → checkpoint externo ao índice, auditoria e recuperação independente
```

| Componente integrado | Uso na Research Edition |
| --- | --- |
| CLI Rust `stream` e `hsf-stream`, `tools/scientific_build.py` e `ci/c07-controls.sh` | Executar o simulador e verificar os pins. Reutilizar a reprodução pública em Linux e os recibos de build e de insumos existentes. |
| `tools/campaign.py` e plano v2 | Conferir identidade de binário, entradas e sementes, validar o NDJSON, publicar o checkpoint e revalidar antes de descartar a cópia bruta de trabalho. Em interrupção, reexecutar somente o caso incompleto após conferir o estado publicado. |
| `tools/archive_result.py` | Usar `archive`, `verify` e `restore` para publicar, verificar e reconstruir os bytes integrais. O conteúdo pode ser compartilhado pelo SHA quando os bytes são idênticos. Cada execução conserva seu próprio manifesto, posição e recibo. |
| `tools/evidence_index.py` | Usar `init`, `append`, `audit` e `recover`. O SQLite é reconstruível a partir do plano, recibos, artefatos e checkpoint externo. Só avançar o prefixo para casos validados. |
| Oráculo diferencial e `tools/scientific_statistics.py` | Preservar comparação de referência, análise pareada, censura, contagens e negativos. Selecionar o verificador pelo protocolo congelado. |
| `tools/regen.py` e ferramentas SCES | Preservar para acervo histórico e rotas que precisem deles. Executar REGEN congelado em Linux quando um procedimento aplicável e autorizado exigir. |
| `tools/sces_storage.py` e sondas APFS | Reutilizar como evidência técnica. O contêiner SWSCST01 e a publicação exclusiva nativa permanecem fora do fluxo mínimo. |

O produtor verifica o resultado científico. O arquivo comprova a reconstrução exata dos bytes. P2-INDEX verifica a identidade e os artefatos declarados no recibo. O contrato ainda deixa em aberto o vínculo operacional do produtor com a emissão do recibo. Demonstrar primeiro um fluxo local simples com as CLIs existentes e os exemplos sintéticos. Só considerar uma ligação pequena e revisada se o ensaio mostrar que os passos existentes não bastam para manter o fluxo idempotente. [Retomada v2](../docs/phase2/RESUME.md) · [Arquivo](../tools/archive_result.py) · [P2-INDEX](../docs/phase2/EFF_INDEX.md) · [Exemplo de recibo](../benchmarks/c07/unlock_receipt_drill.py) · [Análise estatística](../tools/scientific_statistics.py)

Depois de cada lote, conservar o digest do checkpoint em local autorizado e independente da origem. Guardar o digest público de um piloto no registro revisado quando sua classificação permitir. Em caso de falha entre o commit SQLite e a guarda da âncora, reconstruir o prefixo do último checkpoint autorizado em arquivo novo e reconciliar o lote a partir dos artefatos preservados. Bloquear a promoção de resultados se o manifesto, a âncora ou a continuidade estiverem ausentes ou divergentes. SHA-256 comprova igualdade com um digest confiável. A origem e a atualidade do digest dependem de seu registro independente e da autoridade do operador. [Contrato do índice](../docs/phase2/EFF_INDEX.md)

## Matriz de requisitos da Research Edition

| Requisito | Critério de aceitação que permanece |
| --- | --- |
| C01 · Ordem de eventos | Ordem, desempates e resultados dirigidos iguais ao contrato e à referência. |
| C02 · Dependências e progresso | Preservar dependências, hipóteses, escopo de progresso e contraexemplos dos modelos aceitos. |
| C03 · Replay, época e reset | Preservar transições, casos negativos e oráculos HSF, independentemente do desenho do executor. |
| C04 · Efeito, resposta e conhecimento | Contabilizar separadamente os efeitos, a entrega e a observação. |
| C05 · Identidade confiável de ingresso | Preservar identidade, proveniência e negativos do HSF. Duke OS permanece somente leitura. |
| C06 · Referência independente | Manter o modelo de referência e as evidências dos 177 casos dirigidos e 20 traços integrais. Exigir o gate aplicável na revisão candidata. |
| C07 · Reprodutibilidade | Preservar o binário selecionado, plano e pins. Demonstrar recuperação dos insumos e ferramentas e a ligação produtor, bruto, recibo e checkpoint no ambiente qualificado. Ativação formal no SHA exato. |
| C08 · Limites e contabilidade | Demonstrar staging, retomada, limites e contabilização de ofertas, recusas, censura, erros e desvios num lote representativo. Preservar as evidências modulares existentes. |
| Retenção, integridade e custo | Conservar integralmente as 9.600 execuções principais, insumos, auxiliares e evidências exigidos pelo plano. Comprovar espaço, proteção aplicável e restauração em outra instância autorizada, sem origem, cache ou SQLite original. Registrar custo incremental zero. |

O plano selecionado conserva 160 estratos, 30 sementes e dois braços, com 1.732.052.880 ofertas primárias. A enumeração inclui 11.070 casos, 1.110 grupos de traço, 390 H-P1 e 120 vínculos H-S2. O método de análise, as regras de censura e os denominadores permanecem congelados. Os 177 dirigidos de verificação continuam identificados separadamente. [Congelamento C07](../docs/phase2/C07-FREEZE.md) · [Matriz de liberação](../docs/phase2/PHASE26-UNLOCK.md)

### Classificação e criptografia

| Classe | Proteção aplicável |
| --- | --- |
| Fixture sintética já pública ou explicitamente liberada | Para bancada local, Zstandard, SHA-256 e manifesto bastam para integridade e reprodução. Criptografia SCES só quando o teste se propuser a verificar SCES. Manter proteções do sistema e da conta. |
| Resultado científico inédito | Classificar antes da geração persistente. Enquanto a classificação não estiver aprovada, manter acesso restrito e evitar publicação e coleta fora do escopo autorizado. Um resultado explicitamente liberado como público pode usar o formato local simples após aprovação formal. |
| Catálogo, insumo, evidência ou resultado privado ou sensível | Manter permissões privadas e o mecanismo de proteção aprovado. Para SCES, preservar criptografia autenticada, chaves recuperáveis fora do acervo, metadados restritos e releitura autenticada. |
| Chaves, credenciais e referências privadas de acesso | Fora de arquivos científicos públicos, commits e logs. Manter controles existentes de custódia, conta e sistema. |

Criptografia específica de cada resultado público é adiável. Confidencialidade de dados privados, disponibilidade e prova de origem continuam requisitos quando aplicáveis. O ambiente Monterey segue restrito à bancada. A classificação não substitui as autorizações das plataformas. [Contrato SCES](../docs/phase2/SCES.md) · [Modelo de ameaças](../THREAT_MODEL.md) · [Custódia histórica](../evidence/2026-12-03-sces-custody-recovery.md)

### Impedimentos por perfil e rota

| Gate | Aplicabilidade proposta e estado vigente |
| --- | --- |
| B-C07-ENTRIES, B-P2-6-CAP e B-REGEN-DURABLE | Comuns aos dois perfis. Abertos. Precisam de vínculo C07, capacidade integral comprovada e recuperação independente. |
| B-SCES-RECOVERY | Aberto para o acervo histórico e qualquer coleta dependente de SCES. A Research Edition continua exigindo recuperação independente. Uma rota aprovada futura precisa mapear formalmente a exigência na matriz. |
| B-SCES-REVIEW e B-SCES-QUOTA | Abertos para a rota nativa e relevantes para qualquer perfil que a selecione. Diagnósticos limitados não liberam produção. Qualquer outro destino precisa de admissibilidade, limites e prova próprios, sem contornar a recusa. |
| B-DRIVE-AUTH | Aberto para contingência OAuth/Rclone/Pi. Condicional à seleção da rota e ao esclarecimento sobre o corpus. |
| B-REGEN-POLICY | Condicional à proposta híbrida, fora do plano de retenção integral. O estado vigente permanece. |
| B-CI01 e B-SCES-UPLOAD | B-CI01 encerrado no escopo do runner padrão público, com checks obrigatórios por SHA. B-SCES-UPLOAD encerrado apenas para o incidente de 500 MiB. |
| B01, B02, B03 e B-GOV-015 | Decisões históricas preservadas. |

A matriz operacional vigente inclui dependências de SCES por meio da fila de liberação. Associar um gate a um perfil ou rota nesta proposta não altera a fila. Se o proprietário aprovar outra arquitetura, a revisão formal deve identificar a evidência equivalente e conservar os casos históricos abertos nos escopos correspondentes. [Impedimentos](../BLOCKERS.md) · [Fila](../TASK_QUEUE.json) · [Matriz vigente](../docs/phase2/PHASE26-UNLOCK.md)

## Plano para o MacBook Intel

1. **Aferir o ambiente já instalado.** O inventário registra MacBook Air 2017, Intel i5-5350U com dois núcleos e quatro threads, 8 GB RAM, SSD nominal de 960 GB, APFS e Monterey 12.7.6. Registrar o SHA da árvore, `sw_vers`, `uname -m`, `df -k .`, versões de Cargo/Rust, Python/SQLite e Zstandard no ambiente existente. Manter SIP, firewall e as restrições do sistema. FileVault foi informado pelo titular, com consulta inconclusiva no sandbox. Usar raiz privada dedicada em APFS e `umask 077`, fora do acervo original e de pastas sincronizadas. [Inventário e procedência](edge-node-macos.md) · [Remediação](edge-node-macos-remediation.md)
2. **Usar a bancada nativa para decisões locais.** Reutilizar o build Mach-O, as fixtures e medições aprovadas. Se faltar uma medição que mude a decisão, usar um lote sintético pequeno e serial, com um escritor, `--batch-size 1`, espaço de staging acima de 100 GiB de reserva e limite definido a partir dos insumos da fixture. Medir tempo de parede, CPU, RSS, swap, bytes alocados e taxa de leitura verificada. Se o saldo ou a integridade se tornar incerto, parar e reconciliar antes da próxima escrita. Para interrupção, usar uma fronteira controlada, preservar o staging e verificar o checkpoint anterior antes da retomada. A fronteira do `campaign.py` é uma execução completa. [Bancada nativa](edge-node-macos-remediation.md) · [Reserva e escrita APFS](sces-storage-engine-remediation.md) · [Retomada](../docs/phase2/RESUME.md)
3. **Usar o ambiente Linux x86-64 já autorizado, se houver um elegível para coleta.** O C07 selecionado é um ELF Linux x86-64 de 1.483.736 bytes com SHA-256 `38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8`. O SHA-256 do plano é `91bbb10c9873cea6b24acf3765afe98231de96ef96f96980ab15cb41ce917b6a`. O Mach-O nativo não tem essa identidade. Um futuro alvo Darwin exigiria proposta pré-registrada, equivalência científica, novo aceite formal C07 e preservação de todos os pins históricos. Nenhum executor de campanha já qualificado foi identificado no equipamento disponível. O protótipo APFS de publicação exclusiva e os resultados REGEN com wrapper são provas de bancada. [Manifesto C07](../benchmarks/c07/binary-candidate/manifest.json) · [Build](../tools/scientific_build.py) · [REGEN e APFS](edge-node-macos-remediation.md)
4. **Comprovar a recuperação em segunda instância autorizada.** Entregar apenas o material permitido no escopo do ensaio e reconstruir índice, recibos e arquivos na ausência do produtor. Conferir SHA e tamanho do bruto restaurado, validar a enumeração e exigir o mesmo checkpoint. Rejeitar corrupções, lacunas e recibos trocados. O CI público padrão pode verificar fixtures e build público, dentro da autorização atual de desenvolvimento. Uma cópia noutra pasta do Mac serve para ensaiar o método local. A recuperação operacional exige a segunda instância prevista no gate. [Build oficial C07](https://github.com/gasparcsneto/swsc/actions/runs/47032654270) · [Piloto em runners separados](https://github.com/gasparcsneto/swsc/actions/runs/47123464756) · [Matriz de liberação](../docs/phase2/PHASE26-UNLOCK.md)

O proprietário pode continuar usando o Mac para desenvolvimento, análise de evidência pública e bancada. A proposta mantém o iPhone já qualificado sem novo teste, instalação ou operação, salvo se uma rota de custódia formalmente selecionada exigir acesso privado do titular. [Qualificação iPhone](../evidence/2026-12-03-sces-custody-recovery.md)

## Dimensionamento e margens

GB e TB abaixo são decimais. GiB e MiB são binários. O orçamento de disco deve incluir bytes alocados, metadados, staging, maior restauração em paralelo com o acervo retido, crescimento do banco e seus temporários, arquivos do sistema e a reserva livre. O dimensionamento por classe deve incluir resultados principais, entradas, auxiliares, negativos, recibos e contingência. [Preflight](phase2-sces-preflight.md) · [Staging](../evidence/phase26-staging.md)

| Métrica | Referência e interpretação |
| --- | --- |
| 9.600 brutos primários, NDJSON | **0,979 / 2,316 / 10,528 TB** nas bandas baixa, central e alta. Estimativas históricas por amostra. |
| Primários integrais em Zstandard L1 | **61,880 / 146,258 / 673,809 GB**. Com entradas e alguns auxiliares, subtotal parcial de **63,84 / 148,42 / 676,88 GB**. |
| Orçamento SCES integral de estresse | **2,259 / 2,343 / 2,871 TB**. Referência provisória, incluindo hipóteses de auxiliares e contingências do cenário. O volume final da Research Edition depende de medições. |
| APFS observado após reserva | **331,41 GiB livres** registrados, dos quais **231,41 GiB (248,48 GB)** acima da reserva de 100 GiB e antes do staging novo. O saldo supera as estimativas baixa e central dos primários. Corresponde a **8,66%** da banda alta integral e fica abaixo dos **673,809 GB** projetados só para os primários dessa banda. Atualizar com leitura do host antes de admitir lotes. |
| Staging Linux de referência | Um controle histórico usou **1,563 GiB** de staging alocado além de **1,233 GiB** de bruto de origem. **4 GiB** de scratch livre após preparação é piso de triagem serial para um controle similar, antes da reserva e dos outros arquivos. Medir no ambiente escolhido. |
| Google One existente | Em 26/11 o saldo declarado era **4.999,93 GB**. Com estresse alto, reserva remota de **1.000 GB** e contingência hipotética adicional de **1.000 GB**, a margem seria **129,194 GB**. Saldo, limites, finalidade e recuperação continuam sem comprovação para produção. Drive for desktop exige macOS 13 ou posterior e a bancada está em Monterey. |

Fontes de armazenamento e host. [Pré-orçamento SCES](phase2-sces-preflight.md) · [Recibo APFS](../evidence/sces-storage-engine/remediation/apfs-real.json) · [Alternativas de custo zero](phase26-zero-cost-storage-alternatives.md) · [Requisitos oficiais Drive for desktop](https://support.google.com/drive/answer/2375082)

| Medição ou hipótese | Implicação para o prazo |
| --- | --- |
| Piloto Linux com 98.304 ofertas | **4,455 s** com um worker, **1,877–1,972 s** com dois, e **434,97 MiB** de staging. Aplicar a vazão de dois workers ao número de ofertas principais dá **9,19–9,65 h**. A normalização serial do coeficiente publicado dá **20,68 h** só para CLI. São referências de piloto Linux. |
| P2-EFF histórico | **2,82 / 6,95 / 34,48 h** para simular e verificar a codificação dos primários por banda no modelo histórico. Exclui partes da operação e não estabelece prazo no Mac. |
| Build frio nativo no Mac, em bancada | **76,48 s** de relógio com dois jobs no ensaio de remediação. É tempo de compilação. A medida não estima a execução científica. |
| Storage Engine no Mac, 10 MiB pseudoaleatórios | **15,56 MiB/s** de escrita e **35,80 MiB/s** de leitura verificável. Referência APFS da bancada experimental. A amostra não dimensiona o pipeline Research completo. |
| Uma escrita e duas leituras integrais do estresse alto | **19,01 dias a 5 MiB/s** ou **4,75 dias a 20 MiB/s** de tráfego útil sustentado, antes de latência, interrupções e filas. Cenário ilustrativo de uma rota autorizada futura. |

A estimativa final deve somar o número de casos por classe multiplicado pelo tempo observado de simulação, arquivo e verificação, mais reconstruções, auditoria, análise e retomadas. Separar tráfego de custos por objeto para evitar dupla contagem. Registrar RAM, pressão de memória, tempo e disco na amostra representativa antes de prever a campanha. Nenhum prazo integral para o Mac ou para uma rota remota está demonstrado. [Piloto Linux e modelo](phase26-critical-path.md) · [P2-EFF](phase2-eff-preflight.md) · [Build nativo](../evidence/edge-node-macos/remediation/stat-cold-resource.json) · [Recibo Mac](../evidence/sces-storage-engine/remediation/benchmark-entrypoint.json) · [Modelo de transporte](phase2-sces-preflight.md)

## Migração sem perda

1. **Congelar o inventário lógico em leitura.** Catalogar por revisão, origem, classificação, tipo, SHA-256 e tamanho. Conservar manifestos, históricos de execução, recibos, ciphertext e referências físicas ou opacas existentes. Manter catálogos privados em canal autorizado. Uma verificação de consistência usa os dados existentes, sem forçar releitura ou movimentação fora do escopo. [Inventário de transporte](../evidence/phase26-unlock-transport.md) · [Incidente de custódia](../evidence/2026-12-03-sces-custody-recovery.md)
2. **Isolar as novas provas Research.** Criar raiz local nova, por revisão, manifesto e classe. Usar plano e gênese de fixture separados da campanha. Começar com os formatos já integrados. Para uma cópia autorizada futura, copiar os bytes, verificar SHA e tamanho e testar a restauração antes de referenciar o destino no inventário. Preservar o original e os recibos. [P2-INDEX](../docs/phase2/EFF_INDEX.md) · [Arquivo e retomada](../docs/phase2/RESUME.md)
3. **Preservar ciphertext e incidentes.** Conservar o envelope reservado de 658.800 bytes e a posição pendente. A VM excluída foi a última localização comprovada da chave original e o registro não identifica rota oficial restante de recuperação. Manter essa indisponibilidade documentada e o acervo intacto. A chave atual do titular comprova um receptor já qualificado. A futura restauração SCES depende de custódia separada no escopo aprovado. [Incidente](../evidence/2026-12-03-sces-custody-recovery.md) · [Impedimentos](../BLOCKERS.md)
4. **Separar originais e regenerações.** Os cinco controles históricos somente podem ser regenerados após autorização aplicável e prova de custódia, em época separada quando cifrados. Usar IDs, manifestos e recibos próprios vinculados às referências originais e às mesmas entradas aprovadas. Registrar divergências e manter a evidência anterior. Se a migração for interrompida, conservar ambos os estados e retomar do último inventário ou checkpoint confiável. [Gate REGEN](../reviews/phase2-regen-gate.md) · [Handoff de recuperação](../docs/phase2/SCES-COLD-HANDOFF.md)

## Caminho crítico e intervenção mínima

| Sequência | Resultado necessário |
| --- | --- |
| **Agora, trabalho preparatório permitido** | Reutilizar evidências existentes, inventariar artefatos em leitura, conferir pins e preparar as provas locais com fixtures já autorizadas. A preparação independe dos gates de coleta. |
| **1. Aprovação formal do perfil** | Registrar por SHA o escopo de dados, o executor e a matriz aplicável. Decidir se a coleta futura usa a identidade Linux congelada em ambiente elegível ou requer novo pré-registro de plataforma. |
| **2A. Executor e recuperação** | Em paralelo com a capacidade, provar build e insumos recuperáveis e fluxo até o checkpoint independente. Se houver dados privados, comprovar a custódia e as permissões correspondentes. |
| **2B. Capacidade e admissibilidade** | Confirmar um destino integral sob Zero Additional Cost, medir saldo e staging e exercer restauração independente. Se precisar de destino remoto, resolver as permissões e os gates aplicáveis antes de escrever. |
| **3. Ensaio representativo autorizado** | Demonstrar interrupção, retomada, restauração e auditoria C08, com volume e prazo por classe, sem produzir a campanha definitiva. |
| **4. Gate final por SHA** | Obter revisão independente, checks oficiais e comprovação de todos os requisitos. Só então ativar C07 e liberar a coleta 2.6 pelo processo vigente. |

A aprovação formal é a intervenção indispensável do proprietário. Se um recurso escolhido ocultar saldo, permissões ou custódia do operador, reunir na mesma etapa apenas as confirmações do titular que aquele recurso exigir. As verificações de código, integridade, métricas, CI e retomada são trabalho técnico. A ausência de executor compatível, destino suficiente ou segunda instância autorizada mantém a coleta bloqueada sem gerar uma compra. [Matriz de liberação](../docs/phase2/PHASE26-UNLOCK.md) · [Governança](../GOVERNANCE.md)

## Riscos residuais

| Risco | Resposta e critério de parada |
| --- | --- |
| Falha, furto ou perda do SSD único | Provar recuperação a partir de recurso existente e autorizado fora do domínio do produtor. A persistência local atende à retomada cotidiana. A liberação depende de recuperação independente demonstrada. |
| Diferencial entre Mac e Linux ou uso de ferramenta alterada | Conferir hash de binário, plano e verificador antes de liberar o lote. Isolar o Mach-O sintético. O Monterey fica restrito à bancada, com as proteções preservadas. |
| Índice consistente com artefato incompleto ou âncora antiga | Auditar a semântica, comparar os recibos e restaurar os bytes. Usar o checkpoint externo da última posição autorizada. Reconciliar divergências antes de continuar. |
| Escassez de disco, RAM ou tempo | Medir bytes alocados e pico no ambiente escolhido. Aplicar reserva e conter concorrência. Suspender antes de produzir um lote que não caiba no orçamento. |
| Dado privado classificado incorretamente ou destino excede autorização | Condicionar a abertura do lote à classificação e à rota aprovadas. Ausência de autorização ou resposta ambígua suspende a transferência. |
| Perda do acesso histórico a ciphertext | Preservar objetos e metadados. Registrar a indisponibilidade da chave sem alterar a procedência e diferenciar toda regeneração futura. |

Os riscos vigentes de retenção, rollback de evidências, custódia, exposição e Monterey continuam registrados. [Registro de riscos](../RISK_REGISTER.md)

**Conclusão.** A Research Edition reduz a dependência de componentes operacionais avançados. O menor caminho para a ciência passa pela aprovação do perfil, pela qualificação de um executor compatível e pela comprovação de capacidade e de recuperação integral. Nenhuma dessas provas exige uma nova camada de segurança. O protocolo congelado, o acervo histórico e os gates vigentes permanecem preservados.
