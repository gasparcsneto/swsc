# Protocolo SWSC Distributed Runtime v2

O runtime experimental admite o escopo `swsc-distributed-synthetic`. O Coordinator mantém o histórico e a âncora em um SQLite autoritativo separado do SQLite de cache. O Worker e o Collector podem operar em processos separados. O Edge Node descobre a capacidade local e intercambia arquivos pelo meio autorizado para a bancada. A implementação usa arquivos locais e nenhuma integração de rede.

A revisão v2 introduz mudanças incompatíveis no manifesto, nas concessões, no resultado serializado, nos recibos, no checkpoint e no layout SQLite. As mensagens v1 são recusadas. Preserve os registros v1 como evidência histórica e inicie uma autoridade e cache v2 em novos caminhos. O ensaio SCES/P2-INDEX e o formato SWSCST01 são independentes deste protocolo.

## Codificação, identidade e confiança

As mensagens são objetos JSON canônicos conforme `evidence_index.canonical`. As chaves são ordenadas, os separadores são `,` e `:`, caracteres não ASCII usam escapes JSON e a mensagem termina com LF. A leitura rejeita campos ausentes ou extras, chaves duplicadas, formato alternativo e versões incompatíveis. Valores numéricos são inteiros sem sinal, em bytes ou segundos conforme o campo. SHA-256 é hexadecimal minúsculo. Todos os objetos protocolados têm `schema_version` igual a 2, `scope` e `kind`.

As concessões e âncoras recebem uma assinatura Ed25519 do Coordinator, calculada sobre os bytes canônicos sem o campo `signature`, precedidos pelo domínio `SWSC distributed synthetic protocol v2 Ed25519\0`. O Worker recebe a chave pública, o ID da autoridade e o manifesto por referências confiáveis previamente fixadas. SHA-256 vincula o conteúdo. A assinatura comprova origem apenas em relação à chave confiável. O runtime não autentica o transporte, nem o emissor de um pedido de trabalho recebido por arquivo. O operador confere origem e papel de cada pedido antes de aplicá-lo. Leases são capazes de autorizar o envio de progresso e devem ser mantidos privados. O material público da fixture SCES tem escopo de teste e não dá autoridade ao runtime.

| Tipo | Campos além do cabeçalho | Validação |
| --- | --- | --- |
| `manifest` | `plan_sha256`, `tasks`, `policy` | O pin é o SHA-256 do envelope `synthetic-plan` com a lista `tasks`. Cada tarefa tem `id`, `capability`, `weight`, `staging_bytes`, `seed` e `steps`. |
| `assignment` | `authority_id`, `manifest_sha256`, `plan_sha256`, `task`, `worker`, `lease`, `expires`, `attempt`, `spec`, `resume`, `signature` | O Worker confere a assinatura, o manifesto integral, a igualdade exata de `spec` com sua tarefa no plano, a identidade e o prefixo `{offset,value}`. O lease tem 256 bits aleatórios. |
| `request` | `command`, `body` | O operador aplica ao Coordinator do plano. Pedidos de Worker incluem tarefa e lease. O Coordinator atribui o horário localmente. |
| `result` | `task_sha256`, `value` | SHA-256 e comprimento do resultado são calculados pelo Worker e conferidos na coleta. |
| `receipt` | `seq`, `epoch`, `previous`, `time`, `command`, `body`, `outcome` | Registra uma transição. O digest do recibo e sua posição são autenticados pela âncora. |
| `anchor` | `authority_id`, `manifest_sha256`, `seq`, `epoch`, `tip_sha256`, `signature` | Época inicial 1, sequência inicial 0 e tip inicial igual ao digest do manifesto. A sequência sobe em um a cada transição, inclusive na rotação. |
| `runtime-checkpoint` | `manifest`, `anchor`, `active` | Exporta a janela ativa. A reconstrução exige bytes iguais aos da autoridade vigente e uma âncora atual retida independentemente da fonte em recuperação. |
| `observation` e `replay` | A observação registra `changed:false` com resultado da consulta. O replay referencia a posição histórica e inclui o estado observado, validade do lease e `deliverable:false`. | Estes retornos não ocupam o diário e não carregam resultado autorizado para entrega. |

