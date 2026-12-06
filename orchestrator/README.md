# SWSC Task Orchestrator v1

MVP de primeiro plano para distribuir tarefas públicas e aprovadas a `debian`, `macos` e `cloud`. Usa Python 3.11+, SQLite da biblioteca padrão e Git. A única tarefa inicial é a qualificação delimitada do Debian Research Node. A coleta científica continua bloqueada. [Tarefa](tasks/debian-research-node.md) · [Research Edition](../docs/phase2/RESEARCH-EDITION.md) · [Governança](../GOVERNANCE.md)

## Instalação e início

Use um checkout dedicado, Git e Python já instalados. O modo local precisa também do Codex CLI já instalado e autenticado no ChatGPT. Confira no GitHub que a revisão escolhida foi integrada à `main` do repositório oficial. Defina `SWSC_APPROVED_SHA` com o SHA completo. Use o mesmo SHA em todos os ambientes participantes. Não inicie o worker a partir da branch deste PR antes da integração.

```sh
git fetch origin main:refs/remotes/origin/main
git switch --detach "$SWSC_APPROVED_SHA"
python3 -B -m orchestrator init --revision "$SWSC_APPROVED_SHA" --shared
python3 -B -m orchestrator status
```

O arquivo de configuração e o SQLite ficam fora do checkout, em `~/.local/state/swsc-orchestrator/`. Use `--state /volume/autorizado/swsc-state` antes do subcomando para escolher outro armazenamento local persistente. A raiz pertence ao operador e tem modo 0700. O `init` é feito uma vez por ambiente. Use `--shared` em todos os ambientes numa operação conjunta. O modo sem `--shared` é um laboratório de uma única autoridade SQLite. Bancos locais independentes não coordenam entre si. Use as credenciais GitHub existentes do operador e as permissões vigentes. O primeiro evento autenticado no modo compartilhado cria a branch operacional `swsc-orchestrator-state-v1`. Ela contém apenas estado público e requer acesso de escrita autorizado. Restrinja sua escrita aos operadores confiáveis. Preserve proteções de GitHub, mesma revisão e histórico dessa branch.

