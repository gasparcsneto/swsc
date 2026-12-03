# Caminho crítico para a Fase 2.6

Auditoria de 2026-12-03 sobre `d9da6a7b78dda7e692010ce14d9d15db532256eb`. O PR #72 concluiu a qualificação distribuída sintética. B-CI01 segue encerrado. A Fase 2.6 permanece bloqueada, com C07 inativo e zero recibos de campanha. Retenção integral, C01–C08, Zero Additional Cost e Duke OS somente leitura continuam vigentes. [Matriz de liberação](../docs/phase2/PHASE26-UNLOCK.md) · [Piloto distribuído](https://github.com/gasparcsneto/swsc/actions/runs/47123464756) · [CI do PR #72](https://github.com/gasparcsneto/swsc/actions/runs/47123464814)

## Dependências obrigatórias

As entradas múltiplas de uma etapa são cumulativas. A autorização do provedor tem duração indeterminada. O grafo mostra precedência, sem assumir duração dos gates ou uma rota em caso de recusa.

```mermaid
flowchart TD
    S["Titular abre consulta autenticada"] --> R["Provedor delimita escopo<br/>B-SCES-REVIEW"]
    P["iPhone e prova RSA aprovados"] --> F["Canal privado e restauração<br/>de fixture em VM independente"]
    R -->|"Se depender da rota em pausa"| F
    F --> E["Nova época com recuperação da chave<br/>comprovada antes do uso"]
    R --> L["Saldo efetivo, limites e autorização<br/>do piloto privado"]
    L --> H["Regenerar e reter primeiros 3 controles<br/>da faixa de 500 MiB"]
    E --> H
    H --> I["Recuperar catálogo, âncoras e brutos<br/>em VM independente<br/>B-SCES-RECOVERY"]
    H --> Q["Qualificar continuidade, cotas e vazão<br/>B-SCES-QUOTA"]
    Q --> D["Demonstrar retenção integral durável<br/>B-REGEN-DURABLE"]
    I --> D
    I --> C["Recuperar insumos C07 e validar<br/>produtor, recibo, checkpoint e auditoria<br/>B-C07-ENTRIES"]
    B["Build e entradas C07 públicos já verificados"] --> C
    D --> A["Demonstrar capacidade e auditoria<br/>end-to-end · B-P2-6-CAP"]
    C --> A
    X["Confirmar conformidade e capacidade<br/>do executor selecionado"] --> A
    A --> G["Gate formal de 2.6 na revisão exata"]
    V["Suíte obrigatória e C01–C08"] --> G
```

| Frente | Pode avançar autonomamente | Dependência de liberação |
| --- | --- | --- |
| SCES-04 e B-SCES-REVIEW | Preservar objetos, confirmações e reserva. Ler metadados autorizados e preparar a consulta. | Resposta oficial com escopo permitido. A classe `policy_or_review` do primeiro envio de 658.800 B não identifica causa ou cota. Nenhuma escrita de qualificação enquanto a pausa vigorar. |
| SCES-03-QUALIFY e B-SCES-RECOVERY | Reusar prova do iPhone e procedimento v1. Preparar verificação de acesso mínimo, restauração sem cache e atestação dos SHA-256. | Canal privado oficialmente autorizado e ambiente independente sem acesso à origem. Recuperação de fixture persistente antes de gerar chave. Recuperação da chave da nova época antes de usá-la e restauração posterior de todos os brutos do lote. |
| SCES-04 e B-SCES-QUOTA | Validar orçamento, deduzir IDs físicos à data de corte e preparar instrumentação do próximo lote. | Saldo efetivo, autorização explícita, limites aplicáveis e prova sustentada com confirmação e releitura. O saldo declarado de 4.999,93 GB é preliminar. |
| B-REGEN-DURABLE e SCES-06 | Manter pins, recibos, orçamento e receitas. Usar uma única janela privada para coletar provas compatíveis de recuperação, vazão, readback e staging. | Evidência de retenção integral, escopo privado, armazenamento recuperável, limite de objetos, reserva de 1.000 GB e capacidade ponta a ponta comprovada. |
| P2-C07-MATERIALIZE | Reusar build frio oficial, pins, candidatos e 120 vínculos H-S2. Preparar a auditoria do destino com P2-INDEX. | Recuperação operacional dos insumos e ferramentas, ligação do produtor ao recibo e checkpoint autorizado e auditoria independente no SHA exato. |
| P2-6 | Consolidar as evidências, manter execução e armazenamento separados no orçamento e verificar o gate exato. | Capacidade para todo o plano, retenção, autorização aplicável e verificação das linhas obrigatórias da matriz. |

