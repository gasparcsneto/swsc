# Custódia SCES com acesso exclusivo pelo iPhone

## Estado após a retomada de 2026-12-03

O teste unitário e o ciclo sintético de selagem, ausência de eco e abertura foram confirmados no iSH com o ajuste na espera pelo processo do terminal. A posse da nova RSA-3072 também foi confirmada. A última localização comprovada da chave original foi a VM produtora de uma tarefa excluída. A descrição da VM ativa abaixo é histórica. A transferência real e a recuperação independente seguem condicionadas à origem disponível e à autorização do canal. [Evidência e preparo](../../evidence/2026-12-03-sces-custody-recovery.md)

## Registro anterior à exclusão

A chave original continua na VM produtora em arquivo regular de 32 bytes, modo `0600`. O runtime foi consultado com a instância ativa. Foram observados zero vínculos de segredos, zero variáveis configuradas e ausência de configuração reutilizável associada à instância original. Nenhum segredo foi lido para os ensaios deste incremento. As três rotas abaixo mantêm `B-SCES-RECOVERY` aberto até uma prova independente.

## 1. Personal Vault no Safari

O proprietário pode abrir o [Codex Cloud](https://chatgpt.com/codex/cloud) no Safari, com a mesma conta e workspace, e verificar **Configurações → Codex Cloud → Personal vault**. A interface web é documentada para configuração de ambientes e o fluxo do cofre é oficial. A documentação não garante que o menu esteja disponível em todo iPhone, plano ou workspace. A sessão executora não tem acesso ao Safari do proprietário. Nenhuma configuração foi alterada. [Personal Vault](https://learn.chatgpt.com/docs/environments/cloud-environments#supply-personal-values)

A rota direta de cadastrar `SWSC_SCES_KEY_B64` exige ter os 32 bytes originais sob custódia prévia. A ferramenta de configuração da tarefa aceita um vínculo de variável direta apontando para uma entrada Vault já existente. Ela não importa um arquivo da VM nem recebe o valor pelo chat. Abrir um ambiente novo no Safari não transfere o arquivo local da instância produtora.

O Personal Vault guarda o valor sob a conta do titular e pode limitar seu escopo. A documentação informa que uma variável direta fica visível à tarefa que a recebe. Portanto, a mera disponibilidade de uma entrada `SWSC_SCES_BACKUP_PASSPHRASE` no cofre não estabelece controle exclusivo do titular durante a selagem. Um segredo de rede substituído no proxy HTTPS não entrega seu valor ao programa local. Nesta revisão, a senha de recuperação real permanece fora da tarefa de engenharia. Nenhuma referência Vault foi vinculada.

## 2. Cliente SSH no iOS

O portal gerenciado registra SSH na porta 22. A configuração oficial documenta **Set up SSH** no Codex Desktop, com perfil local e túnel autenticado. Um cliente SSH de iOS por si só não tem o encadeamento de autenticação do portal. Não foi encontrado procedimento oficial para criar e usar esse perfil a partir do iPhone, nem pin SHA-256 confiável do host no executor atual. São requisitos separados. Quando a plataforma oferecer uma rota iOS documentada, confirme o pin por fonte independente, faça uma verificação estrita e só então transfira. O identificador da instância ou o fingerprint da primeira conexão não serve como prova isolada. [Portal SSH oficial](https://learn.chatgpt.com/docs/environments/cloud-environments#preview-an-app-or-connect-over-ssh)

## 3. Backup cifrado no Drive autorizado

O conector confirmou que a pasta autorizada de testes continua privada. O formato candidato foi preparado para execução em ambiente sob controle exclusivo do proprietário, depois que um canal privado oficial entregar a chave original a esse ambiente. O runtime atual não comprovou esse fluxo. Nenhuma senha ou chave original será solicitada no chat, incluída em argumentos de linha de comando ou armazenada no Drive. Um HTTP Preview oficial publica aplicações privadas. Ele não foi qualificado como interface de custódia SCES e não foi usado para receber credenciais. Somente o envelope cifrado pode ser enviado pelo conector, após validação local e com o escopo privado preservado.

| Campo v1 | Valor |
| --- | --- |
| Derivação | Argon2id v0x13, 64 MiB, três iterações, quatro lanes, saída de 32 bytes |
| Salt e nonce | 16 e 12 bytes, respectivamente, gerados separadamente pelo CSPRNG do sistema a cada selagem |
| Cifra | AES-256-GCM com tag de 16 bytes |
| AAD | Cabeçalho binário inteiro, incluindo assinatura, versão, IDs de algoritmo, parâmetros, salt, nonce e SHA-256 do catálogo SCES |
| Payload e tamanho | Chave mestra original de 32 bytes. Envelope fixo de 125 bytes, sem compressão |
| Identidade do objeto | SHA-256 do envelope cifrado completo, fixado em registro independente do objeto |

O perfil usa o segundo conjunto recomendado pelo RFC 9106. Um adversário com cópia do envelope pode testar senhas offline. Use pelo menos 24 caracteres aleatórios gerados por um gerenciador de senhas já disponível, ou equivalente de alta entropia. O utilitário só valida o tamanho de 24 a 512 bytes. A senha é a sequência UTF-8 entregue pelo cofre, sem normalização. Utilize a mesma sequência na restauração. Parâmetros e tamanhos desconhecidos são rejeitados antes da KDF. O contexto liga o backup ao catálogo selecionado. A restauração só pode demonstrar que a chave recuperada é a original ao autenticar os artefatos correspondentes. [Argon2id](https://www.rfc-editor.org/rfc/rfc9106.html#section-7.4) · [AES-GCM](https://csrc.nist.gov/pubs/sp/800/38/d/final)

O utilitário `tools/sces_key_backup.py` usa `cryptography` com suporte a Argon2id, verificado com versão 50.0.0 no runtime atual. O protótipo aceita entrada local sem eco com `--password-tty`, via `getpass` da biblioteca padrão Python. Ele recusa o fallback que exibiria a senha. Também aceita a variável privada preexistente `SWSC_SCES_BACKUP_PASSPHRASE` em ambiente isolado de titular, para um mecanismo local de injeção previamente aprovado. Desative rastreamento e despejos de ambiente. O programa desabilita core dumps, retira a entrada do próprio mapa de ambiente e nunca faz subprocessos. Retirar a entrada no processo não revoga acesso de outros processos da tarefa. Uma variável direta na tarefa de engenharia não satisfaz o escopo de custódia atual. O utilitário grava com modo `0600` em diretório privado de titular validado e recusa sobrescrita. No fluxo de restauração, use um diretório temporário privado em RAM ou armazenamento cifrado.

### Aceitação da rota

1. Comprove um canal privado oficial para a chave original chegar a um ambiente sob controle exclusivo do titular, e um mecanismo privado oficialmente suportado para o titular fornecer a senha somente nesse ambiente. Verifique apenas a disponibilidade, sem ler valores no diagnóstico.
2. Execute, no ambiente do titular, `seal --source ARQUIVO_ORIGINAL --output NOVO_ENVELOPE --catalog-sha256 PIN_CATALOGO` em diretório `0700`. Preserve o arquivo original. Calcule o SHA-256 do envelope. Confirme que o único caminho oferecido ao conector é o envelope cifrado.
3. Publique esse envelope na pasta privada autorizada, sem modificar suas permissões. Releia pelo ID exato e confirme tamanho e SHA-256. Preserve a âncora do SHA-256 em registro independente e a referência remota em custódia privada. A senha permanece no cofre ou sob custódia exclusiva do titular.
4. Em ambiente autorizado distinto, recupere o envelope somente do Drive e forneça a mesma senha somente pelo mecanismo privado oficial. Execute `open --source ENVELOPE_RECUPERADO --output NOVA_CHAVE_PRIVADA --catalog-sha256 PIN_CATALOGO --ciphertext-sha256 PIN_ENVELOPE`. Em caso de falha, preserve os originais, o backup candidato e os recibos.
5. Aplique a chave recuperada na prova do catálogo de 500 MiB. Autentique os três manifestos e 58 partes e recomponha os três brutos, 537.892.900 bytes, verificando o SHA-256 de cada bruto contra a âncora. Exija ambiente distinto, CAS vazio, sem cache ou SQLite da origem. Registre apenas contagens, hashes dos artefatos e o resultado. [Handoff de recuperação](SCES-COLD-HANDOFF.md)

### Estado e ação mínima

A biblioteca, o formato e a rejeição de corrupção, senha incorreta, truncamento, âncora incorreta, sobrescrita e ausência de vínculo foram exercitados com dados sintéticos. Processos separados foram usados na mesma VM. Nenhum backup com a chave original foi produzido ou publicado. Nenhuma recuperação independente foi executada.

No iPhone, confira primeiro se o **Personal Vault** está disponível no Safari. Se o cofre não importar a chave original, a menor ação para a rota do Drive é qualificar o terminal local descrito abaixo e enviar somente a chave pública de transporte e seu fingerprint. Se o iPhone não permitir essa rota, mantenha a tarefa original acessível e consulte o suporte oficial sobre exportação privada compatível com iOS. Informe apenas a disponibilidade ou o impedimento, sem enviar valores secretos. [Ajuda oficial do Codex Cloud](https://help.openai.com/en/articles/20001545-using-codex-cloud)

### Rota sem Vault por meio de criptografia local no iPhone

O [iSH](https://ish.app/) oferece um terminal Linux local gratuito pela [App Store](https://apps.apple.com/us/app/ish-shell/id1436902243). Ele usa uma distribuição Alpine em x86. A disponibilidade depende do iOS e do catálogo do titular. O App Store registra Alpine 3.14 na série enviada com o aplicativo. Essa base está fora de suporte e serve somente para preparar o ambiente novo. Se necessário, use **Settings → Filesystems → Import** para importar um Mini Root Filesystem x86 de versão suportada e selecione-o para iniciar sem substituir o sistema existente. Valide o SHA-256 do arquivo baixado contra a publicação do Alpine e mantenha os repositórios assinados da versão efetivamente iniciada. Alpine 3.23 x86 tem os pacotes no repositório main e é candidato. Antes de criar material de produção, confirme que o terminal suporta entrada local sem eco e que os pacotes suportam o teste sintético. Não mude o sistema de pacotes para contornar uma incompatibilidade. O titular relatou o preflight funcional no iPhone com Alpine 3.23.8 x86, OpenSSL 3.5.9, Python 3.12.16 e cryptography 46.0.7. Argon2id e AES-256-GCM passaram segundo seu relato. O ensaio de ponta a ponta no iPhone segue pendente. [Versão e suporte do iSH](https://github.com/ish-app/ish/wiki/iSH-Alpine-Release-Issues) · [Importação no iSH](https://github.com/ish-app/ish/wiki/Install-%26-Activate-Alternate-Filesystems) · [Alpine x86 e hashes publicados](https://dl-cdn.alpinelinux.org/alpine/v3.23/releases/x86/) · [Pacote Alpine x86](https://pkgs.alpinelinux.org/package/v3.23/main/x86/py3-cryptography) · [Entrada sem eco no Python](https://docs.python.org/3/library/getpass.html)

No iSH, instale via repositórios oficiais se os pacotes ainda não estiverem disponíveis:

```sh
apk add openssl python3 py3-cryptography
openssl version
python3 -c 'from cryptography.hazmat.primitives.kdf.argon2 import Argon2id; print("Argon2id disponível")'
```

Em diretório privado de uso exclusivo, gere um par RSA temporário para **transporte**. Digite a senha da chave privada apenas no prompt local do OpenSSL. Ela é distinta da senha do backup definitivo.

```sh
(
  set -eu
  set -o pipefail
  umask 077
  mkdir -m 700 "$HOME/swsc-receptor"
  cd "$HOME/swsc-receptor"
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 \
    -aes-256-cbc -out receptor-privado.pem
  openssl pkey -in receptor-privado.pem -pubout -out receptor-publico.pem
  openssl pkey -pubin -in receptor-publico.pem -outform DER | sha256sum
)
```

Compartilhe com o agente somente `receptor-publico.pem` e seu SHA-256 público. O arquivo a anexar é o que foi criado com o argumento `-pubout` e se chama `receptor-publico.pem`. Mantenha o arquivo privado cifrado e ambas as senhas no iPhone. O agente verifica o pin e testa posse enviando primeiro um desafio aleatório de 32 bytes cifrado por canal oficial autorizado. Enquanto a gravação no Drive permanecer em pausa, a conversa autenticada pode entregar somente o envelope sintético cifrado. O agente informa previamente apenas o SHA-256 do envelope. O titular decifra o desafio por pipe para `sha256sum` e informa o digest nessa conversa autenticada. O agente compara ao digest esperado, que fica retido até receber a resposta. Antes de passar à chave original, valide também o ciclo completo v1 com a fixture sintética nesse iPhone. No checkout verificado, use `python3 -B -m unittest discover -s tests -p sces_key_backup_test.py` para a primeira prova de biblioteca e registre o resultado. A qualificação para produção ainda exige a resposta ao desafio, o teste de ponta a ponta no iSH e comprovação da rota autorizada de recuperação. Consulte o teste de terminal abaixo.

Após a prova, a VM pode cifrar os 32 bytes originais para o receptor verificado usando RSA-OAEP com SHA-256 e MGF1/SHA-256. Esse envelope temporário permite transferir a chave pelo Drive sem entregá-la em claro. Confirme antes do envio que a pasta privada autorizada abrange esse objeto de transporte temporário. Verifique o SHA-256 do envelope recebido contra um recibo publicado fora do Drive, por exemplo nesta conversa autenticada, antes de abri-lo. RSA-OAEP não autentica o remetente. Obtenha todo o código e seus módulos importados no mesmo SHA aprovado pelo GitHub autorizado e use o [provedor oficial do iSH em Arquivos](https://github.com/ish-app/ish/wiki/View-iSH-files-in-Files-App) para copiar apenas código e envelopes cifrados. Guarde o PEM privado dentro do sandbox local e evite exportar ou sincronizar a árvore de chaves. Na pasta privada `$HOME/swsc-receptor`, defina `SWSC` como o caminho absoluto do checkout verificado e `PIN_CATALOGO` como o SHA-256 fixado no handoff. Em um shell com `pipefail`, o iPhone envia os bytes recuperados somente por pipe ao aplicativo de backup:

```sh
(
  set +x
  set -eu
  set -o pipefail
  umask 077
  openssl pkeyutl -decrypt -inkey receptor-privado.pem -in transporte.oaep \
    -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 -pkeyopt rsa_mgf1_md:sha256 |
    python3 -B "$SWSC/tools/sces_key_backup.py" seal --source - \
      --output "$PWD/swsc-backup.sceskb" --catalog-sha256 "$PIN_CATALOGO" --password-tty
)
```

Forneça a senha de recuperação exclusivamente no prompt local sem eco. Só publique o `swsc-backup.sceskb` definitivo se o comando completo retornar código zero, incluindo ambos os estágios do pipe, e valide o readback por hash no destino privado. Se algum estágio falhar, preserve os artefatos e separe a saída que ficou sem confirmação. O formato definitivo permanece Argon2id e AES-256-GCM. Guarde a senha de recuperação separadamente. Nenhuma senha ou chave privada precisa atravessar o chat ou entrar no Codex. A identidade do destinatário vem da chave pública confirmada, e a integridade do transporte vem do pin publicado e do desafio. A recuperação do backup e a autenticação das evidências precisam de confirmação independente antes de encerrar o gate. [OpenSSL pkeyutl](https://docs.openssl.org/3.5/man1/openssl-pkeyutl/)

O transporte RSA-OAEP, a passagem dos 32 bytes por pipe, a interação de senha sem eco em PTY e a abertura v1 em processo separado passaram em Linux com material sintético. O ensaio não usou o iPhone nem a chave original.

### Teste versionado do terminal no iPhone

Obtenha o checkout ou ZIP da revisão submetida pelo GitHub autorizado, preserve a estrutura de pastas e execute os comandos abaixo na raiz do repositório dentro do iSH. Esses testes usam apenas a biblioteca padrão Python e a dependência `cryptography` já instalada. Eles não requerem Rust, Drive ou o certificado do titular.

```sh
python3 -B -m unittest discover -s tests -p 'sces_key_backup_test.py'
python3 -B benchmarks/sces/iphone_backup_smoke.py
```

O teste de terminal entrega uma chave fictícia de 32 bytes por pipe, usa uma senha de fixture no PTY sem interação do titular, grava o envelope v1 de 125 bytes e recupera a fixture por um processo novo. Confere o hash do envelope, a igualdade dos 32 bytes, modo 0600 e ausência de eco. O teste imprime um JSON de resultado sem chave nem senha. Se o iSH recusar o terminal privado ou outro requisito, registre somente o resultado genérico e mantenha o gate aberto. O teste unitário cobre adulteração, senha incorreta, formato desconhecido, pin divergente e sobrescrita. Ambos passaram no Linux x86_64 local com Python 3.12.14 e cryptography 50.0.0. O resultado do iPhone precisa ser obtido no dispositivo. [Teste de terminal](../../benchmarks/sces/iphone_backup_smoke.py) · [Testes unitários](../../tests/sces_key_backup_test.py)

Não houve despesa adicional. Permanecem abertos os gates de custódia, recuperação independente e Fase 2.6.
