# Integração contínua do SWSC

O workflow [SWSC CI](../../.github/workflows/ci.yml) verifica PRs para main e alterações integradas. Ele faz checkout do SHA explícito, confere o HEAD e chama o mesmo [script](../../ci/check.sh) usado na validação local. O script exige formatação, Clippy, testes com lockfile, compilação de release e dois manifestos idênticos. O token do job tem leitura de conteúdo, sem persistência de credenciais. O workflow não publica pacotes, provisiona serviços ou inicia implantações.

## Execução

Na raiz de um checkout da revisão, com a toolchain de `rust-toolchain.toml` instalada:

```sh
bash ci/check.sh
SWSC_CARGO_OFFLINE=1 bash ci/check.sh
```

O modo offline pressupõe o cache de dependências preenchido com `cargo fetch --locked`. O argumento opcional de SHA permite executar em cópia materializada e conferida pelos blobs do GitHub, sem metadata Git local. O SHA verificado e os resultados devem ser registrados com o PR.

## Capacidade e bloqueio

O job usa somente um runner Linux x64 efêmero com label `swsc`. Antes de provisionar, isole o runner de segredos, rede interna e outros workloads, e aplique a admissão de repositórios e workflows no grupo de runners, fora do código do PR. A toolchain e o cache verificado de Cargo devem estar pré-instalados. O job usa Cargo offline. A variável de repositório `SWSC_RUNNER_READY=true` deve corresponder à disponibilidade real desse runner. O GitHub-hosted está fora desta configuração para evitar consumo faturável não autorizado. PRs de forks ficam fora do runner interno. A condição do workflow é apenas um filtro de capacidade. O isolamento e a admissão são requisitos externos à revisão do PR. O disparo manual é limitado à main. Um job ausente ou pulado indica ausência de execução, nunca aprovação.

Enquanto o runner não estiver habilitado, o fluxo bootstrap usa as mesmas verificações na revisão exata em ambiente local e registra a indisponibilidade do CI. Se uma proteção do GitHub exigir o job remoto, o merge aguarda o resultado obrigatório. Após habilitação, a conclusão bem-sucedida da execução Actions correspondente ao PR e ao SHA também é exigida pela política. Checagens exigidas pela plataforma permanecem aplicáveis. [Política de merge](../../GOVERNANCE.md)

O gate também executa `*_test.py` em `tests/` para o executor de retomada. O runner precisa de Python 3.11+ com biblioteca padrão.

Os testes rápidos do gerador e do oráculo CAP-06 também são obrigatórios. As execuções grandes são reproduzidas separadamente, com o orçamento local e evidência por SHA.

O gate de armazenamento usa o executável `zstd` local para reconstrução sem perdas e a biblioteca padrão Python. A configuração do runner precisa disponibilizar esse binário antes da execução. O gate local de P2-STORAGE usou Zstandard 1.5.7. [ADR de armazenamento](STORAGE.md)