O caminho mínimo reutiliza as qualificações iPhone, C07 público, P2-INDEX sintético e B-CI01. O trabalho de recuperação privada pode avançar em paralelo à consulta **se** já houver canal permitido e uma segunda VM autorizada. O primeiro lote privado combina as medições que faltam e deve preceder a ampliação. As duas provas que convergem no gate são a capacidade integral e C07 operacional. B-DRIVE-AUTH permanece condicional a uma rota de contingência oficialmente admitida e selecionada. B-REGEN-POLICY permanece condicional a uma proposta híbrida. Repetir o smoke móvel, reconstruir o binário C07 público, disparar o piloto #72 ou configurar novas opções de infraestrutura agora não reduz essas dependências. [Fila](../TASK_QUEUE.json) · [Decisões D-GOV-030 a D-GOV-035](../DECISIONS.md) · [B-SCES-REVIEW](../evidence/phase26-unlock-transport.md#b-sces-review--consulta-oficial-preparada)

## Custódia e armazenamento

| Mecanismo oficial | Uso elegível e limite |
| --- | --- |
| GitHub Secrets | Injeção operacional em workflows elegíveis. O valor é acessível ao job que o recebe. GET retorna metadados, sem exportação de backup pela API. A chave mestra, senha, catálogos e recibos privados SCES ficam fora do GitHub. |
| GitHub Environments | Pode restringir a injeção por ref e revisão em repo público. Se usado futuramente para credencial operacional autorizada, fixar a ref, impedir autoaprovação e bypass, e excluir código de forks e workflows não confiáveis. A regra de branches protegidas admite todas as branches quando nenhuma está protegida. O job autorizado pode acessar o valor. |
| Personal Vault | Candidato oficial a persistência de valor da conta e vínculo seletivo em VM autorizada. Uma variável direta expõe o valor à tarefa. Serve a custódia operacional quando o escopo permite. O vínculo e a restauração independentes continuam por provar, e a senha do titular permanece fora de tarefas de engenharia. |
| iSH e backup v1 em destino privado autorizado | Reaproveita posse RSA-3072, RSA-OAEP para transporte autorizado e Argon2id/AES-256-GCM para backup. O titular controla a chave RSA privada e a senha de recuperação. O armazenamento privado contém apenas cifra e pode ser separado dos dados operacionais. A âncora do backup fica fora do mesmo acervo. O destino e a entrega ainda exigem prova de recuperação em VM independente. |
| Google One existente | Candidato a guardar corpus cifrado, sujeito a escopo, cota, autorização e recuperação. A conta compartilha espaço com Drive, Gmail e Fotos. Saldo nominal, ACL privada e posse da conta não substituem a prova criptográfica. |

