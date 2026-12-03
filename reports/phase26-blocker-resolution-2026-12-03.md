# Resolução dos impedimentos SCES e CI

Preparação de 2026-12-03 sobre a main `f0de06b25c091acec083a9c1a691130f0678e03a` e o [PR #69](https://github.com/gasparcsneto/swsc/pull/69) aberto no head `1bdae23e53d26c1bfcadbb4f48b4db42d4650fdc`. A Fase 2.6 permanece bloqueada. Valem a retenção integral das 9.600 execuções, C01–C08, a reserva operacional, Zero Additional Cost e Duke OS somente leitura.

## Disponibilidade da chave mestra original

**Decisão operacional de recuperação em 2026-12-03: chave original indisponível nas fontes oficiais verificadas.** A última cópia autenticada estava na VM produtora da tarefa excluída pelo titular. Os registros históricos documentam zero vínculos Vault na origem, nenhum backup original publicado e um segundo arquivo de 32 bytes cujo conteúdo diferia do original. A reconsulta ao runtime atual mostrou zero vínculos e zero variáveis configuradas. A consulta já registrada no PR #69, somente de metadados, encontrou zero ocorrências acessíveis do nome `swsc-backup.sceskb`. Este resultado é limitado à conexão e aos nomes pesquisados. [Evidência do incidente](https://github.com/gasparcsneto/swsc/blob/1bdae23e53d26c1bfcadbb4f48b4db42d4650fdc/evidence/2026-12-03-sces-custody-recovery.md) · [Handoff histórico](../docs/phase2/SCES-COLD-HANDOFF.md)

| Mecanismo oficial | Resultado aplicável |
| --- | --- |
| Retomada da mesma tarefa Cloud | A recuperação documentada da VM é vinculada à mesma tarefa. O titular confirmou a exclusão. Uma tarefa nova cria outro workspace. [Codex Cloud](https://help.openai.com/en/articles/20001545-using-codex-cloud) · [Exclusão de chats Codex](https://help.openai.com/en/articles/20001333-archiving-and-deleting-codex-chats-in-the-chatgpt-app) |
| Personal Vault e ambiente publicado | Podem preservar valores cadastrados separadamente. A sessão atual expõe apenas vínculos de sua própria configuração e o handoff da origem não registrou vínculo nem exportação. [Personal Vault](https://learn.chatgpt.com/docs/environments/cloud-environments#supply-personal-values) |
| Arquivo previamente salvo na Biblioteca ou em armazenamento autorizado | A Biblioteca preserva arquivos que foram efetivamente salvos nela. O registro de custódia do piloto só atesta o arquivo privado da VM. O nome do backup proposto no Drive não teve ocorrência acessível na busca do PR #69. [Biblioteca](https://help.openai.com/en/articles/20001052-using-library-to-manage-files-in-chatgpt) |
| Exportação de dados ou suporte | A exportação de conta documentada fornece dados da conta e conversas incluídas. Para a tarefa excluída, a documentação mantém a impossibilidade de recuperação. Uma cópia privada exportada anteriormente, se localizada, é candidata a autenticação pelo catálogo histórico. [Exportação de dados](https://help.openai.com/en/articles/7260999-how-do-i-export-my-chatgpt-history-and-data) · [Exclusão de chats Codex](https://help.openai.com/en/articles/20001333-archiving-and-deleting-codex-chats-in-the-chatgpt-app) |

Preserve a época original, seus catálogos, manifestos, recibos, hashes e objetos cifrados, inclusive o quinto controle parcial. Reabra a recuperação original somente com uma referência oficial a uma cópia que possa ser autenticada com o catálogo histórico. A nova RSA-3072 é a chave pública de transporte aprovada.

## Entradas e execução de regeneração

Foram regenerados somente insumos em staging privado com Python 3.12.14. As três rotinas foram executadas em série. O manifesto H-S2 observado coincide com as duas entradas históricas elegíveis, sem o cenário exploratório. **14 arquivos e 55.524.305 bytes** coincidiram com os pins históricos. A preparação ficou restrita a geradores de entrada e verificação de SHA-256. [Medidas e pins](../benchmarks/sces/recovery-input-preflight-v1.json) · [Recibos operacionais originais](../benchmarks/sces/operational-pilot.json)

```sh
umask 077
staging=$(mktemp -d)
mkdir "$staging/hp1"
python3 -B benchmarks/cap06/tools/preregistered_inputs.py hp1-seed0 \
  --map edge-dispersed-5 --prefix 65536 \
  --scenario "$staging/hp1/hp1-seed0-prefix-65536.scenario.json" \
  --trace "$staging/hp1/hp1-seed0-prefix-65536.offers.jsonl"
python3 -B benchmarks/hsf_cap/prepare.py --out "$staging/hs2"
python3 -B benchmarks/cap04/fixture.py "$staging/cap04"
```

| Ordem | Controle e bruto histórico | Receita da execução futura |
| --- | --- | --- |
| 1 | H-P1 REGEN, 134.516.852 B, 15 segmentos | `tools/regen.py rebuild` com os dois insumos do prefixo, manifesto `083e0f5c46d88e4578a99e07b9629d9d050ffd6cc184bb8a6408efe297f90391`, fonte `7cc3216577f02bb0f730094691a900b7a2bfcbb2` e binário histórico `fb99ae5b42a514b013aa4d21707504c5982686296de44efd71fe3c446852417d`. A revisão emitida no bruto é `dcb5d2f6934bca134f24075912d053443360edba`. |
| 2 | HSF H-S2 carga 25 semente 29, 384.978.141 B, 41 segmentos | `tools/regen.py rebuild` com manifesto `5d75de548a384d0fafc270bc1fb53568ca83d1125a48387813bd9927ad0051dd`. O manifesto usa a pasta `hsf-inputs` dentro do bundle. A fonte e a revisão no bruto são `e1b33e333691e0c06fbe736e64b64512124dbeed`. |
| 3 | HSF H-S2 carga 01 semente 00, 18.397.907 B, 2 segmentos | Mesmo binário histórico HSF `34ece4322b82ae7fb3af908fd1ea8afd40d7120317c7a98e11df153ab9d416b9` e mesma revisão no bruto. Use `hsf-stream` com cenário HSF, política e traço v2 do caso, com o SHA-256 observado `1cb5577662c73e3e4bf468247df81f10e7ccf0af6b1655e734c5b614d03756be`. |
| 4 | Baseline H-S2 carga 25 semente 29, 333.072.279 B, 36 segmentos | Mesmo binário e revisão HSF. Use `stream` com o cenário baseline e o traço v1 de SHA-256 `1c4d7c54bab788a09c23d5ffdc825ab92630ca3544609503ca8c3981ceb32c73`. |
| 5 | CAP-04 up/down, 203.276.739 B, 22 segmentos | Fonte `7cc3216577f02bb0f730094691a900b7a2bfcbb2`, lockfile e binário recompilado com hash registrado. Use o invólucro de medição `benchmarks/cap01/run.py` com `stream`, `up_down.json` e `trace.jsonl`; o valor passado em `--commit` é `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa`. A evidência histórica consultada não fornece um pin binário CAP-04. |

Para HSF, fixe os parâmetros `--scenario`, `--policy` quando aplicável, `--trace`, `--trace-sha256`, `--commit` e um `--output` novo. Use os geradores da revisão de preflight registrada no recibo. Para o simulador, use as revisões de fonte da tabela, preservando a diferença entre a fonte do executável e o selo emitido no bruto. O REGEN valida o SHA dos binários fixados. Diante de divergência, preserve o candidato em staging de diagnóstico e classifique-o separadamente. [Comando REGEN e tratamento de divergências](../docs/phase2/REGEN.md) · [Resultados HSF](../benchmarks/hsf_cap/records/results.json) · [CAP-04](../evidence/cap-04.md)

1. Inicie pelos controles 1–3. A referência do lote é 537.892.900 B e 58 segmentos. Os controles 4–5 completam o ensaio posterior de 1 GiB, com 1.074.241.918 B e 116 segmentos no conjunto original. Execute em série e faça preflight do staging, incluindo a medida histórica de pico de 1.678.127.104 B.
2. Registre para cada candidato revisão do código, lockfile, toolchain, argumentos, entradas, bytes, SHA-256 integral, observáveis e resultado da comparação. Igualdade integral permite a classificação `regenerado com bruto idêntico`. Preserve a proveniência como regenerada. Mantenha divergências fora do aceite e retenha os diagnósticos.
3. Em época nova, use catálogo, IDs e recibos próprios, 9 MiB brutos por segmento e teto SCES v1 de 10 MiB por envelope. Publique cada manifesto após a verificação de seus segmentos, somente depois da autorização da rota. A prova independente restaura todos os bytes em uma VM autorizada distinta a partir de CAS vazio. B-SCES-REVIEW segue aberto para gravações na rota nativa. [Staging histórico](../evidence/phase26-staging.md) · [SCES v1](../docs/phase2/SCES.md)

## Custódia persistente com participação mínima

1. Reutilize a prova RSA-3072, os testes unitários e o ciclo de terminal do iSH já aprovados. Fixe o fingerprint DER `1c4b270c47a138da85a43e0ea2e2a68b3e3bd3e2fe349197940616b6a20fc03d`. Mantenha a senha e a chave privada do titular sob controle local.
2. Selecione uma superfície de custódia persistente já autorizada. Uma referência oficial a um segredo existente no Personal Vault é candidata a vínculo seletivo. Para o backup cifrado v1, qualifique armazenamento privado com leitura de volta, pin fora do destino e um caminho de recuperação cujo segredo permaneça com o titular. Faça primeiro uma prova da **persistência e recuperação em outra VM** com fixture. Esta prova verifica a rota e a independência do ambiente, reutilizando os resultados criptográficos do iPhone. Uma transferência real pelo Drive aguarda esclarecimento oficial de B-SCES-REVIEW. [Protocolo móvel](../docs/phase2/SCES-IPHONE-CUSTODY.md) · [Consulta oficial preparada](../evidence/phase26-unlock-transport.md#b-sces-review--consulta-oficial-preparada)
3. Só após a qualificação dessa rota, gere uma chave nova de 32 bytes em ambiente autorizado e sob custódia separada. Confirme recuperação da chave e das âncoras em VM independente antes de iniciar os pilotos com essa chave. Se a rota escolhida usar o iPhone, reúna a selagem v1 e a conferência do envelope na mesma sessão local do titular. O procedimento existente usa RSA-OAEP SHA-256/MGF1-SHA-256 para transporte autorizado e Argon2id/AES-256-GCM para backup; a senha de backup permanece no ambiente do titular. [Preparo da transferência](https://github.com/gasparcsneto/swsc/blob/1bdae23e53d26c1bfcadbb4f48b4db42d4650fdc/evidence/2026-12-03-sces-custody-recovery.md#transferência-e-recuperação-preparadas)
4. Automatize o staging privado, a conferência de digests e recibos e a restauração em CAS vazio. O titular intervém somente se a superfície escolhida reservar a ele o vínculo de uma referência privada ou uma entrada local de senha. A consulta do provedor sai pelo canal autenticado da conta se for necessária para autorizar futuras gravações. Nenhuma dessas intervenções é necessária para o preflight de insumos.

## B-CI01 e GitHub-hosted

### Cenário histórico do repositório privado

| Item | Resultado |
| --- | --- |
| Compatibilidade | O workflow vigente seleciona `self-hosted, linux, x64, swsc`, condiciona o job a `SWSC_RUNNER_READY` e pressupõe cache Cargo. A suíte de shell é reutilizável no `ubuntu-24.04` padrão x64 com preparação de Rust 1.85.1, Python 3.12, cryptography, Zstandard, suporte a `memfd_create` e `cargo fetch --locked`. O script obrigatório pode rodar em modo offline depois de preparar as dependências. |
| Runner | Em repositório privado, o padrão x64 documentado tem 2 vCPU, 8 GB RAM e SSD de 14 GB. A imagem Ubuntu 24.04 anuncia Python 3.12, Rustup e Zstandard. O candidato registra espaço livre e versões do ambiente efetivo. |
| Franquia Free | US$ 12/mês de computação incluída e compartilhada com outros usos elegíveis. A tarifa de referência Linux x64 2 vCPU é US$ 0,006/min, equivalente a até 2.000 minutos se o saldo integral for dedicado a esse SKU. O saldo da conta do SWSC continua desconhecido. |
| Consumo | Estimativa de **5–10 minutos** por job frio, equivalente a **US$ 0,03–0,06** da franquia. A referência local anterior com cache foi 72,177 s. O candidato limita um job a 20 minutos, **US$ 0,12** da franquia por tentativa no teto. Qualificar uma tentativa sem repetição automática e medir duração e débito reais. |
| Armazenamento | 500 MB de artefatos na franquia Free, compartilhados com GitHub Packages, e 10 GB de cache por repositório. Os 14 GB são disco efêmero do runner. O candidato publica zero artefatos e zero caches persistentes. O checkout local do PR #69 ocupou 588 MiB em `target` após a suíte. Pico remoto e saldo da conta seguem sem medição. |
| Bloqueio de excedentes | Sem meio de pagamento válido, o GitHub documenta parada ao esgotar a franquia. Com meio válido, exigir parada efetiva no escopo Actions aplicável, cobrindo o repositório e o SKU do runner, com teto de gasto excedente zero. Orçamento criado no ciclo corrente tem ressalva de primeiro ciclo. Um alerta informa consumo e não prova bloqueio. |

[Franquias, armazenamento e tarifa](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Runner padrão](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) · [Inventário oficial Ubuntu 24.04](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md) · [Orçamentos e primeiro ciclo](https://docs.github.com/en/billing/concepts/budgets-and-alerts#your-first-billing-cycle-after-creating-a-budget) · [Baseline local](ci-b-ci01.md)

O rascunho para o cenário privado previa uma execução explícita, um job, checkout do SHA aprovado, acesso de leitura e preparo no disco efêmero. Para ativar, primeiro confirme o saldo e a parada efetiva na conta pessoal, depois revise a mudança de CI em PR separado. O dispatch documentado exige a definição do workflow no branch padrão e capacidade autorizada de iniciar o workflow. A preparação atual mantém o PR #69 no SHA citado e todos os gatilhos existentes. [Disparo manual](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) · [Permissões para leitura de cobrança](https://docs.github.com/en/rest/billing/usage)

**Encerramento de B-CI01.** Registre verificação do custo adicional zero, imagem e versões do runner, SHA realmente exercitado, duração, passos efetivamente executados e execução oficial `success` com a suíte completa, incluindo as comparações e os testes anteriormente observados. A qualificação de infraestrutura e uma exigência de check nativo no SHA de um PR são evidências distintas. O dispatch em `main` pode testar um SHA indicado, mas o GitHub vincula o check ao ref que disparou o workflow. Um check obrigatório no PR #69 precisa vir do fluxo oficial aplicável à revisão que for submetida. O job anterior do #69 foi pulado e a revisão automática rejeitou seu merge. Preserve o PR, os resultados do gate local e as proteções. [Gate do repositório](../docs/phase2/CI.md) · [Execução pulada](https://github.com/gasparcsneto/swsc/actions/runs/47020954780)

A conta pessoal detém a informação de saldo e de parada de cobrança. A conexão atual de repositório não tem acesso à cobrança da conta. Para a decisão sobre hosted, basta comprovar se há saldo incluído para uma tentativa de até US$ 0,12 e se a conta já bloqueia excedentes. Identificadores, dados de pagamento e mudanças de configuração ficam fora dessa confirmação.

### Reavaliação após a transição para público

Em 2026-12-03 a API GitHub confirmou `private=false` e `visibility=public`; a transição foi informada pelo titular e confirmada pelo Supervisor. Para o runner standard Ubuntu x64 de repositório público, o custo de computação é zero e o GitHub documenta 4 vCPU, 16 GB de RAM e SSD de 14 GB. A confirmação de franquia privada acima tornou-se histórica para esta rota. O [workflow ativo proposto](../.github/workflows/ci.yml) verifica repositório e visibilidade pública em cada evento, preserva o check oficial, restringe PRs à mesma origem e usa apenas arquivo e cache efêmeros. A qualificação é a execução nativa no head submetido com `ci/check.sh` e passos concluídos. [Repositório](https://api.github.com/repos/gasparcsneto/swsc) · [Runner standard público](https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-public-repositories) · [Cobrança](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

A visibilidade pública abrange histórico, patches, metadados, contribuições e logs do GitHub. Os logs do workflow devem conter somente versões, nomes de testes, hashes de fixtures e diagnóstico de build. Segredos, material de custódia, IDs privados de acervo e evidências brutas de campanha permanecem nas superfícies privadas autorizadas do SCES. O estado de custódia, as restrições de propriedade intelectual externa e B-SCES-REVIEW mantêm seus critérios próprios.
