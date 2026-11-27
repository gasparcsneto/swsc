# Handoff SCES para restauração em outra VM

Use o código do SWSC no commit `46aa92720a13fa9fa462499b5fffd2e17458c3be`, com o formato SCES v1, envelope SWSCGCM v1, manifesto SCES v1, Rust fixado no repositório e Zstandard CLI 1.5.7 como referência observada. O SHA-256 do executável `sces` usado no piloto é `7b066059247a0c5d28be3c515977c43883001141c39f10bc11d0bc8c384a8295`. Registre a versão e o SHA do executável de restauração no ambiente novo. A identidade do binário científico `swsc` de C07 é registrada separadamente. [Contrato SCES](SCES.md) · [Pins de C07](C07-FREEZE.md)

O alvo de aceitação é restaurar os três artefatos do piloto de infraestrutura de 500 MiB. O catálogo autorizado chama-se `SWSC-SCES-independent-catalog-v1-20261127.json` e fica na pasta privada já autorizada `SWSC-Integration-Test`. A releitura conferiu **17.185 bytes** e SHA-256 **`431d0baf07ec0f7778a62e8ce43ed1613c7e6d636f9a51d57db7bded8398ae77`**. Nele, os recibos de entrega fixam os três índices cifrados e as tabelas fixam os 58 objetos por ID, tamanho e SHA-256. Os envelopes devem estar na subpasta privada `SCES-Infrastructure-Pilot-20261126`. O catálogo carrega referências privadas e nenhuma chave. Fixe seu SHA-256 usando este documento no GitHub, em canal distinto do armazenamento do catálogo.

| Artefato | Bruto | Objetos | Índice cifrado |
| --- | ---: | ---: | ---: |
| REGEN H-P1 | 134.516.852 bytes | 15 | 2.602 bytes |
| HSF H-S2 carga 25/100 | 384.978.141 bytes | 41 | 6.503 bytes |
| HSF H-S2 carga 1/100 | 18.397.907 bytes | 2 | 608 bytes |

| Artefato | SHA-256 bruto | SHA-256 do índice cifrado | SHA-256 do índice em claro |
| --- | --- | --- | --- |
| REGEN H-P1 | `7d5a4bf5697e5a54cdfc658a1e6cad42acbc5971ed9001a700ab6dac9f422e0d` | `265b8280b8e6ca37ea0bc136b6bbcf76ef23fbb26b898691b42bb18ca0d2e27b` | `0e3083ef6114d529c8d3d843b1fa4b0fee414caee01e3a099a192accc8f7099c` |
| HSF H-S2 carga 25/100 | `f96eec8efde81b047cb6d4fbcc1c7c3b3b40a22a9b8bb670e37b72328e932b60` | `53a315ba52f1cba031ea78066fe5d41fccc2eab5ae3fede68c62646ee23db5b4` | `85b4cdc7d31699454b4082501aa315a1c806a732a76d418fbf68ef4edb99e3f6` |
| HSF H-S2 carga 1/100 | `83b291ed8d7feb81db3ca7cfe7ef4577f5891eb210fa4edf63a5b7584699dc1d` | `1021f58b8cdd99f4d2e6034b5eb03cbe72fbeb6fc4510a604c5ef2c1bb4edc66` | `6e67c74ca8e6ae689abc22f1b3ce76f7f5f3206cca59834e5d846f370a4fc6ed` |

## Condições da VM e da custódia

