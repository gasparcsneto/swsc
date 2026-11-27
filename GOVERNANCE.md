# Governança operacional do SWSC

O proprietário delega decisões técnicas ordinárias ao Chief Architect Executivo. O Chief Architect Supervisor acompanha decisões e revisões pelo GitHub. O proprietário mantém a autorização de fases e das ações reservadas. Uma recomendação preliminar, revisão por IA, mudança de estado do PR ou merge por si só não autoriza uma fase.

## Papéis

| Papel | Responsabilidade |
| --- | --- |
| Chief Architect Executivo | Arquitetura, ADRs, interfaces, priorização e decisões ordinárias. Encaminha gates e resolve conflitos de escopo. |
| Technical Coordinator | Reconcilia estado e fila, distribui tarefas, registra dependências e consolida evidências, PRs e handoffs. |
| Semiconductor Researcher | Literatura primária de processo, rendimento e integração. |
| RISC-V Engineer | ISA, portabilidade, conformidade e licenças de núcleo. |
| NoC Engineer | Topologia, roteamento, filas, falhas e dependências de recursos. |
| Memory Engineer | Endereçamento, consistência e serviços de memória. |
| Security Engineer | Fronteiras de confiança, identidade, replay, revogação e verificações defensivas. |
| Rust OS Engineer | Análise de boot, HAL, drivers e contratos do Duke, somente leitura. |
| RTL Engineer | Contratos e assertivas de interface. RTL executável depende da fase aplicável. |
| Verification Engineer | Oráculos, reprodutibilidade, testes e revisão técnica quando independente da autoria. |
| Physical Design Engineer | Limites de processo, temporização, potência e térmica. |

Os papéis são responsabilidades. Delegue a agentes disponíveis em trabalho autorizado e registre quem efetivamente contribuiu. Sem capacidade de delegação, acumule funções explicitamente e registre limitações de independência. Revisão humana independente requer pessoa distinta dos autores e evidência identificável no GitHub. Uma revisão consultiva por IA deve ser rotulada como tal.

## Ciclo por sessão

1. Leia [AGENTS.md](AGENTS.md), [HANDOFF.md](HANDOFF.md), [estado](PROJECT_STATE.json) e [fila](TASK_QUEUE.json) no GitHub. Confirme SHA, PRs, reviews e dependências relevantes.
2. Reconcilie discrepâncias antes de selecionar trabalho. Se uma revisão mudar, a evidência anterior fica histórica até confirmação explícita para a nova revisão. Se o GitHub estiver indisponível, registre o impedimento quando voltar e preserve o gate.
3. Selecione tarefa autorizada, com dependências aceitas e sem bloqueio aberto. Use prioridade crescente e, em empate, ID lexicográfico. Tarefas humanas recebem encaminhamento e acompanhamento. Nenhum agente pode concluir uma tarefa reservada.
4. Distribua responsabilidades e registre candidatos a revisão separados dos autores. Execute na branch da tarefa e verifique os critérios objetivos.
5. Registre comandos, versões, sementes, unidades, entradas, resultados e limitações em [evidence](evidence/README.md) e [reports](reports/README.md). Registre decisões em [DECISIONS.md](DECISIONS.md), riscos em [RISK_REGISTER.md](RISK_REGISTER.md), impedimentos em [BLOCKERS.md](BLOCKERS.md) e pareceres em [reviews](reviews/README.md).
6. Abra ou atualize o PR de escopo próprio. Atualize estado, fila e handoff no mesmo conjunto de mudanças sempre que possível. Registre links da revisão e aceite em um PR subsequente se só existirem após a submissão. Valide referências e estados antes de entregar. Integre a revisão elegível pelo gate abaixo e, após conferir o commit integrado, avance à próxima tarefa autorizada. Registre estado, fila e handoff ao encerrar a sessão.

## Autoridade e fontes

Em fases autorizadas, os agentes podem criar branches, commits e PRs, executar builds e testes, revisar e corrigir, integrar automaticamente PRs elegíveis, reverter defeitos comprovados por novo PR, atualizar registros e iniciar o próximo incremento elegível. A revisão original da Fase 2 previa parecer humano. O proprietário autorizou o início no SHA submetido e dispensou esse parecer em decisão expressa. Os critérios executáveis de C01–C08 e a revisão técnica por perfis disponíveis continuam aplicáveis. A autonomia de merge decorre de D-GOV-008. Seu escopo é independente da dispensa de parecer humano na entrada da Fase 2. Quando outro gate ou proteção exigir parecer humano, cumpra o requisito aplicável. [Decisão da Fase 2](reviews/PHASE2-OWNER-ACCEPTANCE.md)