O resultado pode indicar um locator `sces` com `format:sces-v1`, `catalog_sha256` e `manifest_sha256`. O Collector verifica o bruto sintético. A referência do contêiner requer validação e restauração independentes pela via SCES. Um estado `Verified` histórico não autoriza entrega. Consulte `status` contra a autoridade atual. Após quarentena, a identidade deixa a projeção de entregas e o histórico fica intacto.

## Estados e controles de admissão

| Origem | Comando ou condição | Destino |
| --- | --- | --- |
| `Pending` ou `Checkpointed` sem lease | `dispatch` com capacidade e janela disponíveis | `Assigned` |
| `Assigned` | `start` pelo lease vigente | `Running` |
| `Running` ou `Checkpointed` | `checkpoint` avançando um prefixo válido | `Checkpointed`, com extensão do lease |
| `Running` ou `Checkpointed` | `checkpoint` com `release:true` | `Checkpointed` com prefixo ou `Pending` sem prefixo, desde que restem tentativas. No teto, `Failed`. |
| `Assigned`, `Running` ou `Checkpointed` com lease | Expiração ou `fail` | `Pending` ou `Checkpointed` se a falha for recuperável e restarem tentativas. `Failed` em caso terminal. |
| `Running` ou `Checkpointed` com lease | `complete` com resultado consistente | `Completed` provisório |
| `Completed` | `verify` do Collector | `Verified` quando o oráculo concordar. `Quarantined` em divergência. |
| Qualquer tarefa com tentativa iniciada | Segunda observação com hash bruto distinto | `Quarantined`, com observações preservadas e retirada da lista de entregas |

`register` recebe um worker com `id`, `capabilities` ordenadas, `slots`, `speed` e `staging_bytes`. `retire` recebe o ID em `worker`, interrompe novas atribuições e drena os leases vigentes. `dispatch`, `tick` e `rotate` recebem corpo vazio. `pause` recebe `paused`. `start` recebe `task` e `lease`. `checkpoint` acrescenta `offset`, `value` e `release`. `fail` acrescenta `retry` e um motivo entre `interrupted`, `worker-error` e `resource-limit`. O Collector informa `task` e `artifact` em `verify`.

A primeira transição a partir do vencimento cerca o lease e suspende novas atribuições para o worker até um novo registro. Um resultado tardio isolado conserva a observação sem concluir a tarefa. O relógio não pode recuar em relação ao último recibo. Chamadas sem transição, resultados de replay e snapshots são consultas. Um tick que efetivamente expira leases é uma transição.

A janela global conta concessões ativas e resultados `Completed`. No orçamento de cada worker, `Completed` mantém os bytes de staging reservados enquanto aguarda o Collector e libera o slot de processamento. As tarefas aptas são ordenadas por peso restante decrescente, com desempate por SHA. Escolhe-se o menor `(peso atribuído + peso novo) / speed`, com desempate por ID do worker. A descoberta e cada avanço do Worker exigem reserva mínima de **100 GiB** livres no volume de trabalho, além dos bytes admitidos. São verificações pontuais de admissão. Outros processos podem consumir espaço entre verificações.

## Diário, rotação e recuperação

O cache guarda uma cópia do manifesto, da âncora e da janela ativa. A autoridade independente guarda todos os recibos e suas âncoras assinadas. Abra a autoridade vigente em caminho separado, privado e designado pelo operador. Em cada leitura ou comando, valide a cadeia e confronte o cache inteiro da janela com a autoridade. Se o cache, a âncora ou o arquivo autoritativo estiverem ausentes ou divergirem, recuse novas concessões. O replay reexecuta os efeitos e compara os resultados canônicos.

Cada época admite até 2.048 recibos de 64 KiB e orçamento de 4 MiB para o checkpoint. A admissão reserva até três recibos por tarefa `Assigned`, dois por lease iniciado e um por `Completed`, com 2 KiB por transição terminal. Registros auxiliares, novos grants e checkpoints sem liberação podem aguardar rotação para preservar essa margem. `rotate` inicia a próxima época com um recibo encadeado na primeira posição dessa época. O arquivo autoritativo conserva todas as épocas e sequências anteriores. O código experimental relê o histórico retido para auditoria e reconstrução. Custo de armazenamento e replay cresce com a retenção.

