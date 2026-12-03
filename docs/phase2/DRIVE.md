# P2-DURABLE · Google Drive e recuperação pelo Raspberry Pi

O proprietário disponibilizou uma capacidade nominal de 5 TB para avaliação. A configuração e os testes remotos deste runbook estão suspensos até esclarecer com o Google a admissibilidade de arquivar conteúdo produzido pelo SWSC. Os passos abaixo ficam como referência condicional, e a bancada local continua elegível. B-REGEN-DURABLE, B-P2-6-CAP e a Fase 2.6 permanecem bloqueados. [Avaliação de escopo e fontes oficiais](../../reports/phase26-independent-storage.md) · [Impedimentos](../../BLOCKERS.md)

## Acesso mínimo e capacidade

Use OAuth de usuário com apenas `drive.file`, um remoto rclone dedicado e uma pasta privada criada por esse mesmo aplicativo OAuth. O escopo permite trabalhar com objetos específicos acessíveis à aplicação. A opção `root_folder_id` fixa a raiz operacional do remoto. O ID de uma pasta criada na interface web, sozinho, não autoriza o aplicativo a acessá-la. Faça novo consentimento com `drive.file`. Os campos da configuração e o ID da raiz não atestam os escopos de um token emitido anteriormente. Preserve o mesmo cliente OAuth e a mesma conta autorizada durante restaurações. Mantenha a pasta sem compartilhamento por link e sem outros escritores. O perfil atual é uma pasta privada no Meu Drive escopada pelo cliente OAuth. A configuração de unidade compartilhada requer validação própria. [Escopos oficiais](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Backend rclone](https://rclone.org/drive/)

Use um projeto OAuth com **Standard Tier** verificado e sem ativar faturamento ou ampliação de plano. A documentação atual do Google identifica esse tier como sem cobrança no Google Cloud. Verifique a política vigente antes de ativar em produção, inclusive a exigência publicada para uso de MCP por agentes a partir de 1º de fevereiro de 2027 e o início previsto de cobrança no Scaled Tier em 1º de abril de 2027. O proprietário pode executar manualmente o runbook no Pi como alternativa ao ambiente Cloud. O Pi não deve intermediar comandos de agente para contornar uma exigência aplicável de MCP. Confira o enquadramento da conta e as regras em vigor na data da ativação. [Tiers do Google Workspace](https://developers.google.com/workspace/guides/quota-usage-tiers) · [Cotas da API](https://developers.google.com/workspace/drive/api/guides/quotas)

`about.get` aceita `drive.file`. Consulte a cota com a própria identidade restrita. Aplique a capacidade líquida informada pelo provedor e a reserva do proprietário, considerando dados dos outros serviços, lixeira, uso concorrente e possíveis limites administrativos adicionais. `storageQuota.limit` pode faltar e conta organizacional pode informar valores compartilhados. Uma resposta incompleta ou erro deixa a cota indeterminada. O limite anunciado de 5 TB por arquivo binário é independente da cota efetiva. O teto publicado de 750 GB de upload por dia inclui cópias e aplica-se a usuários Workspace. Aplique-o somente se confirmado para a conta em questão. A documentação também distingue cotas de requisições e uma futura cota por projeto de 1 TiB/dia de saída, ainda descrita como não aplicada. O saldo de upload/download da conta requer evidência própria. [Consulta de cota](https://developers.google.com/workspace/drive/api/reference/rest/v3/about/get) · [Campos da cota](https://developers.google.com/workspace/drive/api/reference/rest/v3/about) · [Tipos e tamanhos de arquivo](https://support.google.com/drive/answer/37603) · [Cotas da API](https://developers.google.com/workspace/drive/api/guides/quotas)

## Configuração pelo proprietário

1. Em uma máquina sob controle do proprietário, crie um diretório privado fora do checkout, com modo `0700`. Use configuração rclone dedicada, com modo `0600`. O adaptador espera uma configuração INI local legível com uma única seção `swsc`. A criptografia da configuração pelo próprio rclone fica fora do adaptador. Proteja o arquivo e seu diretório pelo acesso exclusivo ao host, ao usuário e ao sistema de arquivos. Confira a origem do binário rclone e a versão. No caso de cliente próprio, use credencial OAuth de tipo aplicativo para computador, em projeto Standard Tier, com Drive API habilitada e consentimento autorizado para a conta. O cliente e o token devem corresponder ao escopo da pasta.
2. Abra `rclone --config "$CONFIG" config` no terminal privado, configure o remoto `swsc` com tipo `drive` e escopo literal `drive.file`. Use o navegador da máquina do proprietário para o consentimento. Para autorizar diretamente em máquina sem navegador, escolha a opção sem autoautenticação e use no computador com navegador **o comando `rclone authorize` que o prompt mostrar**, preservando as opções do cliente e do escopo. O resultado contém credenciais. Introduza-o só no prompt privado de configuração, sem cópia em chat, logs ou histórico. Se usar a rota de copiar a configuração, transfira o arquivo completo por canal privado autorizado para diretório `0700` no host escolhido. A cópia local precisa permitir atualização pelo rclone para renovar o token. [Configuração headless](https://rclone.org/remote_setup/) · [OAuth para aplicativos instalados](https://developers.google.com/identity/protocols/oauth2/native-app)
3. Com o consentimento de escopo mínimo conferido, crie no remoto recém-configurado uma pasta dedicada com nome exclusivo que nunca foi usado. Obtenha o ID da pasta listando a raiz e confirmando que há uma única entrada com esse nome. Use a configuração avançada `root_folder_id` com o ID confirmado. Faça a listagem e a alteração só no terminal privado. O exemplo supõe um ID já conferido pelo proprietário. [Raiz do remoto](https://rclone.org/drive/#root-folder-id) · [Listagem JSON](https://rclone.org/commands/rclone_lsjson/)

```sh
umask 077
CONFIG="$HOME/.config/swsc-drive/rclone.conf"
mkdir -p -- "$(dirname "$CONFIG")"
chmod 700 -- "$(dirname "$CONFIG")"
rclone --config "$CONFIG" config
chmod 600 -- "$CONFIG"
rclone --config "$CONFIG" mkdir 'swsc:SWSC-Archive-IDENTIFICADOR-EXCLUSIVO'
rclone --config "$CONFIG" lsjson --dirs-only swsc:
rclone --config "$CONFIG" config update swsc root_folder_id "$FOLDER_ID" \
  config_refresh_token=false >/dev/null
chmod 600 -- "$CONFIG"
rclone --config "$CONFIG" lsf --max-depth 1 swsc:
```

Se o teste com a raiz definida falhar, verifique se a pasta foi criada com o cliente OAuth que fez o consentimento e se o token e o ID correspondem à mesma conta. Repita a autenticação com o escopo mínimo, quando necessário. Continue apenas com a raiz exclusiva validada. Um aplicativo externo com estado de publicação `Testing` normalmente recebe refresh token que expira em sete dias para o escopo do Drive. A operação de longa duração exige verificar prazo, política da organização, renovação e recuperação da autorização sem ampliar o escopo. [Expiração e revogação](https://developers.google.com/identity/protocols/oauth2#expiration) · [Reconexão rclone](https://rclone.org/commands/rclone_config_reconnect/)

4. Gere uma chave de arquivo de exatamente 32 bytes aleatórios por acervo. Conserve essa chave em arquivo regular privado com modo `0600`, fora do repositório, e mantenha uma cópia de recuperação offline em local distinto da configuração OAuth. Use somente canal autorizado para disponibilizar a chave ao usuário do adaptador. O Drive recebe objetos cifrados. A perda da chave impede restaurar as evidências. Guarde o procedimento de acesso e a revisão do software junto ao inventário, sem registrar conteúdo dos segredos.

```sh
umask 077
KEY="$HOME/.config/swsc-drive/archive.key"
python3 - "$KEY" <<'PY'
import os
import secrets
import sys

with open(sys.argv[1], "xb") as target:
    target.write(secrets.token_bytes(32))
    target.flush()
    os.fsync(target.fileno())
PY
```

No Codex Cloud, confirme que a configuração e a chave podem ser provisionadas por mecanismo privado aprovado no ambiente. Use um caminho fora do checkout, com acesso exclusivo do processo, e preserve um original recuperável fora da VM. No ensaio anônimo, o shell padrão não alcançou o proxy. Uma nova sonda sem segredos pela via de rede autorizada recebeu HTTP 200 na descoberta OIDC, 401 em `about` e 404 em um GET no endpoint de token, que usa POST para a troca OAuth. Isso confirma contato com os endpoints nessa via. OAuth, autorização de escrita, escopo, raiz e recuperação de outro ambiente têm verificações próprias. Evite usar logs, linha de comando, variáveis versionadas ou GitHub para segredos. [Retomada operacional](../../HANDOFF.md)

## Sonda autorizada de transferência

Comece com um arquivo sintético associado a um SHA-256 calculado antes da primeira transferência. Use um arquivo de mais de 32 MiB para exercitar partes múltiplas. Registre o SHA por um meio independente da pasta Drive. Defina um teto local de transferência em bytes para cada comando, dentro da cota acordada. O teto local e a estimativa de payload são independentes da medição de todo o tráfego, das tentativas internas e dos limites da conta.

```sh
# Caminhos privados já criados para o teste.
CONFIG="$HOME/.config/swsc-drive/rclone.conf"
KEY="$HOME/.config/swsc-drive/archive.key"
rclone --config "$CONFIG" about swsc: --json
python3 tools/drive_archive.py --config "$CONFIG" --remote swsc: quota

SHA="$(sha256sum -- "$PILOT" | cut -d' ' -f1)"
python3 tools/drive_archive.py --config "$CONFIG" --remote swsc: --key "$KEY" \
  --max-transfer "$BYTE_BUDGET" put --source "$PILOT" --sha256 "$SHA" \
  --reserve-bytes "$RESERVE_BYTES"
python3 tools/drive_archive.py --config "$CONFIG" --remote swsc: --key "$KEY" \
  --max-transfer "$BYTE_BUDGET" get --sha256 "$SHA" --output "$RESTORED"
python3 tools/drive_archive.py --config "$CONFIG" --remote swsc: --key "$KEY" \
  --max-transfer "$BYTE_BUDGET" audit --sha256 "$SHA"
python3 tools/drive_archive.py --config "$CONFIG" --remote swsc: --key "$KEY" \
  --max-transfer "$BYTE_BUDGET" index --sha256 "$SHA"
printf '%s  %s\n' "$SHA" "$RESTORED" | sha256sum -c -
```

Se `quota` responder sem espaço livre, `put --available-bytes` pode usar um valor efetivo verificado por fonte independente. Quando a cota retornar o espaço livre, o adaptador usa o menor dos valores informados. O argumento não substitui autenticação nem corrige falha na consulta. `--reserve-bytes` deixa espaço fora do orçamento do artefato. Confirme o orçamento tanto para os objetos cifrados quanto para a restauração bruta em diretório privado já existente. O comando `index` descriptografa o manifesto para leitura local. Trate sua saída como metadado de evidência. A deduplicação valida o manifesto e relê todas as partes para conferir o SHA-256 integral. O comando `audit` faz essa conferência sem precisar do arquivo fonte local.

A unidade de recuperação entre invocações é a parte lógica verificada. O upload relê a fonte e confere as partes no remoto. O download retoma no mesmo caminho com o staging privado preservado. Outra VM sem esse staging começa o download do zero. As partes de até 32 MiB brutos limitam a área temporária e o trabalho perdido após uma interrupção. O orçamento contabiliza o artefato inteiro e o tráfego de verificação, sem usar partes para contornar cotas ou termos. Compressão lossless ocorre antes da cifra autenticada AES-GCM. Identificadores opacos vinculam os objetos sem expor o SHA bruto como nome. O leitor aceita a publicação somente depois de encontrar o manifesto cifrado de conclusão e validar partes, integridade e o SHA a partir da referência independente. Um prefixo de transferência por si só não publica o resultado. Nomes no Drive podem repetir. Mantenha um escritor autorizado por pasta e pare em caso de ambiguidade, quota, erro de autenticação ou falha de integridade. Observe tentativas limitadas e backoff do cliente diante de limitação transitória. [Upload retomável](https://developers.google.com/workspace/drive/api/guides/manage-uploads) · [Cotas e backoff](https://developers.google.com/workspace/drive/api/guides/quotas)

A validação de entrada em operação deve manter o artefato sintético original e registrar o que segue.

- Quota efetiva em bytes, estimativa de espaço reservado, categoria da conta e inexistência de custo adicional. Registre só metadados agregados que o proprietário liberar.
- Upload interrompido entre partes verificadas, retomada em outro processo, deduplicação de conteúdo idêntico, tempo e bytes usados na verificação. Comprove que o manifesto de conclusão aparece após a integridade do conjunto.
- Download interrompido em destino privado, retomada, verificação do SHA completo e preservação de destino já existente. O teste de corrupção pode usar uma cópia controlada local.
- Download em segunda sessão ou máquina, com área de trabalho limpa, chave e OAuth recuperados por seus procedimentos independentes e SHA fornecido fora do Drive. Confirme também recuperação de receitas, manifestos de campanha, índice e referência externa do checkpoint. Registre intervalos, bytes de staging, duração, erros, revisão do software e versões.
- Custo de upload, leitura de verificação e auditoria sob o limite verificado. Repita em lote sintético representativo antes de reconsiderar B-REGEN-DURABLE. Mesmo após esse gate, B-P2-6-CAP depende do orçamento atualizado e dos demais critérios científicos. [Preflight v3](../../reports/phase2-eff-preflight.md)

## Raspberry Pi 4B como alternativa operacional

Use o Pi e a mídia já disponíveis, com Raspberry Pi OS e as dependências compatíveis comprovadas antes da prova. Em conta de serviço local sem privilégios administrativos, confira arquitetura, versão do sistema, espaço livre no volume de staging e relógio. Use uma revisão fixada do SWSC e a configuração rclone privada. Prefira uma sessão SSH autenticada na rede autorizada, com host verificado e sem expor um serviço novo à internet. Configure OAuth no computador do proprietário ou diretamente pelo fluxo headless descrito acima. Grave a chave separadamente. [Acesso remoto do Raspberry Pi](https://www.raspberrypi.com/documentation/computers/remote-access.html) · [Rclone headless](https://rclone.org/remote_setup/)

```sh
uname -m
python3 --version
python3 -c 'from cryptography.hazmat.primitives.ciphers.aead import AESGCM'
rclone version
zstd --version
df -B1 -- "$STAGING"
```

Use Python 3.11+ com `cryptography`, Zstandard CLI e rclone verificados no equipamento. Transfira dados de teste ou evidências autorizadas do produtor para a área privada do Pi por canal autenticado, com SHA externo. Execute o mesmo fluxo `quota`, `put`, `get` e `audit`. Para mudar de escritor, encerre a atividade do primeiro host antes de iniciar no segundo. Para prova de recuperação, use outro diretório e outro processo sem cópia prévia da saída. Se Cloud e Pi estiverem disponíveis segundo as regras do provedor, faça uma prova cruzada autorizada. Registre a origem de cada medida e o estado da chave/configuração sem segredos. Uma execução local ou no Pi não mede automaticamente largura de banda, disponibilidade ou custos da conta no Codex Cloud.

## Contingência de transporte do SCES v1 no Pi existente

A rota de contingência transporta envelopes SCES já cifrados e mantém o formato, os pins e os recibos do SCES. O procedimento desta seção prepara a avaliação. A configuração externa depende de necessidade confirmada, autorização da identidade Google, Standard Tier sem custo adicional, saldo após reserva, limites aplicáveis e disponibilidade do Pi instalado. O fluxo anterior de `drive_archive.py` continua como prova separada de P2-DURABLE. [SCES](SCES.md) · [Preflight](../../reports/phase2-sces-preflight.md)

1. Fixe uma raiz privada criada pela identidade OAuth autorizada. Use um único escritor e um novo livro de recibos para a raiz de contingência. Mantenha o processo Rclone sem a chave AES. Confirme espaço privado para o spool no Pi e preserve uma origem independente para as âncoras. Registre saldo e reserva, limites, versão efetiva do Rclone e o teto de bytes por invocação.
2. Liste a raiz por título opaco e ID antes de cada envio. Se houver uma cópia, readback pelo destino inequívoco e autentique o SHA-256, comprimento e AEAD do envelope reservado antes de aceitar. Se houver múltiplas correspondências ou dados divergentes, interrompa essa janela. Para um objeto comprovadamente ausente, uma invocação de transporte por arquivo pode usar o comando abaixo. [Rclone copyto](https://rclone.org/commands/rclone_copyto/) · [Opções](https://rclone.org/flags/)

```sh
env -u SWSC_SCES_KEY_B64 rclone --config "$sces_rclone_conf" copyto \
  "$sces_sealed_path" "swsc:objects/$sces_opaque_name" \
  --ignore-existing --transfers 1 --checkers 1 \
  --retries 3 --low-level-retries 1 --max-transfer "${sces_call_byte_budget}B" \
  --cutoff-mode HARD
```

3. Reliste e recupere em área privada nova para validar o SHA-256 reservado. Um retorno zero pode indicar um objeto ignorado. Confirme a AEAD e a associação ao recibo antes de publicar. Se a cópia estiver em outra raiz ou tiver novos IDs, forme o índice com os IDs verificados dessa rota após confirmar todos os segmentos. Preserve o manifesto e o livro de recibos da rota original para auditoria.
4. Primeiro qualifique uma fixture sintética em escopo autorizado. Interrompa e retome, confirme identidade e bytes, teste recusa de divergência e demonstre recuperação em ambiente autorizado com chave sob custódia separada. Em seguida, meça um controle representativo, reinício, tempo, throughput, quota, staging, auditoria e custo. O Pi como transporte não muda o gate de recuperação em VM distinta.

No ensaio estritamente local com Rclone `v1.60.1-DEV`, `copyto --immutable --checksum` substituiu um destino sintético de mesmo tamanho. O percurso com `--ignore-existing` preservou o destino nesse caso, embora tenha retornado zero. O SHA-256 detectou o conflito e um round-trip local preservou bytes exatos. A lição para o roteiro é verificar listagem, integridade e efeito antes de confirmar. Esses ensaios usaram apenas o backend local e nenhum OAuth, Pi ou configuração externa.
