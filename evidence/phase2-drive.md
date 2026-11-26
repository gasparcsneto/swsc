# P2-DURABLE-DRIVE · Evidência do piloto local

Base SWSC `adfaacc3676589c18d3ce8d336d5fb30c789b732`, após P2-EFF. O piloto verifica o protocolo de armazenamento e coleta sinais de rede anônimos. A configuração OAuth, a quota efetiva da conta, a transferência ao Google Drive e a restauração a partir de outra VM ou do Pi não foram exercitadas. [Runbook](../docs/phase2/DRIVE.md) · [Preflight provisório](../reports/phase2-drive-preflight.md)

## Ambiente e rede

Linux x86_64, Rclone `v1.60.1-DEV`, Zstandard CLI `1.5.7` e biblioteca Python `cryptography 50.0.0`. O status do Codex Cloud informou conectividade e nenhuma identidade externa ou credencial configurada. O caminho padrão do shell retornou HTTP 000 por falha de conexão com o proxy. A sonda HTTPS sem credenciais, pela via de rede autorizada e com validação TLS, obteve:

| Recurso | Resposta observada |
| --- | --- |
| Descoberta OpenID de accounts.google.com | 200 |
| Drive v3 `about` sem OAuth | 401 |
| GET anônimo ao endpoint de token | 404 |

A operação OAuth de token requer POST e credenciais válidas. Os códigos acima verificam alcance HTTPS nessa via. A capacidade de autenticar o Rclone e as permissões da pasta ainda dependem do consentimento e do teste do proprietário. [Google OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) · [Drive about.get](https://developers.google.com/workspace/drive/api/reference/rest/v3/about/get)

## Reprodução local

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'drive_*_test.py' -v
python3 -B benchmarks/drive/probe.py
```

O argumento opcional `--source` usa somente o prefixo técnico de 65 MiB de uma referência local existente. A execução medida usou o resultado `mesh8-seed29` do controle REGEN, mantido em leitura. O registro conserva o SHA-256 do prefixo, tempos, tamanhos, contagens locais e escopo. O programa oferece uma fonte sintética por padrão. [Controle REGEN](../benchmarks/regen/validation-results.json) · [Recibo da prova](../benchmarks/drive/local-probe.json)

A primeira invocação de upload foi interrompida pelo teto local após publicar e reler a primeira parte. Ela ficou visível como parte, sem índice de conclusão. Outra invocação verificou essa parte, preservou inode e bytes e publicou o índice depois de reunir as três partes. Um download também parou após persistir um prefixo; a retomada verificou esse prefixo e restaurou o SHA-256 completo. A auditoria funcionou em outro processo e diretório. Um novo upload completo deduplicou o objeto e releu todo o conteúdo cifrado para verificar o SHA-256 sem transferir bytes de upload.

Os 19 testes focados cobrem retomada após falha de confirmação, corrupção, contexto/chave incorretos, truncamento, colisão de destino, cota ausente, espaço local insuficiente, teto de transferência, limite de resposta e recusa de ambiguidade. As sondas usaram a implementação local do Rclone, sem autenticar ou transferir bytes para o Google. Alguns testes usam armazenamento em memória para induzir falhas precisas. O teste de processos distintos compartilha o mesmo filesystem e não prova persistência após perda da VM. [Arquivo](../tests/drive_archive_test.py) · [Cifra](../tests/drive_crypto_test.py) · [Transporte](../tests/drive_transport_test.py)
