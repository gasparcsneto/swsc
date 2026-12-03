# Incidente de custódia SCES · 2026-12-03

Base integrada `f0de06b25c091acec083a9c1a691130f0678e03a` (PR #68). O proprietário informou a exclusão das tarefas Cloud anteriores e a geração de outro par RSA-3072 no iSH. O PR #65 registra a autenticação histórica com a chave mestra original na VM produtora. Os PRs #66–#68 registram a rota móvel candidata, a matriz de liberação e o teste de terminal. O desafio anterior fica supersedido. A prova de posse do novo par foi verificada na conversa autenticada.

## Recuperabilidade

O registro anterior identifica a VM produtora como última localização verificada da chave SCES de 32 bytes. Não há vínculo Vault observado na origem ou backup persistente verificado. A instância atual é distinta, sem vínculos de segredos ou variáveis observados. A documentação oficial exclui restauração de chats Codex apagados e descreve workspaces separados para tarefas novas. Não foi identificada rota oficial para recuperar o arquivo local a partir da tarefa excluída. Uma cópia preexistente sob controle do proprietário, se descoberta, ainda pode ser testada contra o catálogo original. A chave RSA nova serve ao transporte e não deriva a chave SCES original. [Exclusão de chats Codex](https://help.openai.com/en/articles/20001333-archiving-and-deleting-codex-chats-in-the-chatgpt-app) · [Workspaces Cloud](https://help.openai.com/en/articles/20001545-using-codex-cloud) · [Handoff histórico](../docs/phase2/SCES-COLD-HANDOFF.md)

OpenSSL validou a chave pública RSA de 3.072 bits, expoente 65537 e SHA-256 DER SPKI `1c4b270c47a138da85a43e0ea2e2a68b3e3bd3e2fe349197940616b6a20fc03d`. Desafio novo de 32 bytes aleatórios, RSA-OAEP SHA-256 e MGF1 SHA-256, com envelope de 384 bytes. O digest esperado fica em recibo privado da tarefa atual. O titular devolveu o digest na conversa autenticada. A comparação com o recibo privado da tarefa de origem confirmou igualdade exata. A prova cobre somente a posse da chave privada correspondente. O primeiro smoke no iPhone falhou com a mensagem genérica do script.

## Execução sintética no iPhone

Captura da sessão iSH enviada pelo titular. O script remontado passou no SHA-256, os sete arquivos da revisão `5ecbcd1dff87d9ffa4a6147595a207230f436b9f` passaram em seus SHA-256 e o teste unitário terminou com 5 de 5 em 102,099 s. O teste de terminal terminou com a mensagem genérica de falha. A captura não registra a exceção ou a etapa. Para diagnóstico, invocar `main()` por `runpy.run_path` na mesma revisão expõe o traceback sem modificar o script, os controles ou as fixtures. Essa invocação passou no Linux. No iSH, a repetição mostrou `TimeoutError` na leitura final do PTY durante `seal` (linhas 109, 79 e 59), depois de o teste reconhecer os dois prompts e enviar as respostas sintéticas. O teste original espera EOF antes de consultar `waitpid`, portanto a captura não revela se o filho já havia terminado. Um diagnóstico em memória consulta `waitpid` enquanto drena a saída, registra o código de saída e a observação de EOF e conserva os critérios de confirmação do processo, ausência de eco, tamanho do envelope, recuperação e modo 0600. Passou no Linux e no iSH. A captura do iPhone registra código de saída 0 e EOF observado para `seal` e `open`, 32 bytes sintéticos na entrada e na restauração, envelope de 125 bytes e `no_echo: true`. A execução terminou em 20,151 s com Python 3.12.16, cryptography 46.0.7 e i686. O resultado no iPhone usa o ajuste em memória com o código e as fixtures fixados. O script versionado neste PR conserva a mesma ordem de espera e mantém a saída JSON. Os cinco testes unitários e o smoke desse script passaram no Linux. O sucesso da segunda execução não determina a causa do timeout inicial e não comprova custódia persistente ou recuperação em VM independente. A qualificação criptográfica sintética do iPhone foi concluída. A custódia de material real e a recuperação independente permanecem abertas.

## Transferência e recuperação preparadas

A preparação reutiliza os perfis criptográficos já exercitados. A prova RSA-OAEP demonstra posse no iPhone e o ciclo v1 demonstra selagem e abertura no terminal com fixture. Os resultados não qualificam um canal de transferência de material real. A reconsulta ao runtime atual encontrou zero vínculos de segredos e zero variáveis configuradas. O handoff histórico informa que a origem também estava sem vínculos e que nenhum backup original foi publicado. A disponibilidade de uma cópia preexistente sob guarda do titular permanece desconhecida. [Custódia móvel](../docs/phase2/SCES-IPHONE-CUSTODY.md) · [Handoff histórico](../docs/phase2/SCES-COLD-HANDOFF.md)

Se uma cópia autorizada for localizada, confirme primeiro sua identidade autenticando o catálogo histórico no ambiente da origem. Use o pin público DER da nova RSA, o diretório privado e a saída exclusivamente cifrada. O seguinte preparo é local à origem autorizada. Os caminhos são entradas do ambiente, e nenhuma chave privada RSA ou senha participa desse passo.

```sh
(
  set +x
  set -eu
  set -o pipefail
  umask 077
  test -f "$SCES_ORIGINAL_KEY"
  test ! -L "$SCES_ORIGINAL_KEY"
  test "$(wc -c < "$SCES_ORIGINAL_KEY")" -eq 32
  openssl pkey -pubin -in "$SCES_RECIPIENT_PEM" -pubcheck -noout
  pin=$(openssl pkey -pubin -in "$SCES_RECIPIENT_PEM" -outform DER |
    sha256sum | cut -d ' ' -f1)
  test "$pin" = 1c4b270c47a138da85a43e0ea2e2a68b3e3bd3e2fe349197940616b6a20fc03d
  stage=$(mktemp -d)
  openssl pkeyutl -encrypt -pubin -inkey "$SCES_RECIPIENT_PEM" \
    -in "$SCES_ORIGINAL_KEY" -out "$stage/transporte.oaep" \
    -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 \
    -pkeyopt rsa_mgf1_md:sha256
  test "$(wc -c < "$stage/transporte.oaep")" -eq 384
  sha256sum "$stage/transporte.oaep"
)
```

O SHA-256 do envelope é a âncora separada do transporte. Nenhum envelope real foi gerado. A publicação exige confirmação oficial do canal e do escopo privado. A pausa B-SCES-REVIEW impede novas gravações na rota nativa até o esclarecimento. A conversa autenticada foi usada para o desafio sintético.

No iPhone, depois de conferir o SHA-256 do envelope recebido, o utilitário de custódia recebe os 32 bytes por pipe e sela o backup v1 no prompt local sem eco. O backup cifrado deve ser relido do destino privado autorizado e conferido pelo ID e SHA-256. Preserve a senha com o titular e as âncoras em registro independente do backup. Uma VM autorizada distinta deve restaurar a partir do destino persistente e de um CAS vazio. Para o lote original, fixe o catálogo `431d0baf07ec0f7778a62e8ce43ed1613c7e6d636f9a51d57db7bded8398ae77` e exija autenticação de três manifestos e 58 segmentos, 537.892.900 bytes reconstruídos e SHA-256 de cada bruto. Para a nova época, use referências próprias, fixe as novas âncoras e aplique os mesmos critérios. [Protocolo de aceitação](../docs/phase2/SCES-IPHONE-CUSTODY.md#aceitação-da-rota) · [Restauração em VM distinta](../docs/phase2/SCES-COLD-HANDOFF.md)

## Plano de repetição condicionado

1. Conservar índices, recibos, hashes e envelopes históricos e distinguir medições históricas de resultados reproduzidos. Preservar os 108 objetos confirmados, os quatro manifestos e o checkpoint parcial do quinto controle. O envelope local reservado histórico tem disponibilidade indeterminada após a exclusão. Nenhuma exclusão ou sobrescrita de objetos. Preservar o aceite dos sintéticos de 1 e 10 MiB e os pins C07.
2. Reutilizar a prova de posse RSA, os cinco testes unitários e o smoke ajustado já aprovados no iSH. Preparar nova época SCES com chave aleatória dedicada. Um teste em destino independente deve qualificar a leitura da custódia pela rota autorizada antes do primeiro lote científico definitivo. A senha fica sob controle exclusivo do titular, separada do envelope cifrado e das âncoras. Validar origem, ACL privada, saldo, referências e pins antes de persistir. B-SCES-REVIEW mantém a pausa de gravações na rota nativa até esclarecimento oficial. Qualquer contingência exige qualificação própria e consentimento aplicável.
3. Fixar, pelo inventário histórico, versões, comandos, entradas, sementes e SHA-256 dos cinco brutos. Preferir os brutos originais se disponíveis e conferidos. Se precisar reproduzir, repetir localmente e serialmente os controles REGEN H-P1, HSF H-S2 e CAP-04 com os procedimentos e limites versionados. Comparar os hashes com os pins antigos e registrar divergências. Usar IDs, catálogo, recibos, chave e staging separados da época anterior. Usar segmentos brutos de até 9 MiB, envelopes de até 10 MiB e publicar cada manifesto por último. [Controles e métricas](phase2-sces-qualification.md) · [Inventário](../benchmarks/sces/operational-pilot.json)
4. Qualificar a recuperação começando com o lote representativo de três artefatos (537.892.900 bytes históricos, 58 segmentos na referência). Em outra VM autorizada e CAS vazio, obter backup, catálogo, âncoras e envelopes exclusivamente dos destinos autorizados. Verificar o backup por SHA-256, autenticar todos os envelopes e conferir o SHA-256 integral de cada bruto. Medir a nova época separadamente. Ampliar para a qualificação de 1 GiB somente com autorização da rota, saldo e staging verificados. Preparar a recuperação independente dos pins, binário e vínculos do C07 com seus procedimentos próprios. [Restauração](../docs/phase2/SCES-COLD-HANDOFF.md) · [Matriz](../docs/phase2/PHASE26-UNLOCK.md)

Nenhuma gravação no Drive, repetição de controle real ou execução de campanha nesta retomada. B-SCES-RECOVERY, B-SCES-REVIEW, B-SCES-QUOTA, B-REGEN-DURABLE, B-P2-6-CAP, B-C07-ENTRIES e B-CI01 permanecem abertos. Zero Additional Cost, retenção integral das 9.600 execuções e Duke OS somente leitura continuam vigentes. Fase 2.6 bloqueada.
