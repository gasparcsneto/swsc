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

## Proposta de migração controlada da revisão

A fila v1 e seu cache estão vinculados a uma revisão de catálogo. O checkout em uso precisa continuar no SHA aprovado da configuração e na história da `origin/main` obtida pelo operador. Ambientes fixados em uma revisão com o código anterior continuam com o `status` daquela revisão. A transição exige aprovação e revisão próprias, inclusive quando o catálogo e o Markdown da tarefa permanecem byte a byte iguais.

1. Inventariar a revisão aprovada, a ponta e o histórico da fila, os catálogos, aprovações, recibos e tentativas de todos os ambientes participantes.
2. Suspender novas concessões mediante autorização e reconciliar tentativas ativas e bloqueios de limpeza usando o procedimento existente. Preservar o histórico, os recibos e o estado anterior.
3. Revisar a equivalência de IDs, pins do catálogo e transições. Formalizar em proposta separada como a autoridade versionada da nova revisão herdaria o estado permitido. As duas revisões não devem conceder tarefas simultaneamente.
4. Após verificações e aprovação, coordenar a mudança de todos os participantes e confirmar o estado resultante antes de reabrir admissões. Divergência de revisão ou de histórico impede o corte.

Esta integração não executa a migração nem importa os resultados históricos como eventos da fila. A troca exige um mecanismo aprovado que preserve o histórico. Editar a configuração, o SQLite ou a branch operacional à mão não é um procedimento de migração.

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
