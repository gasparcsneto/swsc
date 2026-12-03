# B-CI01 · Investigação de CI sob Zero Additional Cost

Consulta somente leitura à revisão `0c60678206c0be469a940bc5c0469e5f1d28362e` em 2026-11-26, pelo perfil RISC-V Engineer/Rust OS Engineer, com integração pelo Technical Coordinator. O repositório é privado e pertence a uma conta pessoal. A resposta da branch para `main` informou `protected=false` e a consulta de checks retornou vazia. O conector recebeu 403 nos endpoints de proteção e rulesets. O inventário de runners e `SWSC_RUNNER_READY` não ficaram observáveis. [Run do PR #22](https://github.com/gasparcsneto/swsc/actions/runs/45853985912) · [Run do PR #23](https://github.com/gasparcsneto/swsc/actions/runs/45854588004)

Os dois runs consultados concluíram `skipped`. O GitHub pode reportar conclusão de job omitido como sucesso na avaliação de um check obrigatório. Exigir um run real e evidência do job no SHA exato para atribuir verificação remota. [Condições de jobs](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions)

| Opção | Condição objetiva para uso a custo adicional zero |
| --- | --- |
| Runner próprio | Comprovar um host Linux x64 efêmero, isolado e já disponível sem despesa. Adotar admissão de PR fora do código a executar. O GitHub permite registro por repositório, mas documenta grupos com política de acesso no nível organizacional. Confirmar mecanismo compatível antes de ativar. |
| Runner hospedado padrão | Em repositório privado o consumo usa a franquia compartilhada da conta. Confirmar franquia disponível e bloqueio efetivo de cobrança excedente. Saldo, forma de pagamento e orçamento estão fora da visibilidade observada. |
| Gate local | Executar os comandos obrigatórios na revisão exata e registrar separadamente o estado dos checks Actions e o resultado local. Qualquer proteção de branch aplicável continua a valer. |

B-CI01 continua aberto. A investigação não alterou configuração do GitHub. [Cobrança do GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Runners próprios](https://docs.github.com/en/actions/reference/runners/self-hosted-runners) · [Acesso a runners](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access) · [Orçamentos do GitHub](https://docs.github.com/en/billing/how-tos/set-up-budgets)

## Reavaliação em 46aa92720a13fa9fa462499b5fffd2e17458c3be

O repositório é privado. O workflow vigente seleciona `self-hosted, linux, x64, swsc` e exige a habilitação `SWSC_RUNNER_READY=true`. A camada de conexão consultada não permitiu verificar configuração de runner e variáveis. O push na main e o job do PR #60 terminaram `skipped` e a resposta mostrou `steps=[]` para ambos. A suíte registrada no PR #60 foi local. O status do workflow não atesta a execução de um teste. [Job da main](https://github.com/gasparcsneto/swsc/actions/runs/45919773855/job/140247471716) · [Job do PR #60](https://github.com/gasparcsneto/swsc/actions/runs/45919625633/job/140246987196) · [Condições no GitHub](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions)

| Alternativa | Evidência necessária antes de habilitar |
| --- | --- |
| GitHub-hosted padrão | Saldo da franquia disponível e bloqueio efetivo de cobrança excedente, incluindo armazenamento ou cache aplicáveis. Sem runner maior, plano adicional ou alteração de visibilidade. |
| Runner próprio Linux x64 | Host existente e autorizado. Ambiente isolado por job, sem segredos de SCES, acesso à LAN do proprietário ou outros workloads. Execução por revisão aceita, enrolamento restrito e limpeza. Um label não oferece isolamento. |
| Raspberry Pi 4B existente | Pode servir a uma checagem ARM separada se disponível e autorizado. O Pi não atende à reprodução do alvo C07 x86_64. Separe o workload de CI dos segredos e do transporte do Drive. |

Mantenha o gate local no SHA exato até confirmar uma dessas condições de custo zero e isolamento. O fechamento exige execução independente do checkout do SHA, etapas e suíte obrigatória com código de saída zero e evidência de que os testes requeridos rodaram. Verifique antecipadamente toolchain, Zstandard, Python, cryptography e demais dependências que podem produzir skips. Nenhum runner foi provisionado nem workflow disparado nesta reavaliação. [Cobrança do Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Orçamentos](https://docs.github.com/en/billing/how-tos/set-up-budgets) · [Runner próprio](https://docs.github.com/en/actions/reference/runners/self-hosted-runners) · [Uso seguro](https://docs.github.com/en/actions/reference/security/secure-use)

## Programa de liberação da Fase 2.6

Reavaliação somente leitura do GitHub na main `2b18b10340f84f2c42d835ca2d12e1f8e0a733a4`. O repositório continua privado em conta pessoal. O workflow, blob `823389e809126715511662da5a332525a719189f`, exige `SWSC_RUNNER_READY=true` e um runner `[self-hosted, linux, x64, swsc]`. Os endpoints de runners e variáveis ficaram fora do escopo do conector. O endpoint de proteção exigiu acesso administrativo e o endpoint de rulesets respondeu que o recurso requer upgrade ou visibilidade pública. A consulta da branch reportou `protected=false`. Esses retornos não comprovam disponibilidade de runner e nenhuma configuração foi alterada.

| Revisão | Origem | Execução e resultado |
| --- | --- | --- |
| `2b18b10340f84f2c42d835ca2d12e1f8e0a733a4` | Push na main | Job `140644087790`, `skipped`, `steps=[]`, sem nome de runner. [Job](https://github.com/gasparcsneto/swsc/actions/runs/46039708284/job/140644087790) |
| `d67981a529ea89865657a0e4a2491292ac0e9f46` | PR #66 | Job `140643217637`, `skipped`, `steps=[]`, sem nome de runner. O gate de 82 testes Rust e 145 Python registrado no PR foi local. [Job](https://github.com/gasparcsneto/swsc/actions/runs/46039470010/job/140643217637) · [PR #66](https://github.com/gasparcsneto/swsc/pull/66) |
| `20ae56313c1dc406ca9deae8d3abf7d59bacfe78` | PR #64 no momento da consulta | Job `140582884891`, `skipped`, `steps=[]`, sem nome de runner. [Job](https://github.com/gasparcsneto/swsc/actions/runs/46021761084/job/140582884891) |

A consulta de runs com conclusão `success` na branch main retornou zero resultados. Na main observada, a única entrada de checks era o job omitido e a coleção de status explícitos estava vazia. [Regra para jobs condicionais](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions)

- **Runner próprio Linux x64 efêmero.** A documentação atual isenta self-hosted de cobrança de computação do Actions e o changelog registra que a cobrança anunciada foi adiada. O SWSC ainda precisa de um host isolado já disponível sem despesa adicional, admissão externa ao código de PR e execução efêmera. Grupos de runners com escopo de workflows são administrados no nível organizacional. Somente o label ou a condição do workflow não atendem à admissão no repositório pessoal. A VM de trabalho com os artefatos SCES não está qualificada como runner isolado. [Cobrança](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Adiamento](https://github.blog/changelog/2025-12-16-coming-soon-simpler-pricing-and-a-better-experience-for-github-actions/) · [Runners efêmeros](https://docs.github.com/en/actions/reference/runners/self-hosted-runners) · [Grupos](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access)
- **Linux x64 padrão hospedado pelo GitHub.** Em repositório privado, consome franquia de computação compartilhada da conta. Antes de adaptar o workflow, o titular deve confirmar, na conta, saldo positivo para a execução e bloqueio efetivo de cobrança excedente. A documentação confirma o bloqueio após a franquia sem meio de pagamento válido ou por orçamento com parada efetiva quando disponível. Alertas por si não interrompem uso. A rota candidata limita-se ao runner padrão, com duração limitada, sem cache ou artefatos adicionais e sem mudança de plano ou visibilidade. Nenhuma dessas condições financeiras foi verificada nesta sessão. [Franquias](https://docs.github.com/en/billing/reference/product-usage-included) · [Orçamentos](https://docs.github.com/en/billing/how-tos/set-up-budgets) · [Cobrança](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- **Gate local.** Continue executando o script completo por revisão, com versões, código de saída e logs identificados. Use essa prova como evidência local. Não habilite um runner, não despache workflows e não altere proteções antes de comprovar isolamento e custo.

B-CI01 permanece aberto. A intervenção mínima é o titular confirmar saldo e bloqueio efetivo no painel **Billing & Licensing → Budgets and alerts**, ou disponibilizar um host preexistente que cumpra isolamento, admissão e arquitetura. Basta informar o estado e o saldo disponível, sem dados de pagamento. Depois, o Verification Engineer deve observar execução do checkout do SHA exato e da suíte completa, com conclusão `success`, etapas executadas e versões registradas. Nenhum runner remoto foi habilitado nesta reavaliação.

### Gate local da main

A árvore GitHub de `2b18b10340f84f2c42d835ca2d12e1f8e0a733a4` foi confrontada com 236 blobs dos diretórios de código, ferramentas, testes, benchmarks, CI, exemplos e verificação, além dos três arquivos de configuração de Cargo e toolchain. A cópia materializada não continha blobs locais adicionais nessas áreas. O blob de `ci/check.sh` foi `b8f9837407dddf2fc3952f69b018fab7317aaf30`.

```sh
SWSC_CARGO_OFFLINE=1 bash ci/check.sh 2b18b10340f84f2c42d835ca2d12e1f8e0a733a4
```

A execução local Linux x86_64 usou o cache Cargo preexistente, Rust 1.85.1, Python 3.12.14, cryptography 50.0.0 e Zstandard 1.5.7. Retornou código zero em 72,177 s de relógio, com 82 testes Rust, 145 testes Python, 21 comparações HSF exatas e sete recusas esperadas. Os comandos de formatação, Clippy, build de release, comparação dos dois manifestos, verificação diferencial, auditoria de dependências, mutações e contagens pré-registradas terminaram no mesmo gate. O log de 11.307 bytes tem SHA-256 `18a4a6673fc25861806698f94301e039ff476fa52e0906211fb3592edbad0e3e`. A execução foi local e não qualifica um runner remoto.

## Encerramento em 2026-12-03

O titular tornou o repositório público. A API verificou `private=false` e `visibility=public`. O PR #70 migrou o workflow para Ubuntu 24.04 x64 standard gratuito e preservou checkout exato, token de leitura, deps fixadas e suíte. O primeiro run oficial exerceu o head de implementação e passou. O run final `47026953713` passou em todos os passos no head `9ebe0005a2f56547c77646071dcced1863fead21`: 82 testes Rust, 161 Python, 177/177 diferenciais dirigidos, 21 comparações HSF e sete recusas, reprodução de manifestos e contagens. O merge em main foi conferido em `32ed9eaf4440f1ed74de05278311fb3949ad38f5`. A rota publica apenas logs e preserva B-SCES-REVIEW e a Fase 2.6 bloqueada. B-CI01 está encerrado para a rota pública validada, e as exigências de checks seguem aplicáveis a cada revisão. [PR #70](https://github.com/gasparcsneto/swsc/pull/70) · [Run qualificador](https://github.com/gasparcsneto/swsc/actions/runs/47026953713) · [Auditoria pública](phase26-public-exposure-2026-12-03.md)
