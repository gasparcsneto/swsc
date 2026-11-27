# Drive nativo · Procedimento e fronteiras de qualificação

A conexão nativa demonstrou acesso à pasta privada de testes no contexto do Codex. Uma conexão no ChatGPT é uma identidade de acesso e precisa ser verificada no Codex por operação autorizada. A API de ferramentas desta sessão anunciou as seguintes superfícies. [Evidência](../../evidence/phase2-native-drive.md)

| Operação | Meio e estado observado |
| --- | --- |
| Autenticação e perfil | `get_profile` respondeu. O relatório registra apenas sucesso e ausência de cota. |
| Pasta e metadados | `list_folder_page` no destino exato e `get_file_metadata` por ID. Pasta de produção criada por `create_folder` e verificada por leitura. |
| Upload binário | `upload_file` aceitou caminho absoluto de dois arquivos locais e o ID exato da pasta privada. Gerou IDs novos. |
| Download binário | `fetch` com `download_raw_file=true` e `include_base64=false` retornou referência em três tamanhos do Supervisor. O materializador `download_file` aceitou 1 e 10 MiB e recusou 100 MiB com teto explícito de 32 MiB. |
| Cota e retomada | Quota residual ausente do perfil; nenhuma ação de cota ou de retomada de uma transferência foi exposta no conector desta sessão. |

## Retomada da investigação

- Use apenas o [destino de testes](https://drive.google.com/drive/folders/13sBtp3koDn8w0lSItoqlQUZP2lIH7g-I) e os IDs estáveis registrados. O Supervisor pode recuperar os dois arquivos sintéticos pela conexão nativa e comparar os hashes do recibo fora da sessão do Codex. Preserve os cinco objetos existentes do ensaio. [Recibos](../../benchmarks/native_drive/receipts.json)
- O Modo A já demonstrou ida e volta até 10 MiB. Acima do teto do materializador, aguarde uma operação documentada que entregue o arquivo integral ao workspace. A progressão de 100, 250, 500 MiB e 1 GiB exige esse percurso e margem de espaço. Registre o primeiro limite comprovado e preserve limites da plataforma.
- O Modo B só fica qualificado depois de outra sessão obter uma referência oficialmente acessível e materializar os mesmos bytes com SHA-256 fixado fora do serviço. As referências efêmeras de download ficam fora do GitHub e dos logs. Uma pasta em comum permite intercâmbio por ID no Drive e não estabelece portabilidade do identificador intermediário. [Arquivos na Biblioteca](https://help.openai.com/en/articles/20001052-using-library-to-manage-files-in-chatgpt)
- Caso outra sessão encontre erro explícito de conexão, abra **Configurações → Apps → Google Drive** no workspace correspondente, conecte ou reconecte a conta autorizada e confira que as ações do Drive estão habilitadas. Teste pela mesma pasta exata. O teto do executor e a cota omitida não são erros de consentimento. Preserve senhas e tokens fora do chat e do GitHub. [Configuração oficial](https://help.openai.com/en/articles/10929079-google-drive-app-and-setup-in-chatgpt)

## Fronteira do backend científico

A integração de produção é condicionada à qualificação completa. A estrutura privada vazia do SWSC organiza os destinos e não recebe evidências de campanha enquanto os gates permanecerem abertos. O backend futuro expõe `put`, `get`, `exists`, `verify`, `list`, `recover`, `publish` e `health_check`. Essas operações pertencem à camada de evidências fora do simulador. Uma modalidade nativa usa o agente como operador autorizado de transferências documentadas. O executável Rust recebe arquivos materializados e conferidos, sem depender de API interna do ChatGPT.

Registre SHA-256 fixado, comprimento, versão de envelope, ID estável do Drive e papel de cada objeto em inventário compacto. Objeto cifrado e chave ficam separados. Use o envelope AES-256-GCM e a recuperação de chaves do piloto anterior após qualificá-los no percurso nativo com dados sintéticos. Ao publicar, confira a integridade da recuperação de cada objeto e só então registre o manifesto final. Compare IDs, hashes e versão antes de reutilizar uma cópia. Interrompa em caso de ambiguidade, colisão ou erro. Preserve brutos locais e divergências. Permissões, cifragem, cota, custo e recuperação em outro ambiente exigem evidência própria. [Envelope e chaves](DRIVE.md) · [Índice científico](EFF_INDEX.md) · [Preflight](../../reports/phase2-native-drive-preflight.md)

## Rotas de autenticação e verificação de saldo

A rota prioritária usa a sessão autorizada do plugin. OAuth próprio de escopo drive.file pertence ao plano de contingência com Rclone ou Raspberry Pi. A API oficial oferece consulta de quota via `about.get` para um cliente autorizado. O plugin nativo desta sessão não anuncia essa operação. Use o saldo declarado como âncora, debite gravações pelo ID físico e reconfira com o proprietário antes de ampliar janelas de publicação. Registre proveniência, corte, reserva e divergências. Um saldo contábil é uma projeção sobre essa âncora. [API Drive](https://developers.google.com/workspace/drive/api/reference/rest/v3/about/get) · [Procedimento contábil](../../reports/phase2-sces-preflight.md#controle-operacional-do-saldo)