[Secrets](https://docs.github.com/en/rest/actions/secrets) · [Environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) · [Personal Vault](https://learn.chatgpt.com/docs/environments/cloud-environments#supply-personal-values) · [Google One](https://support.google.com/googleone/answer/9312312) · [Custódia móvel](../docs/phase2/SCES-IPHONE-CUSTODY.md)

A senha de recuperação é fornecida apenas em ambiente controlado pelo titular, no prompt local sem eco já qualificado. Custódia exclusiva do **backup e da senha** é compatível com um executor privado recebendo uma chave operacional para uma janela autorizada. Durante essa janela, o processo pode ler a chave. Se o requisito for exclusividade da própria chave em tempo de uso, a cifra e a abertura terão de ocorrer em ambiente do titular. A injeção em um runner ou VM de engenharia é incompatível com esse requisito. Faça a prova com fixture pela rota realmente escolhida. Verifique a persistência em outra VM autorizada, além de catálogo e âncora independentes, sem acesso à VM produtora. Depois gere uma chave de nova época, comprove a recuperação antes do uso e mantenha os dois acervos distintos. [Handoff de recuperação](../docs/phase2/SCES-COLD-HANDOFF.md) · [Incidente e plano](../evidence/2026-12-03-sces-custody-recovery.md)

**Limites aplicáveis.** A consulta de perfil do conector nativo retornou metadados sem saldo. A ferramenta de metadados por arquivo é distinta de `about.get` da API oficial do Drive, que expõe `storageQuota`. A documentação REST de dezembro de 2026 informa 1.000.000 de unidades/min por projeto e 325.000/min por usuário e projeto. O teto de egresso de 1 TiB/dia por projeto está documentado como planejado, ainda sem aplicação. Para Workspace, uploads e cópias têm limite de 750 GB por usuário em 24 h e cada upload admite até 5 TB. Para o Standard MCP do Google, o limite publicado é 5.000 chamadas/dia por projeto e produto, com aplicação geral anunciada para abril de 2027. Esses números pertencem às superfícies documentadas pelo Google. A qualificação do conector ChatGPT e do plano realmente usado continua separada. O contrato SCES conserva 9 MiB de bruto por parte e até 10 MiB por envelope, dentro do teto observado de materialização nativa de 32 MiB. [Quota da conta](https://developers.google.com/workspace/drive/api/reference/rest/v3/about/get) · [Quotas REST e MCP](https://developers.google.com/workspace/drive/api/guides/quotas) · [Contrato SCES](../docs/phase2/SCES.md)

**Contagem de objetos.** O estresse projeta de 1.359.097 a 1.368.696 objetos no cenário documentado, antes de itens adicionais. Uma pasta My Drive admite até 500.000 filhos diretos e um shared drive admite até 500.000 itens no total. Portanto, bytes livres e contagem de objetos são gates distintos. Uma estrutura de catálogo que caiba nos limites pode ser avaliada após confirmação oficial de que seu uso é permitido. A rota nativa permanece pausada. [Preflight SCES](phase2-sces-preflight.md) · [Limites de pasta](https://developers.google.com/workspace/drive/api/guides/folder) · [Shared drives](https://developers.google.com/workspace/drive/api/guides/about-shareddrives)

**Regeneração em duas etapas.** A chave original segue indisponível nas rotas oficiais verificadas. Conservar os 108 objetos confirmados, quatro manifestos, dez segmentos do quinto e recibos do incidente. Tratar a reserva como registro da época original, com disponibilidade dos próprios bytes verificada separadamente. Nenhum objeto novo pode assumir sua identidade física, catálogo ou nonce. Após autorização e custódia efetiva, usar os 14 insumos previamente conferidos, 55.524.305 B, e sua receita fixada. Começar pelos três controles de 537.892.900 B, 58 segmentos e três manifestos. Um único escritor confirma bytes, SHA, AEAD e tamanho por releitura antes do manifesto. Restaurar em CAS vazio em outra VM com catálogo, recibos, chave e âncora provenientes das fontes autorizadas. Comparar cada bruto integral com seu pin e identificar a regeneração mesmo se o SHA-256 coincidir. Preservar divergências e suspender aceite. Só então avaliar os outros dois controles até o total de 1.074.241.918 B e 116 segmentos, dentro da janela autorizada. Nenhum desses cinco controles foi executado nesta auditoria. [Preflight dos cinco](../benchmarks/sces/recovery-input-preflight-v1.json) · [Incidente](../evidence/phase2-sces-qualification.md#tentativa-remota-de-1-gib)

## Medições e estimativa

O [piloto GitHub #72](https://github.com/gasparcsneto/swsc/actions/runs/47123464756) usou dois workers e um coletor em três jobs standard. Em UTC, worker 0 executou de 14:09:30 a 14:09:50 e worker 1 de 14:10:43 a 14:11:16. Os workers tiveram pico de concorrência **1 observado** e o coletor levou 37 s. O run decorreu em 7 min e 16 s, incluindo fila e preparação. A prova independente de interrupção, retomada e reconciliação continua válida para as quatro fixtures.

Para medir recursos e testar o peso por ofertas, foi executado um ensaio novo em uma VM Linux x86_64, limite cgroup 4 CPUs e 16 GiB, overlay em `/tmp`, Rust 1.85.1, Python 3.12.14 e build release local no SHA auditado. O binário do ensaio aparece no recibo. O pin científico C07 tem identidade própria. O gerador público CAP-04 (sementes 0) gerou prefixos sintéticos até 20.480 ofertas. A calibração foi separada, 12.288 por rota. Nos testes, cada shard executou duas dimensões de prefixo e as rotas XY e up-down, totalizando 49.152 ofertas por shard e 98.304 por janela. Os oito SHA-256 completos coincidiram na janela serial e nas duas simultâneas. A CLI escreve o NDJSON em temporário atômico, promovido para o caminho final no mesmo filesystem. Os arquivos foram mantidos até o fim da janela para aferir a alocação. [Medidas brutas](../benchmarks/distributed/measurements-v1.json) · [Sonda](../benchmarks/distributed/measure.py)

| Medida | Serial | Duas janelas locais com dois shards |
| --- | ---: | ---: |
| Tempo de parede, simulação, releitura e hash | 4,455 s | 1,877–1,972 s |
| Ofertas/s da janela | 22.067 | 49.838–52.369 |
| Vazão lógica de NDJSON produzido | 95,8 MiB/s | 216,4–227,4 MiB/s |
| Soma dos tempos de parede da CLI / parede da janela | 0,879 | 1,723–1,733 |
| Pico RSS reportado por chamada da CLI, `ru_maxrss` | 8.576 KiB | 8.576 KiB por execução |
| Staging alocado de entradas e saídas | 434,97 MiB | 434,97 MiB |

A razão de ocupação da CLI inclui espera de I/O e exclui o hash posterior. A soma de dois máximos individuais dá 16,75 MiB para os processos medidos, sem medir pico total da VM, page cache, Python ou sobrecarga do sistema. Os discos foram medidos por blocos alocados, excluindo toolchain e build. As duas concorrências são locais, em um host, e não caracterizam o escalonador GitHub. O maior staging de SCES registrado anteriormente foi 1.678.127.104 B em tmpfs para outro controle. A janela remota parcial anterior mediu 33.703 B/s úteis durante 854 s. O readback de 500 MiB ocorreu na mesma VM. [Staging SCES](../evidence/phase26-staging.md) · [Qualificação remota](../evidence/phase2-sces-qualification.md)

**Peso por ofertas.** Calibrando `t = k × ofertas` no prefixo separado, obteve-se `k = 42,978 μs/oferta`. O erro relativo absoluto médio dos oito casos seriais foi **23,31%**, com erro assinado de −32,1% a +53,1% na convenção previsto/observado − 1. Os dois shards, iguais em ofertas, levaram 1,917 s e 1,996 s de CLI em série, diferença de 4,12%, com sobreprevisões de 10,18% e 5,81%. A análise estática de agrupamento por pares no plano congelado reduziu o desequilíbrio em ofertas de 100,03× para 1,000555× em 96 shards. O erro medido justifica calibrar por classe e medir I/O antes de usar o modelo para prazos ou limite por job. [Plano e distribuição](distributed-execution-feasibility.md) · [Medidas](../benchmarks/distributed/measurements-v1.json)

**Projeção condicional.** Aplicar o coeficiente sintético às 1.732.052.880 ofertas principais dá 20,68 horas de CLI com um worker. Aplicar a vazão observada nas duas janelas locais dá 9,19–9,65 horas de parede para o mesmo número de ofertas. Esses valores representam somente a normalização do ensaio. O orçamento integral precisa somar `ofertas por classe × custo por oferta` com inicialização, filas, auxiliares, empacotamento, staging, retomada, auditoria e recuperação. No estresse de 2.870,736 GB, uma única passagem a 1, 5 ou 20 MiB/s levaria cerca de **760, 152 ou 38 h**, respectivamente. São taxas hipotéticas. O tempo deve considerar também a contagem de objetos e as releituras. O modelo de custo por objeto do preflight já dá cerca de 272 dias em série na hipótese de estresse. Um prazo integral verificável segue indisponível até medir classes e rota autorizada. [Orçamento SCES](phase2-sces-preflight.md)

**Admissibilidade GitHub.** O runner público standard Ubuntu x64 tem 4 vCPU, 16 GB de RAM e SSD efêmero de 14 GB. A oferta Free lista 20 jobs standard simultâneos compartilhados na conta, 256 por matriz e até 6 h por job. A distribuição da campanha precisaria de margem de fila e limites comprovados por shard. Os termos restringem Actions ao desenvolvimento e aos testes e os runners hospedados a atividades ligadas ao software do repositório, com vedação à carga desproporcional. Os testes delimitados do SWSC usam esse escopo. Se Actions for considerado para a coleta integral, a admissibilidade desse uso precisa de esclarecimento oficial específico e de evidência da capacidade operacional antes da seleção. Nenhum runner pago, upload de artefatos ou workflow novo foi necessário. [Termos adicionais](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features) · [Uso aceitável](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies) · [Limites de Actions](https://docs.github.com/en/actions/reference/limits) · [Runners públicos](https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-public-repositories)

### Reprodução do ensaio

Execute no checkout auditado, com dependências Rust já disponíveis. A sonda desta revisão usa a versão pública e congelada do gerador CAP-04 e o medidor Linux CAP-06 já versionado. Para repetir a identificação do binário, build e código precisam vir do SHA auditado. Se a sonda ainda não existir no checkout auditado, copie apenas a sonda pública para o mesmo caminho nele.

```sh
export CARGO_INCREMENTAL=0 SOURCE_DATE_EPOCH=0 TZ=UTC LC_ALL=C
export RUSTFLAGS="--remap-path-prefix=$PWD=/swsc"
cargo +1.85.1 build --locked --offline --release --bin swsc
python3 -B benchmarks/distributed/measure.py target/release/swsc
```

## Intervenção do titular

Na data desta auditoria, o envio da consulta B-SCES-REVIEW era a intervenção indispensável do titular. O titular abriu a consulta e relatou orientação assistida por IA. O diagnóstico único passou e a qualificação científica continua em pausa. A consulta inicial está concluída. [Resultado e decisão vigente](../evidence/phase26-sces-support-diagnostic.md) Se esse escopo mantiver o Drive e o saldo continuar acessível apenas à conta, informar total, uso ou saldo e horário de corte do painel oficial, sem extrato pessoal. Na mesma etapa privada, quando o canal estiver qualificado, executar apenas a entrada local ou o vínculo que estiver reservado ao titular. Nenhum segredo é necessário para a consulta, o relatório ou o CI. [Texto da consulta](../evidence/phase26-unlock-transport.md#b-sces-review--consulta-oficial-preparada) · [Suporte OpenAI](https://help.openai.com/en/articles/6614161-how-can-i-contact-support)

O Technical Coordinator consolidou a auditoria e executou a medição. Os perfis auxiliares `ci_resolution` e `regen_inventory` levantaram fontes oficiais, limites e dependências, sem acesso a segredos ou gravação no destino.