Despesas, fabricação, divulgação de propriedade intelectual, e mudanças no Duke OS requerem autorização específica. O uso corrente do [Duke OS](https://github.com/gasparcsneto/rust-os) é somente leitura. Registre branch, SHA, data da consulta, recursos lidos, método e limitações em cada análise. Use referências fixadas e diferencie previsão, hipótese e resultado executado.

`main` é a referência integrada. Dentro de cada revisão, o estado e a fila são índices operacionais. Pareceres, decisões e eventos GitHub vinculados ao SHA são a evidência do gate. Relatórios produzidos em chat devem ser incorporados a registros versionados quando relevantes à continuidade, sem depender de encaminhamento manual.


## Gate de merge

1. Confira o estado do PR e fixe os SHAs do head e da base. Registre as verificações e o SHA realmente exercitado. Se o conteúdo ou a base relevante mudar, reavalie e repita as verificações afetadas.
2. Exija a suíte obrigatória completa, com formatação, lint, testes, build e smoke de reprodução do [workflow](docs/phase2/CI.md). Registre execução local ou GitHub Actions conforme a disponibilidade e a política do runner. Um job pulado ou ausente nunca é registrado como aprovado. Se o GitHub exigir checks, use somente os resultados oficiais correspondentes e aguarde sua conclusão.
3. Obtenha revisão técnica separada da autoria quando houver outro perfil disponível. Registre autoria, revisor, tipo e conclusão, ou a indisponibilidade. Parecer humano só é satisfeito por parecer humano.
4. Compare os resultados aos critérios de aceitação. Resolva impedimentos técnicos críticos antes do merge. Registre evidências, limitações, decisões e condição de avanço na fila.
5. Releia head, base, estado, revisões e checks do PR. Use o SHA esperado como condição da API de merge. Se a plataforma recusar, preserve a proteção e registre o motivo. O merge não autoriza gastos ou avanço de fase.
6. Após o merge, confirme o commit integrado e sua relação com o SHA submetido. Reversões usam PR com evidência do defeito, verificação do impacto e o mesmo gate.

## Zero Additional Cost

A execução do P2-CAP usa os recursos já disponíveis e ferramentas locais sem custo adicional. Runner contratado, upgrade de assinatura, cotas faturáveis, fabricação, implantação, propriedade intelectual externa e alterações no Duke ficam fora desse escopo. Dimensione disco e memória antes dos casos completos. Se a capacidade local não comportar um caso, registre o limite e preserve o pré-registro. Mudanças de protocolo seguem ADR científico anterior à coleta. [Issue #15](https://github.com/gasparcsneto/swsc/issues/15)

## Reconstrução de evidências científicas

P2-REGEN autoriza desenvolvimento e validação sob Zero Additional Cost. A retenção integral vigente aplica-se até aceite formal do protocolo revisado e demonstração de reconstrução, acesso aos insumos, retenção durável e auditoria. O merge técnico e a igualdade de hashes são evidências do gate. A decisão de retenção e a liberação de B-P2-6-CAP têm critérios próprios. [Fila](TASK_QUEUE.json) · [Impedimentos](BLOCKERS.md)

## Eficiência de evidências científicas

P2-EFF permite validar codec, índice, estatística, build e capacidade em incrementos separados sob Zero Additional Cost. A adoção de retenção híbrida e a campanha exigem o aceite formal aplicável, capacidade durável comprovada e todos os critérios científicos. A retenção integral permanece vigente. Faça ensaios de I/O pesado de forma serial e mantenha os insumos, resultados adversos e históricos. [Fila](TASK_QUEUE.json) · [Impedimentos](BLOCKERS.md)

## Candidato de armazenamento Google Drive

O escopo P2-DURABLE-DRIVE valida tecnologia sem despesas. A rota nativa exige sessão do plugin autorizada. O fallback via Rclone ou Raspberry Pi tem consentimento OAuth de aplicação próprio. Ambas as rotas exigem área SWSC exclusiva, um único escritor, cifra antes da transferência, saldo verificável e restauração em ambiente separado. Mantenha chave e token fora do GitHub e dos registros. Preserve os brutos integrais e use P2-REGEN para auditoria complementar enquanto o orçamento e C07 permanecem abertos. [Runbook](docs/phase2/DRIVE.md) · [Impedimentos](BLOCKERS.md)

## Evidência segmentada SCES

SCES v1 admite objetos científicos nativos cifrados de até 10 MiB, com um escritor, IDs opacos e recibos privados. O software mantém um contrato local e o agente usa somente operações oficiais do conector. O teto de materialização de 32 MiB continua aplicável. Publique o manifesto após confirmação de todas as partes e mantenha âncoras de verificação e chave em custódia separada do acervo. Use controles sintéticos e, quando autorizados pelo Supervisor, traços reais de infraestrutura segregados da campanha e cifrados antes de qualquer escrita em área privada de testes. A publicação de produção exige limites, auditoria, staging integral e recuperação em outro ambiente. Retenha todos os dados científicos exigidos e mantenha C07 e o gate 2.6. [Contrato](docs/phase2/SCES.md) · [Impedimentos](BLOCKERS.md)