O Coordinator serializa admissões locais com `BEGIN IMMEDIATE`, confirma o próximo recibo e a âncora em uma transação na autoridade e só depois atualiza o cache e devolve a concessão. Um checkpoint exportado contém a janela ativa. A autoridade retém as outras épocas e a recuperação verifica a cadeia completa.

### Evidência obrigatória para recuperação

Retenha a âncora retornada por `status` enquanto o cache e a autoridade concordam e a sessão é reconhecidamente atual. Guarde os bytes JSON canônicos em perímetro independente do cache, da autoridade e de suas cópias de recuperação. Se houver um commit confirmado depois dessa observação, obtenha seu tip por evidência independente antes de recuperar. O runtime não fabrica a prova de atualidade a partir do SQLite restaurado ou do próprio checkpoint.

`authority-snapshot` e `recover` exigem a âncora mais recente retida independentemente. A âncora fixa ID da autoridade, SHA-256 do manifesto, sequência, época e hash da cadeia. A fonte apresentada precisa conter essa âncora na posição correspondente e ela deve coincidir exatamente com seu tip. Uma âncora local assinada impõe a mesma identidade e manifesto, limites mínimos de sequência e época e correspondência exata na posição histórica da cadeia candidata. Uma assinatura Ed25519 válida, um checkpoint antigo ou uma nova autoridade com a mesma chave não substituem essas verificações.

Depois de uma interrupção, um cache legível cujo manifesto e âncora válida pertençam à cadeia atual pode ser reconciliado no mesmo caminho com a evidência exigida. Se o cache estiver ausente, restaure em um caminho disponível. Preserve o arquivo original e escolha um caminho novo se a base ou sua âncora estiver ilegível. A falta de evidência independente do tip impede a recuperação. Com o cache recuperado, a próxima concessão segue a sequência da autoridade comprovada. Um cache que volta a divergir por avanço concorrente da autoridade falha fechado até nova conferência.

A recuperação preserva a identidade e a história verificadas. A criação de uma instância distinta é uma inicialização em arquivos novos, sem transferência automática de estado ou entregas. Uma migração deliberada de autoridade fica fora deste protocolo. A separação de diretórios ajuda a exercitar a lógica em um mesmo host. A atualidade real exige que a observação externa tenha sido preservada por uma autoridade independente da cópia restaurada. Recuperação entre hosts, resistência à perda de energia e persistência de produção permanecem sem qualificação.

## CLI local

Use `python3 -B benchmarks/distributed/runtime_cli.py --help`. Prepare e autentique a chave de coordenação e a chave pública Ed25519 em arquivos PEM locais. A privada deve pertencer ao operador, em modo 0600, fora do cache. Use diretório 0700 para `--authority`, distinto do diretório de cache. `init`, `apply` e `rotate` exigem também `--private-key`. Use o ID retornado por `init` apenas após fixá-lo pelo meio confiável da bancada.

`discover` emite um pedido de registro. `work` exige `--manifest`, `--public-key`, `--authority-id` e `--workspace`. `work --start` emite o início. `work --steps N` libera o lease com checkpoint se o trabalho for parcial. A continuação recebe um novo grant com o prefixo assinado. `snapshot` exporta o checkpoint do cache conferido. Para exportar sem cache, chame `authority-snapshot --authority … --public-key … --known-anchor …` com a testemunha já retida. Passe os mesmos três argumentos e o arquivo do checkpoint para `recover`. A CLI exige que o arquivo `--known-anchor` fique fora dos diretórios da autoridade, do cache e do checkpoint. Links para o mesmo arquivo de recuperação também são recusados. O SHA-256 emitido em stderr confere os bytes do arquivo. Preserve os arquivos autoritativos, a observação independente e a chave privada em perímetros adequados.

O esquema JSON e as assinaturas continuam v2. Chamadores antigos de `recover` e `authority-snapshot` precisam fornecer `known_anchor` ou `--known-anchor` explicitamente. Um checkpoint v2 anterior pode ser reutilizado quando o tip nele registrado coincide com a evidência independente atual e com a autoridade apresentada.

A bancada continua separada do plano congelado C07. Uma futura ponte teria de autenticar cada linha contra o plano integral e anexar apenas seu prefixo contíguo ao P2-INDEX. O runtime sintético não emite recibos de campanha. [P2-INDEX](EFF_INDEX.md) · [Relatório](../../reports/distributed-runtime-recovery.md)
