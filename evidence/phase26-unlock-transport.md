# Frente B · Evidência de identidade, contabilidade e diagnóstico

Revisão de referência da sessão `2b18b10340f84f2c42d835ca2d12e1f8e0a733a4`. A alteração de transporte é rastreada no [PR #64](https://github.com/gasparcsneto/swsc/pull/64). O ensaio aqui usou somente metadados do conector e recibos já confirmados do piloto privado. B-SCES-REVIEW permanece em vigor. Nenhum upload ou reenvio foi feito.

## Inventário e privacidade do piloto

Uma única listagem da pasta dedicada em duas páginas conferiu **108 de 108 IDs físicos e tamanhos** contra 104 recibos de segmentos e quatro recibos de entrega. Total de **66.027.865 bytes** em objetos confirmados, sem falta, objeto extra ou repetição por ID. Todos tinham `shared=false` na listagem. O conector omitiu o pai nessa resposta. Consultas individuais dos quatro manifestos confirmaram quatro IDs, o mesmo pai físico e a ACL exclusivamente de proprietário nos quatro casos. Esse é um censo de identidade e tamanho com amostra de ACL. As consultas desta sessão não materializaram os objetos e não revalidaram todos os ciphertexts nem suas ACLs individuais. Os IDs e as ACLs privadas ficam no ambiente autorizado. [Evidência prévia de autenticação](phase2-sces-qualification.md#tentativa-remota-de-1-gib)

A reserva pendente de 658.800 bytes continua distinta dos 66.027.865 bytes identificados. Controle local conservador da janela equivale a 66.686.665 bytes contabilizados ou reservados. A diferença não é cobrada como objeto remoto sem confirmação física. O saldo de 4.999,93 GB foi declarado pelo proprietário. A listagem do piloto não mede cota nem uso de outros escopos e não reancora o saldo da conta.

## Staging e limites

O maior controle histórico foi restaurado duas vezes em tmpfs autorizado, com pico observado de 1.678.127.104 bytes e aproximadamente 87,91 MB cifrados por cópia. Isso substitui a hipótese local de staging para este controle. A rota de produção ainda precisa demonstrar o envelope para simulação simultânea, classes de saída, variação de vazão e auditoria remota. O maior caso histórico não é um limite científico provado das saídas futuras. O tmpfs é volátil. O overlay observado tinha menos de 0,7 GB livres e sozinho não comporta a cópia bruta. [Staging medido](phase26-staging.md) · [Orçamento com margens](../reports/phase2-sces-preflight.md)

O código preparatório do Pi usa consulta server-side por nome e pai e leitura por ID. As consultas simuladas não inferem a latência do provedor. A qualificação real exige escopo OAuth autorizado, conta e pasta dedicadas, plano de cota sem cobrança, entrega sintética Codex→Pi, leitura, AEAD, retomada e janela sustentada. Essa rota só pode ser ativada em escopo permitido, com a classificação do bloqueio da rota nativa esclarecida. [Escopo per-file](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Rclone Drive](https://rclone.org/drive/)

## B-SCES-REVIEW · Consulta oficial preparada

No registro do piloto de infraestrutura em 2026-11-27 UTC, a primeira tentativa de upload do 11º segmento do quinto controle durou 14.392 ms para 658.800 bytes. A classificação local sanitizada foi `policy_or_review`. Status HTTP, `Retry-After`, corpo original e identificador da requisição não constam do registro. A conciliação retornou zero equivalentes e a reserva foi preservada. Não existe evidência de que a interrupção tenha sido cota, erro transitório, ou uma categoria específica de política. A API Drive documenta o status HTTP e a razão como dados necessários para distinguir esses casos. [Erros da API oficial](https://developers.google.com/workspace/drive/api/guides/handle-errors)

O canal oficial identificado é o suporte OpenAI na sessão autenticada. Não há interface delegada de ticket neste ambiente. Solicitação para o titular enviar, sem anexar conteúdo, credenciais, identificadores de objetos ou logs brutos:

> Peço a classificação da interrupção de um upload de envelope cifrado de 658.800 bytes de um piloto de infraestrutura no conector oficial do Google Drive em uma tarefa Codex Cloud de 2026-11-27 UTC. O registro local contém apenas a classe policy_or_review, sem status HTTP. O upload não foi repetido. Podem informar se o bloqueio é do conector, de autorização, de política ou de cota e quais testes ou rotas são permitidos para o nosso escopo privado? Se precisarem identificar a tarefa, solicitem pelo canal autenticado.

Até a resposta oficial, preserve a pausa, as confirmações e a reserva. Uma resposta precisa identificar causa e ações permitidas, ou documentar que a investigação do provedor é inconclusiva e especificar o escopo de uma alternativa autorizada. Esta solicitação ainda não havia sido enviada na data deste registro. O titular posteriormente relatou a resposta do suporte assistido por IA. [Resposta e diagnóstico](phase26-sces-support-diagnostic.md) [Como contatar o suporte](https://help.openai.com/en/articles/6614161-how-can-i-contact-support)