Confirme Zero Additional Cost antes de cada execução. `codex login status` confirma apenas autenticação. Prossiga após conferir que o plano disponível cobre a tarefa e que controles da conta impedem cobrança ou consumo de créditos pagos. Ao atingir limite, pare. O orquestrador não oferece fallback para API, recarga ou repetição automática. [Autenticação](https://learn.chatgpt.com/docs/auth) · [Créditos pessoais](https://help.openai.com/en/articles/12642688-using-credits-for-flexible-usage-in-chatgpt-personal-plans)

```sh
alias orchestrator='python3 -B -m orchestrator'
orchestrator status
orchestrator approve debian-research-node
orchestrator run --agent debian --confirm-included
orchestrator run --agent macos --confirm-included
orchestrator pause
orchestrator resume
```

Execute cada comando no ambiente correspondente. Apenas uma tarefa local começa por chamada. Para a primeira tarefa, confira antes a reserva de 100 GiB no APFS do host e o ambiente Debian autorizado. Dependências faltantes são preparadas pelo operador numa etapa autorizada. Consulte `docs/phase2/RESEARCH-EDITION.md` e o procedimento de build pinado. `SWSC_SEED_CACHE` e `SWSC_RUST_TOOLCHAIN` apontam, quando necessários, para dependências locais verificadas e legíveis pelo sandbox. A autorização do operador para dispensar uma instalação ou usar outro host não altera pins científicos.

## Arquitetura e operação

- **Origem e distribuição.** O controle resolve apenas o SHA explicitamente fixado e encontrado na `origin/main` buscada do HTTPS oficial. Exige checkout limpo no SHA, manifesto de esquema v1 e SHA-256 do Markdown. IDs, agente, dependências e limites vêm do manifesto. A branch operacional fornece somente eventos de um esquema fechado. Issues, comentários, PRs alheios e conteúdo de resultados ficam fora da entrada do agente.
- **Coordenação.** SQLite registra agentes, tarefas, tentativa, estado, aprovação, digest de resultado e histórico. Cada mutação usa transação serializada. No modo compartilhado, busca-se o histórico oficial e a atualização só vale após push fast-forward confirmado. Dois escritores que partam da mesma ponta não ganham a mesma concessão. O histórico remoto é reaplicado sobre o prefixo já conhecido. Um histórico antigo ou divergente bloqueia a concessão. Tarefa em andamento impede outra do mesmo agente. Uma tarefa pesada impede outra pesada em toda a fila coordenada.
- **Estados.** `pending` aguarda dependências, aprovação, recursos ou retomada da fila. `running` reserva a tentativa. Falha explícita retorna `failed`. Interrupção, falta de capacidade ou cancelamento produzem `blocked` com motivo. Resultado que exige revisão vai a `review`. Somente `completed` satisfaz dependências. `pause` impede novas concessões e deixa concluir a tentativa ativa. `cancel ID` bloqueia pendentes e solicita parada de ativos. `retry ID` aceita falha ou bloqueio recuperável, exige nova aprovação quando aplicável e gera outro identificador de tentativa em novo diretório.
- **Execução local.** `codex exec` recebe Markdown aprovado via stdin e devolve JSONL e uma resposta final de esquema restrito. Usa checkout descartável por tentativa, sandbox `workspace-write`, rede de comandos e pesquisa web desabilitadas, sem aprovações automáticas para sair do sandbox. O supervisor fica em primeiro plano e acompanha processos associados mesmo em outras sessões. Aplica tempo máximo, limite por arquivo, limite de logs observado e aferição de disco. A preparação de dependências é anterior à execução. [Modo não interativo](https://learn.chatgpt.com/docs/non-interactive-mode) · [Referência](https://developers.openai.com/codex/cli/reference/)
- **Evidência e revisão.** A saída e os logs permanecem em `runs/<tentativa>/`. O Git recebe somente metadados do histórico e hashes. Publique relatórios sanitizados por PR revisado, nunca a raiz do worker ou logs brutos. `orchestrator review ID --reviewer macos --verdict accept --evidence-sha256 SHA` exige outro agente e o SHA-256 do parecer preservado. O rótulo do revisor representa uma declaração do operador. O parecer e a identidade verificável seguem a governança do GitHub.
- **Retomada.** Ctrl-C ou SIGTERM pedem encerramento supervisionado. Um recibo só é publicado depois de verificar a parada. Após erro de publicação, reapresente um recibo já gravado com `orchestrator record CAMINHO/receipt.json`. Se a parada for incerta, a tentativa aparece como `blocked` com motivo `cleanup_unconfirmed` e ainda ocupa a concessão. Para reconciliar, volte ao mesmo host, boot e terminal anterior à tentativa, verifique a parada e use `orchestrator recover ID --attempt TENTATIVA --confirmed-stopped`. O comando exige a linha de base local, que o supervisor original esteja inativo e um novo inventário sem sobreviventes não classificados. Só depois uma falha recuperável pode voltar para `retry` e, quando aplicável, `approve`. Preserve a tentativa anterior.

## Evidência científica no status

`orchestrator status` apresenta `scientific_evidence` ao lado de `tasks`. Em uma revisão aprovada que contenha o [dossiê Debian](../reports/debian-research-node/README.md), o campo mostra a preparação `READY`, a reprodução do ELF, os seis casos públicos, as 71.218 ofertas e a recuperação independente pendente. `provenance` atribui a execução e as medições ao proprietário. A conferência documental cobre as referências públicas. A reconstrução do SQLite foi local.

O leitor usa blobs regulares de tamanho limitado no Git da revisão aprovada. Confere os dois recibos v1 com os SHA-256 revisados no PR #88 e verifica os bytes do manifesto, do SBOM e do recibo Cloud presentes nessa mesma árvore. Os SHAs e digests dos roteiros dos PRs #86 e #87 são referências históricas preservadas nos recibos. O leitor não busca objetos desses PRs, não acessa URLs dos recibos e não executa roteiros. Atualizar o conteúdo dos recibos requer nova revisão dos pins.

Se a árvore entregue ao leitor não contém o dossiê, ele retorna `unavailable`. Um formato, escopo ou catálogo incompatível retorna `incompatible`. Erros de leitura, conteúdo ou integridade retornam `invalid`. Em todos os casos, `tasks`, readiness e eventos continuam sob as regras existentes da fila. O carregamento de evidência é local e não gera transições, aprovações ou conclusões. A consulta operacional continua usando o modo local ou compartilhado já configurado.

## Migração controlada da revisão compartilhada

Este procedimento fica reservado a uma execução futura autorizada. Escolha um SHA integrado e aprovado que contenha o comando `migrate` e o dossiê. O migrador compara os catálogos em ordem, as instruções e seus pins, a implementação do replay no Ledger e a disponibilidade do dossiê no destino. A revisão operacional de origem é `809f33243f27d70edadeef9563ea34a828236ff7`. [Dossiê Debian](../reports/debian-research-node/README.md)

1. No checkout operacional antigo, consulte o estado e o histórico. Pause as concessões com o comando existente, se ainda necessário. Reconcile tentativas ativas e confirme a limpeza antes do corte. Anote o SHA atual de `refs/heads/swsc-orchestrator-state-v1` obtido por `git ls-remote --exit-code origin refs/heads/swsc-orchestrator-state-v1`. Durante o corte, suspenda também outras operações que escrevem nessa ref.
2. Nos dois ambientes, busque a `main` oficial e selecione o destino aprovado com checkout limpo. Use os mesmos SHAs de origem, destino e ponta pausada nos dois ambientes. O operador designado publica a transição e ativa seu estado local com a primeira linha abaixo. O outro ambiente usa a segunda linha, com o SHA `transition` devolvido no resultado da primeira.

```sh
python3 -B -m orchestrator migrate --from "$SWSC_SOURCE_SHA" --to "$SWSC_APPROVED_SHA" --queue-tip "$SWSC_QUEUE_TIP" --publish
python3 -B -m orchestrator migrate --from "$SWSC_SOURCE_SHA" --to "$SWSC_APPROVED_SHA" --queue-tip "$SWSC_QUEUE_TIP" --transition "$SWSC_TRANSITION"
```

3. Confira `status` nos dois ambientes, com a fila ainda pausada. Valide a revisão, o estado das tarefas e `scientific_evidence`. Retome as concessões apenas após a conferência coordenada e a autorização aplicável. Se a ponta avançar antes da segunda ativação, o migrador recusa a operação e a divergência precisa de revisão.

A mesma ref v1 continua sendo a autoridade. O candidato é filho direto da ponta antiga fixada, contém exatamente o mesmo histórico e muda a revisão. A publicação só aceita a ponta antiga exata. Ponta ausente, diferenças observadas e regressão após uma publicação confirmada interrompem o corte. O mecanismo pressupõe escritores confiáveis e a preservação da ref. Uma reescrita externa que saia da ponta conhecida e volte a ela entre verificações fica fora dessa garantia. Após a publicação, o cliente antigo recusa a nova revisão, e a nova revisão permanece pausada até a retomada autorizada.

Sob o mesmo `queue.lock`, cada ambiente valida o prefixo do cache, preserva a configuração original byte a byte em `config.before-<origem>.json` e guarda o papel, o candidato e a confirmação em `migration-<ponta>.json`. Esses arquivos ficam no estado privado local. O publicador também preserva o candidato contra coleta de lixo em uma ref privada do checkout, fora de `refs/heads`. Só depois de confirmar a ponta publicada, o migrador atualiza a revisão do cache e troca a configuração atomicamente. Os eventos, recibos, logs, pastas de tentativas e aprovações históricas são preservados. Nenhum resultado externo vira evento da fila.

Uma consulta da revisão anterior pode criar o esquema do SQLite e reverter todas as linhas ao detectar a nova revisão remota. Nesse caso, a migração preserva o arquivo se ele passar no teste de integridade, tiver o esquema exato do Ledger e estiver vazio. A primeira consulta na revisão nova materializa o histórico. Um cache com conteúdo precisa corresponder à projeção de um prefixo da fila. A configuração de destino é serializada em UTF-8 e deve caber em 4.096 bytes antes de qualquer gravação da migração.

Se dois publicadores concorrerem, o perdedor com intenção ainda sem confirmação pode usar `--transition` com o SHA vencedor. O migrador verifica que ambos os candidatos são filhos únicos da mesma ponta de origem, com revisão de destino e eventos idênticos. A ponta vencedora permanece no Git e o perdedor guarda sua intenção original. `migration-<ponta>.reconciled.json` vincula o SHA vencedor à intenção original, permitindo retomar a adesão com os mesmos argumentos.

Se a publicação ou a ativação local for interrompida, preserve os arquivos e repita o mesmo comando, papel e SHAs no mesmo checkout e diretório de estado. A intenção permite verificar se a ponta anterior ou a transição exata está presente e retomar o passo local que faltou. Uma falha local não autoriza reverter o remoto. Ponta ausente, histórico incompatível, catálogo diferente, tentativa em andamento ou limpeza incerta exigem parada. Preserve as evidências para revisão.

## Adaptador manual para Cloud

`orchestrator run --agent cloud` reserva uma tarefa atribuída a Cloud e devolve uma instrução curta com URL imutável, hash do prompt e tentativa. Abra voluntariamente uma tarefa no Cloud autorizado, cole apenas a instrução curta e confirme a revisão antes de trabalhar. Registre o relatório sanitizado com `orchestrator record RELATORIO.md --cloud-task ID --attempt TENTATIVA`. O recibo local recebe o digest e segue a política de revisão da tarefa. A fila não declara encerrada uma sessão Cloud remota. Cancele ou reconcilie na interface autorizada antes de liberar uma concessão em execução.

A OpenAI documenta `codex cloud exec` como opção experimental assíncrona, usando a autenticação da CLI e um ambiente Cloud. Elegibilidade, permissões e cobrança dependem da conta. O MVP preserva a opção manual porque a execução automática e a franquia da conta não foram verificadas e porque a integração teria de reconciliar IDs de submissão e cancelamento remotamente. [Referência CLI](https://developers.openai.com/codex/cli/reference/) · [Codex Cloud](https://learn.chatgpt.com/docs/cloud) · [Disponibilidade por plano](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)

## Limites do MVP

A branch operacional é uma autoridade de coordenação para escritores confiáveis, sem autenticação independente de cada papel. Proteja contra exclusão e force-push pelas configurações disponíveis. A cópia local detecta retrocesso em relação ao histórico que já observou. Uma instalação sem histórico depende da branch controlada e da origem fixada. Diante de perda da branch ou divergência, interrompa. O histórico público tem teto de 1 MiB e a revisão do catálogo é fixa por fila. A migração para outro catálogo exige revisão e coordenação deliberada.

Limites de tempo e disco são aferidos pelo supervisor enquanto ativo, com atraso de sondagem e chamadas Git limitadas. O limite por arquivo é herdado por subprocessos. O MVP não contabiliza CPU ou RAM cumulativa da árvore e não substitui limites do convidado, do APFS ou do sistema operacional. Queda abrupta do supervisor mantém a concessão até reconciliação. Ausência do PGID inicial não indica que produtores em outra sessão terminaram. O inventário considera os processos observáveis do mesmo UID. Um processo pós-linha de base sem vínculo também impede a liberação enquanto estiver ativo e nunca é sinalizado automaticamente. Execute a bancada em sessão controlada. Processos iniciados por outros usuários, serviços externos e mudança de UID ficam fora desse modelo. Em Darwin, a verificação de nascimento imediatamente antes do sinal não é uma operação atômica de sinalização como um pidfd no Linux. [Remediação do PR #84](shutdown-review.md) Não use serviços persistentes, SSH, cron, launchd ou systemd.

Uma aprovação ou um recibo do orquestrador não libera a coleta. C07 continua inativo, Fase 2.6 bloqueada, C01–C08 e retenção integral preservados, Duke OS somente leitura e os impedimentos SCES vigentes. GitHub permanece restrito a tarefas e evidências públicas ou sanitizadas. [Matriz](../docs/phase2/PHASE26-UNLOCK.md) · [Impedimentos](../BLOCKERS.md)

```sh
python3 -B -m unittest orchestrator.test_orchestrator -v
```
