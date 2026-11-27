# Custódia SCES com acesso exclusivo pelo iPhone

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

O utilitário `tools/sces_key_backup.py` usa `cryptography` com suporte a Argon2id, verificado com versão 50.0.0 no runtime atual. O protótipo consome apenas a variável privada preexistente `SWSC_SCES_BACKUP_PASSPHRASE`. Para produção, use apenas um ambiente isolado sob controle exclusivo do proprietário e uma injeção por mecanismo privado oficialmente suportado. Desative rastreamento e despejos de ambiente. O programa desabilita core dumps, retira a entrada do próprio mapa de ambiente e nunca faz subprocessos. Retirar a entrada no processo não revoga acesso de outros processos da tarefa. Uma variável direta na tarefa de engenharia não satisfaz o escopo de custódia atual. O utilitário grava com modo `0600` em diretório privado de titular validado e recusa sobrescrita. No fluxo de restauração, use um diretório temporário privado em RAM ou armazenamento cifrado.

### Aceitação da rota

1. Comprove um canal privado oficial para a chave original chegar a um ambiente sob controle exclusivo do titular, e um mecanismo privado oficialmente suportado para o titular fornecer a senha somente nesse ambiente. Verifique apenas a disponibilidade, sem ler valores no diagnóstico.
2. Execute, no ambiente do titular, `seal --source ARQUIVO_ORIGINAL --output NOVO_ENVELOPE --catalog-sha256 PIN_CATALOGO` em diretório `0700`. Preserve o arquivo original. Calcule o SHA-256 do envelope. Confirme que o único caminho oferecido ao conector é o envelope cifrado.
3. Publique esse envelope na pasta privada autorizada, sem modificar suas permissões. Releia pelo ID exato e confirme tamanho e SHA-256. Preserve a âncora do SHA-256 em registro independente e a referência remota em custódia privada. A senha permanece no cofre ou sob custódia exclusiva do titular.
4. Em ambiente autorizado distinto, recupere o envelope somente do Drive e forneça a mesma senha somente pelo mecanismo privado oficial. Execute `open --source ENVELOPE_RECUPERADO --output NOVA_CHAVE_PRIVADA --catalog-sha256 PIN_CATALOGO --ciphertext-sha256 PIN_ENVELOPE`. Em caso de falha, preserve os originais, o backup candidato e os recibos.
5. Aplique a chave recuperada na prova do catálogo de 500 MiB. Autentique os três manifestos e 58 partes e recomponha os três brutos, 537.892.900 bytes, verificando o SHA-256 de cada bruto contra a âncora. Exija ambiente distinto, CAS vazio, sem cache ou SQLite da origem. Registre apenas contagens, hashes dos artefatos e o resultado. [Handoff de recuperação](SCES-COLD-HANDOFF.md)

### Estado e ação mínima

A biblioteca, o formato e a rejeição de corrupção, senha incorreta, truncamento, âncora incorreta, sobrescrita e ausência de vínculo foram exercitados com dados sintéticos. Processos separados foram usados na mesma VM. Nenhum backup com a chave original foi produzido ou publicado. Nenhuma recuperação independente foi executada.

No iPhone, abra a tarefa original e confira a presença de **Personal Vault** no Safari, sem inserir a senha de recuperação na tarefa. O cofre só resolve a custódia direta se um canal oficial permitir recuperar o arquivo original ou importar a chave de modo privado. Até confirmar essa capacidade, mantenha a tarefa original acessível e solicite ao suporte oficial um canal de exportação privado compatível com iOS e com autenticação do host quando aplicável. Informe apenas a disponibilidade do controle ou o impedimento, sem enviar valores. [Ajuda oficial do Codex Cloud](https://help.openai.com/en/articles/20001545-using-codex-cloud)

Não houve despesa adicional. Permanecem abertos os gates de custódia, recuperação independente e Fase 2.6.