1. Inicie uma tarefa Codex Cloud autorizada com uma VM distinta e checkout no SHA acima. Compare os identificadores da instância em registro privado do runtime. Confirme que workspace, cache, CAS, SQLite e temporários da VM original não estão montados nem consultados. Um PID, uma sessão POSIX ou um diretório alternativo na VM original não satisfazem esse critério.
2. Use o conector oficial autorizado para a pasta de testes. Após cadastrar a chave original no cofre, vincule a referência autorizada como variável direta na configuração oficial da **nova** tarefa. O runtime observado aceita referências a segredos existentes e exige a configuração autorizada da instância de destino. A chave é para criptografia local. Um secret de rede vinculado a domínio HTTPS não serve para essa operação. [Configuração e Personal vault](https://learn.chatgpt.com/docs/environments/cloud-environments) · [Codex Cloud](https://help.openai.com/en/articles/20001545-using-codex-cloud)
3. A chave original foi confirmada na VM produtora. A custódia independente ainda precisa ser estabelecida. Siga a seção abaixo antes de iniciar a restauração em outra VM.
4. Chave, Base64, dumps de ambiente e tokens ficam fora do chat, logs, GitHub e Drive. Use tarefa isolada, sem outros workloads com acesso ao segredo. Faça a ligação somente onde a configuração oficial disponibilizar a variável ao processo de restauração. Caso a ligação não esteja disponível, interrompa a prova e registre somente essa ausência.

## Disponibilidade da chave original e transferência sob custódia

O recibo local de geração registra `status=created`, versão 1 e 32 bytes. O comando `keygen` de SCES v1 gera os 32 bytes da chave mestra com `os.urandom(32)` e os grava em arquivo privado. O módulo de criptografia deriva a subchave AES-256-GCM a partir dessa chave mestra. O arquivo original tinha modo `0600`, único hard link e proprietário da tarefa em diretório `0700`.

A chave existente autenticou os três manifestos e 58 segmentos fixados no catálogo de 500 MiB. O ensaio local comparou o SHA-256 cifrado, AEAD e o SHA-256 em claro de cada envelope e verificou os pins dos 537.892.900 bytes brutos nos manifestos. A prova leu a chave somente em memória e preservou o arquivo e os artefatos. Um segundo ensaio autenticou, a partir dos recibos locais, os 104 segmentos e quatro manifestos confirmados no piloto remoto parcial de 1 GiB e o envelope reservado que permaneceu local. O vínculo desse ensaio parte dos recibos da VM produtora. A reconstrução integral em VM independente permanece pendente.

O runtime ativo apresentou zero vínculos de segredos e zero variáveis de configuração. A busca pelos nomes esperados no workspace encontrou outro candidato privado de 32 bytes com conteúdo diferente. Não foi comprovada uma cópia persistente sob custódia independente. A lista de entradas do Personal vault do titular não está exposta às ferramentas desta tarefa. A interface de mudança do runtime aceita uma referência Vault já existente. A documentação consultada não oferece importação programática no Personal vault a partir de um arquivo da VM. O painel do proprietário e um vínculo real em outra tarefa ainda não foram testados.

Procedimento oficial para a custódia, sob Zero Additional Cost:

1. Preserve a tarefa original até comprovar a recuperação. A documentação informa recuperação padrão do estado da VM por até sete dias após iniciar ou retomar um turno. Esse prazo não constitui custódia durável. Se o titular ainda não tiver a chave em armazenamento protegido, abra a **tarefa original** no Codex Desktop e use **SSH → Set up SSH → Create and copy command**, se a interface oferecer o controle. Use o perfil gerado com verificação estrita da chave do host e confirme um pin confiável da configuração oficial ou um fingerprint conferido independentemente. Se a identidade não for verificável, interrompa a transferência. O portal consta da configuração desta tarefa. O acesso pelo cliente do titular não foi testado, e o fingerprint do host original não estava disponível para conferência nesta sessão.
2. A partir da estação privada autorizada do titular, use o transporte SSH do perfil para recuperar o arquivo original diretamente para armazenamento local protegido e cifrado, com acesso restrito ao titular. Use a Base64 dos 32 bytes originais somente no campo de segredo. Evite terminal com saída ou gravação de sessão, histórico da área de transferência e arquivos locais sem proteção. Os dados originais do piloto permanecem no local de origem. Se o acesso SSH não estiver disponível na conta, preserve a VM e confirme um canal oficial autorizado antes de qualquer transferência.
3. Em **Settings → Codex Cloud → Personal vault → Add**, adicione **Environment variable** com o nome `SWSC_SCES_KEY_B64`. Restrinja a entrada ao ambiente privado de restauração com **Selected environments**. Configure esse ambiente para solicitar a variável, publique ou republique o ambiente conforme necessário e inicie uma tarefa em VM distinta na cobertura existente. Use uma variável direta porque a ferramenta utiliza a chave localmente. Confirme somente o vínculo e, em execução privada, o comprimento decodificado de 32 bytes.
4. Use o catálogo e os pins fixados neste documento para verificar o SHA-256 do cifrado, a AEAD e o SHA-256 integral de cada artefato na nova VM. Sem essa prova, o vínculo e a cópia persistente continuam sem validação operacional.

Se a chave original deixar de ser acessível, registre a indisponibilidade sem alterar ou apagar artefatos, recibos e manifestos antigos. Antes de repetir os pilotos, qualifique o cofre e a entrega a uma VM nova com uma fixture sintética. Use uma nova época criptográfica para os novos pilotos, com âncoras e recibos próprios e sem reaproveitar identidades das evidências antigas. Nenhuma repetição foi necessária para autenticar o catálogo nesta tarefa. [Configuração oficial, SSH e Personal vault](https://learn.chatgpt.com/docs/environments/cloud-environments) · [Referência da CLI](https://learn.chatgpt.com/docs/cli/reference)

## Procedimento

1. Localize o catálogo por nome exato na pasta privada autorizada, confira unicidade e status privado e materialize-o pela ferramenta oficial. Compare tamanho e SHA-256 antes de ler a tabela. Reconstitua o catálogo de trabalho a partir desse arquivo e dos IDs do Drive. A âncora de Git fornece os pins independentes.
2. Para cada artefato, materialize o índice e cada um dos objetos listados pelo ID oficial em diretório novo de modo 0700. Confira os metadados da pasta, privacidade e tamanho. Compare os SHA-256 cifrados. Grave um JSON privado de modo 0600 com o mapeamento `{"ID exato do objeto":"/caminho/novo/materializado"}`. Mantenha os bytes baixados e o mapeamento fora do registro público. Processe um artefato por vez e orce espaço para os cifrados, CAS recuperado e bruto, com margem para temporários e auditoria.
3. Compile `env -u SWSC_SCES_KEY_B64 cargo build --locked --release --bin sces` para excluir a variável do ambiente da compilação. Use a função de restauração existente em um processo privado, com execução de shell sem rastreamento de comandos. Configure os argumentos com os pins da tabela e com os caminhos da VM nova. O trecho abaixo copia a chave do vínculo autorizado para um arquivo temporário 0600 dentro de um diretório privado. O subprocesso recebe somente o caminho desse arquivo e os argumentos não secretos. O diretório temporário é removido na saída normal e em erros tratados. Uma interrupção abrupta pode deixar a cópia 0600. Inspecione a área privada e descarte com segurança essa cópia transitória antes de reutilizar a área.

```sh
umask 077
set +x
python3 -B - "$stage_private" "$sces_binary" "$sealed_index" "$mapping_file" \
  "$new_restore_dir" "$index_cipher_sha" "$index_clear_sha" "$raw_sha" <<'PY'
import base64
import binascii
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

private, binary, index, mapping, out, cipher, plain, raw = sys.argv[1:]
root = Path(private)
st = root.lstat()
if not stat.S_ISDIR(st.st_mode) or root.resolve() != root.absolute() or st.st_uid != os.geteuid() or st.st_mode & 0o077:
    raise SystemExit("Área privada de restauração inválida")
try:
    key = base64.b64decode(os.environ.pop("SWSC_SCES_KEY_B64", ""), validate=True)
except (binascii.Error, ValueError):
    raise SystemExit("Vínculo Vault inválido") from None
if len(key) != 32:
    raise SystemExit("Vínculo Vault ausente ou inválido")
os.umask(0o077)
with tempfile.TemporaryDirectory(prefix="sces-key-", dir=root) as tmp:
    path = Path(tmp) / "key"
    with path.open("xb") as handle:
        handle.write(key)
    del key
    subprocess.run(
        [sys.executable, "-B", "tools/sces_restore.py",
         "--binary", binary, "--key", str(path), "--index", index,
         "--mapping", mapping, "--out", out,
         "--sealed-sha256", cipher, "--manifest-sha256", plain, "--raw-sha256", raw],
        check=True,
    )
PY
```

4. O restaurador autentica AEAD do índice e dos objetos, verifica versão, ordem, referências e pins e produz `restored.bin` num CAS novo. Compare SHA-256 e tamanho final para todos os alvos e registre somente os resultados, o SHA do código, a independência da instância, a procedência do vínculo de chave e os custos observados. Para um negativo, use uma área descartável e um pin de teste adulterado e confirme a rejeição antes de publicar um bruto.
5. O trecho foi exercitado nesta VM somente com uma chave sintética. Ele restaurou a fixture e rejeitou o pin cifrado adulterado sem deixar o arquivo temporário de chave. A auditoria também executou 20 testes locais de criptografia e recibos com chaves sintéticas.
6. O gate exige os três brutos, total de 537.892.900 bytes, os três índices e 58 objetos integralmente autenticados em outra VM, com nenhuma leitura da área local original. Registre tempos de materialização, AEAD, reconstrução e pico de staging. O resultado anterior na mesma VM e a prova sintética bidirecional pertencem a escopos distintos. [Piloto de infraestrutura](../../evidence/phase2-sces-qualification.md)

## Auditoria criptográfica

O envelope usa nonce de 96 bits gerado por `os.urandom` e AES-256-GCM. A AAD autentica versão, comprimento e nonce no cabeçalho, além do contexto com tipo de envelope e SHA-256 esperado do claro. A subchave para nomes opacos é separada da subchave AES. A autenticação do índice exige pins independentes do cifrado e do claro. O restaurador ainda confere o SHA do bruto integral e o comprimento e SHA cifrados de cada objeto.

Uma retentativa deve reutilizar os mesmos bytes cifrados reservados. Selar novamente em outro caminho gera um novo nonce e outro pin que o recibo antigo deve recusar. O estado de confirmação de recibos verifica tamanho e SHA-256 do ciphertext. Para aceitar a confirmação do transporte como autenticada, o operador verifica AEAD e o pin do claro sobre os mesmos bytes de readback antes da confirmação. A restauração integral reexecuta essa autenticação.

A revisão inicial leu somente os cabeçalhos de 61 envelopes e encontrou 61 nonces distintos e zero duplicados ou inválidos. O cabeçalho não carrega ID da chave. O escopo por chave vem do registro operacional de uso da mesma chave dedicada. A evidência cobre envelopes observados. Selagens descartadas e outras áreas precisam de contabilidade própria. Use chave dedicada por época e não compartilhe o master entre SCES e outros clientes que derivem a mesma subchave. Contabilize todas as invocações de AES-GCM, inclusive as não publicadas, segundo o limite aplicável a IVs aleatórios. Preserve chaves de épocas anteriores em custódia separada. A prova de recuperação do cofre permanece pendente. [Limites de AES-GCM](https://csrc.nist.gov/pubs/sp/800/38/d/final)

A auditoria posterior à tentativa de 1 GiB conferiu apenas os cabeçalhos dos 109 envelopes persistidos localmente, incluindo o reservado. Todos os 109 cabeçalhos eram válidos, com 109 inodes e 109 nonces distintos. Nenhuma chave foi lida. O ensaio amplia a amostra, com os mesmos limites de escopo da auditoria inicial. O catálogo para recuperação em VM nova continua limitado aos três artefatos completos do piloto de 500 MiB. [Piloto parcial de 1 GiB](../../evidence/phase2-sces-qualification.md#tentativa-remota-de-1-gib)
