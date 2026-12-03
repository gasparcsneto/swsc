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

O workflow usa o runner padrão Ubuntu 24.04 Linux x64 quando o evento indica que `gasparcsneto/swsc` é público. O GitHub oferece essa classe gratuitamente em repositórios públicos. O gatilho de PR aceita somente branches do próprio repositório com base em main. O disparo manual fica restrito à main. O job preserva o token somente leitura, checkout no SHA exato, preparação da toolchain fixada e limite de 20 minutos. Usa armazenamento efêmero para dependências e build e publica apenas os logs da execução. Os testes devem usar fixtures versionadas e dados sintéticos. [Runners padrão públicos](https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-public-repositories) · [Cobrança](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

O start do runner baixa dependências com `cargo fetch --locked`. Depois o gate executa offline. Zstandard, Python 3.12, cryptography com Argon2id e AES-GCM e `memfd_create` são verificados no preflight. O encerramento de B-CI01 exige job oficial `success`, checkout do SHA aplicável e passos obrigatórios executados. Um job pulado ou ausente é evidência de ausência de execução. O bootstrap local continua documentado como evidência comparativa e as proteções do GitHub seguem aplicáveis. A configuração anterior self-hosted consta no [histórico da investigação](../../reports/ci-b-ci01.md). [Política de merge](../../GOVERNANCE.md)

O gate também executa `*_test.py` em `tests/` para o executor de retomada. O runner precisa de Python 3.11+ com biblioteca padrão.

Os testes rápidos do gerador e do oráculo CAP-06 também são obrigatórios. As execuções grandes são reproduzidas separadamente, com o orçamento local e evidência por SHA.

O gate de armazenamento usa o executável `zstd` local para reconstrução sem perdas e a biblioteca padrão Python. A configuração do runner precisa disponibilizar esse binário antes da execução. O gate local de P2-STORAGE usou Zstandard 1.5.7. [ADR de armazenamento](STORAGE.md)
