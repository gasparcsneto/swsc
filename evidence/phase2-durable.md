# Evidência local · P2-DURABLE

Consulta e testes em 2026-11-26. Base do projeto `9521bde0b95cb977766ee38d4fd1dd631606b60d`. O conector resolveu essa revisão para o merge do PR #36. A prova de corrupção alterou apenas uma cópia sintética em staging local. Nenhum bruto do projeto foi removido. [Parecer](../reports/phase2-durable.md) · [Revisão](https://github.com/gasparcsneto/swsc/commit/9521bde0b95cb977766ee38d4fd1dd631606b60d)

## Consultas e envelope do host

| Observação | Método e resultado |
| --- | --- |
| Instância atual | `cloud_environment.environment_status({})` informou provedor Cloud, fase desejada e observada `running`, conectividade `connected`, revisões de especificação desejada e observada 1 e observação atual. A configuração informou rede irrestrita em vigor, sem aliases de identidade de saída, bindings de secrets ou variáveis de runtime configurados. Portais anunciados SSH 22 e HTTP 3000 para a mesma VM. Nenhum campo de capacidade durável, cota residual, TTL ou prazo de execução observado. |
| Outros ambientes e destinos | O coordenador confirmou apenas esta VM autorizada. Busca de integrações para armazenamento retornou Dropbox, Box, Google Drive, SharePoint e AWS Data Analytics com `installed=false`. O resultado é do catálogo visível nesta sessão. Existência de contas ou cotas fora da sessão não foi verificada. Nenhum ambiente, integração ou serviço foi provisionado. |
| Filesystem | `df -B1` em `/workspace`, `/tmp`, `/workspace/shared` e `/workspace/library-files` devolveu o mesmo total 33.770.192.896 e disponível 2.237.681.664 bytes na primeira coleta; nova consulta por `/workspace/scratch` devolveu o mesmo total e 2.101.112.832 bytes disponíveis. `findmnt -T` mostrou overlay e `stat -c %d` mostrou o mesmo dispositivo 27 nos cinco caminhos. `df -Pi` mostrou 2.097.152 inodes totais e 2.055.255 disponíveis na amostra. |
| Processo | `cpu.max=400000 100000` e `memory.max=17179869184`. `ulimit -f` informou `unlimited` para o processo inspecionado. O teste não levou o filesystem ao limite nem mediu transferência sustentada. |
| Repositório | `github_get_repo` informou repositório privado, `main` padrão, leitura autorizada e campo de tamanho 811. `github_fetch_file` recuperou em base64 apenas o pequeno README já versionado na revisão fixa. Nenhuma informação de quota efetiva de Actions, LFS ou armazenamento durável veio com essa consulta. |

A documentação oficial informa que o estado salvo do Codex Cloud é recuperável por padrão até sete dias desde o último início de turno ou retomada. Uma tarefa nova cria workspace separado. A consulta acima só observou a VM corrente. [Codex Cloud](https://help.openai.com/en/articles/20001545-using-codex-cloud)

## Integridade verificável

| Prova | Resultado | Fronteira da evidência |
| --- | --- | --- |
| Rematerialização de metadado Git | Decodificação base64 em diretório novo, 252 bytes. OID calculado por `git hash-object` igual a `3137c525959fcc7c6bd5087b310d408a31ca7149`. SHA-256 `19ddd9d2e1b8fb137e59534de0b7bf40caa1539884b0500f99a49fe419c7dcf9`. | Leitura autorizada de objeto pré-existente em provedor separado do overlay. O destino do download é a mesma VM. Não houve write remoto nem publicação de bruto. [Objeto fixado](https://github.com/gasparcsneto/swsc/blob/9521bde0b95cb977766ee38d4fd1dd631606b60d/README.md) |
| Restauração local lossless | Fixture sintética com duas linhas NDJSON, 122 bytes brutos, 111 bytes de frame Zstd L1 e 323 bytes de manifesto. SHA-256 bruto e restaurado `5a6669963719ed41f1b4c39394f9bbf5275bb23de6f6bb688992b340e4d7ca67`. SHA-256 frame `806fe1eedcc0cadeded39ef6088e7fa91c9f428a2baf1523f45bf285ddab7096`. `verify`, `restore` e `cmp` passaram. O processo de restauração teve diretório de trabalho novo e ambiente limpo. | Exercício de transporte local e de verificação. A fixture é publicável e não contém registros reais da campanha. O teste não aferiu persistência pós-despejo, uma segunda VM, volume em escala ou validade científica do conteúdo sintético. |
| Corrupção de cópia local | Após acrescentar um byte ao frame de uma cópia, `restore` recusou com `compressed bytes disagree with archive manifest` e não publicou o destino. SHA-256 da fonte permanecia igual. | Desvio de integridade observado. Uma única alteração exercita rejeição da cópia, sem inferir recuperação de falhas de disco. |

Ferramenta de arquivo usada da cópia de trabalho `tools/archive_result.py`, SHA-256 `b82d532d8ff32d863232bd9f664add8ef683f148aab99c2bbfc36a1f329314cd`. Zstandard CLI 1.5.7. Reproduzir a sonda local a partir da raiz do projeto, em Linux com Python e zstd já disponíveis.

```bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -m 700 "$work/published" "$work/restore-home"
printf '%s\n' '{"record":"header","schema_version":1,"fixture":"swsc-durable-public-v1"}' \
  '{"record":"footer","events":0,"synthetic":true}' > "$work/source.jsonl"
sha=$(sha256sum "$work/source.jsonl" | cut -d ' ' -f1)
py=$(command -v python3)
tool=$(realpath tools/archive_result.py)
"$py" -B "$tool" archive --root "$work/published" \
  --source "$work/source.jsonl" --expected-sha256 "$sha"
(
  cd "$work/restore-home"
  env -i PATH=/usr/bin:/bin HOME="$PWD" "$py" -B "$tool" verify \
    --entry "$work/published/$sha"
  env -i PATH=/usr/bin:/bin HOME="$PWD" "$py" -B "$tool" restore \
    --entry "$work/published/$sha" --output "$PWD/result.jsonl"
)
cmp -- "$work/source.jsonl" "$work/restore-home/result.jsonl"
cp -a -- "$work/published/$sha" "$work/restore-home/$sha"
printf 'x' >> "$work/restore-home/$sha/result.zst"
if "$py" -B "$tool" restore --entry "$work/restore-home/$sha" --output "$work/rejected.jsonl"; then
  exit 1
fi
test ! -e "$work/rejected.jsonl"
test "$(sha256sum "$work/source.jsonl" | cut -d ' ' -f1)" = "$sha"
```

O teste não configurou fornecedor, servidor, conta, cobrança ou conexão de armazenamento. As únicas comunicações externas foram consultas documentais oficiais e leituras autorizadas pelo conector GitHub já ativo. O estado B-REGEN-DURABLE continua aberto. [Impedimentos](../BLOCKERS.md)
