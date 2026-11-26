# B-CI01 · Investigação de CI sob Zero Additional Cost

Consulta somente leitura à revisão `0c60678206c0be469a940bc5c0469e5f1d28362e` em 2026-11-26, pelo perfil RISC-V Engineer/Rust OS Engineer, com integração pelo Technical Coordinator. O repositório é privado e pertence a uma conta pessoal. A resposta da branch para `main` informou `protected=false` e a consulta de checks retornou vazia. O conector recebeu 403 nos endpoints de proteção e rulesets. O inventário de runners e `SWSC_RUNNER_READY` não ficaram observáveis. [Run do PR #22](https://github.com/gasparcsneto/swsc/actions/runs/45853985912) · [Run do PR #23](https://github.com/gasparcsneto/swsc/actions/runs/45854588004)

Os dois runs consultados concluíram `skipped`. O GitHub pode reportar conclusão de job omitido como sucesso na avaliação de um check obrigatório. Exigir um run real e evidência do job no SHA exato para atribuir verificação remota. [Condições de jobs](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions)

| Opção | Condição objetiva para uso a custo adicional zero |
| --- | --- |
| Runner próprio | Comprovar um host Linux x64 efêmero, isolado e já disponível sem despesa. Adotar admissão de PR fora do código a executar. O GitHub permite registro por repositório, mas documenta grupos com política de acesso no nível organizacional. Confirmar mecanismo compatível antes de ativar. |
| Runner hospedado padrão | Em repositório privado o consumo usa a franquia compartilhada da conta. Confirmar franquia disponível e bloqueio efetivo de cobrança excedente. Saldo, forma de pagamento e orçamento estão fora da visibilidade observada. |
| Gate local | Executar os comandos obrigatórios na revisão exata e registrar separadamente o estado dos checks Actions e o resultado local. Qualquer proteção de branch aplicável continua a valer. |

B-CI01 continua aberto. A investigação não alterou configuração do GitHub. [Cobrança do GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Runners próprios](https://docs.github.com/en/actions/reference/runners/self-hosted-runners) · [Acesso a runners](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access) · [Orçamentos do GitHub](https://docs.github.com/en/billing/how-tos/set-up-budgets)
