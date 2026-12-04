# Protocolo SWSC Distributed Runtime v1

O runtime experimental só admite o escopo `swsc-distributed-synthetic`. O Coordinator mantém uma fila limitada em um SQLite privado. O Worker e o Collector podem operar em processos separados. O Edge Node descobre capacidade local, executa o Worker e intercambia arquivos. Um operador entrega os arquivos por um meio previamente autorizado. O protocolo não depende de HTTP, acesso ao SQLite, conta ou serviço compartilhado.

## Codificação e identidade

As mensagens são objetos JSON canônicos conforme `evidence_index.canonical`. As chaves são ordenadas, os separadores são `,` e `:`, caracteres não ASCII usam escapes JSON e o objeto termina com LF. A leitura rejeita campos ausentes ou extras, chaves duplicadas, formato diferente e versões incompatíveis. As unidades são bytes, inteiros sem sinal e segundos inteiros no relógio do Coordinator. SHA-256 é representado em hexadecimal minúsculo. Todos os envelopes têm `schema_version` igual a 1, `scope` e `kind`.

| Tipo | Campos além do cabeçalho | Regras |
| --- | --- | --- |
| `manifest` | `plan_sha256`, `tasks`, `policy` | O pin é o SHA-256 do envelope `synthetic-plan` contendo a mesma lista `tasks`. Cada tarefa tem `id`, `capability`, `weight`, `staging_bytes`, `seed` e `steps`. IDs são únicos. A política fixa `lease_seconds`, `max_attempts` e `max_in_flight`. |
| `task` | `plan_sha256`, `id` | Seu SHA-256 é a identidade lógica. Mudança de entrada ou ordem altera o pin do plano. Worker, lease e tentativa ficam fora da identidade. |
| `assignment` | `plan_sha256`, `task`, `worker`, `lease`, `expires`, `attempt`, `spec`, `resume` | O grant contém a tarefa autorizada e o prefixo `{offset,value}`. O lease aleatório de 256 bits é uma autorização temporária da bancada. |
| `request` | `command`, `body` | A sessão escolhe o Coordinator e o plano. Os comandos de Worker identificam tarefa e lease. O horário é atribuído localmente pelo Coordinator. |
| `result` | `task_sha256`, `value` | O Worker soma iterativamente `seed + i` por passo. O Collector recalcula por soma fechada. O SHA-256 e os bytes são medidos sobre o envelope canônico. |
| `receipt` | `seq`, `previous`, `time`, `command`, `body`, `outcome` | O primeiro `previous` é o SHA-256 do manifesto. Os demais apontam para o recibo canônico anterior. Uma retransmissão exata recebe o recibo histórico e deve consultar o estado atual antes de qualquer uso. |
| `runtime-checkpoint` | `manifest`, `journal` | O SHA-256 integral é a âncora externa. A recuperação exige esse pin e reproduz todas as transições antes de instalar um SQLite novo. |

Cada `complete` leva `task`, `lease`, `value`, `artifact` (`sha256`, `bytes`) e `sces`. O campo `sces` é nulo ou um locator `{format:"sces-v1", catalog_sha256, manifest_sha256}` conservado no recibo. O plano v1 verifica somente o resultado sintético serializado. A referência a um contêiner permanece sem validação até a autenticação e restauração pelo mecanismo SCES correspondente. O índice de entregas do runtime expõe apenas a identidade do bruto verificado.

O manifesto congelado C07, a ordem global e a cadeia autoritativa P2-INDEX continuam independentes do diário operacional. Uma futura ponte teria de validar a identidade completa de cada manifesto v2 contra a linha original e anexar somente o prefixo contíguo. A primeira linha primária ocupa a posição 511 do plano integral. Esta bancada não aceita o esquema de entrada de campanha nem emite recibos C07. [Piloto existente](../../reports/distributed-execution-feasibility.md) · [P2-INDEX](EFF_INDEX.md)

## Máquina de estados

| Origem | Comando ou condição | Destino |
| --- | --- | --- |
| `Pending` ou `Checkpointed` sem lease | `dispatch` com capacidade e janela disponíveis | `Assigned` |
| `Assigned` | `start` pelo lease vigente | `Running` |
| `Running` ou `Checkpointed` | `checkpoint` avançando um prefixo válido | `Checkpointed`, com extensão do lease |
| `Running` ou `Checkpointed` | `checkpoint` com `release:true` | `Checkpointed` se houver prefixo e restarem tentativas. Sem prefixo, `Pending`. No teto, `Failed`. |
| `Assigned`, `Running` ou `Checkpointed` com lease | Expiração ou `fail` | `Pending` ou `Checkpointed` para falha recuperável com tentativas restantes. `Failed` para falha terminal ou teto. |
| `Running` ou `Checkpointed` com lease | `complete` com resultado consistente | `Completed` provisório |
| `Completed` | `verify` do Collector | `Verified` se o oráculo concordar. `Quarantined` em divergência. |
| Qualquer tarefa com tentativa iniciada | Segunda observação de resultado válido com outro hash bruto | `Quarantined`, com as observações preservadas e retirada da lista de entregas elegíveis |

`register` recebe `worker` com `id`, lista ordenada `capabilities`, `slots`, fator `speed` e `staging_bytes`. `retire` drena um worker pelo ID em `worker`, preservando os leases vigentes. `dispatch` e `tick` recebem corpo vazio. `pause` recebe `paused` booleano e suspende novos grants. Um Worker pode concluir ou devolver o checkpoint durante a pausa. `start` recebe `task` e `lease`. `checkpoint` acrescenta `offset`, `value` e `release`. `fail` acrescenta `retry` e o motivo `interrupted`, `worker-error` ou `resource-limit`. O Collector informa `task` e `artifact` em `verify`.

Na primeira operação nova com horário igual ou posterior ao vencimento, o Coordinator invalida o lease e suspende novos grants para o worker até novo `register`. Leases antigos só podem acrescentar observações tardias de execução iniciada. Uma observação tardia isolada não conclui a tarefa. Uma divergência posterior retira a elegibilidade local sem apagar a evidência. O runtime não tem publicador externo. A retomada usa apenas um Coordinator ativo. Emitir novas concessões em paralelo a partir de um checkpoint restaurado cria autoridades concorrentes e fica fora do protocolo v1.

O limite global conta concessões ativas mais tarefas `Completed` ainda sem auditoria. Capacidades, slots e soma dos bytes de staging restringem cada worker. O Coordinator ordena pelo peso restante decrescente, desempata por SHA da tarefa e escolhe dentre os workers aptos o menor `(peso atribuído + peso novo) / speed`, com desempate por ID do worker. As reservas são estimativas de admissão. O Edge Node reapresenta capacidade após perda, e o Coordinator recusa mudança de perfil enquanto ainda houver leases do worker.

A implementação admite até 64 tarefas, 16 workers, 8 slots por worker, 32 MiB de orçamento de staging por worker, 8 tentativas por tarefa, 2.048 eventos, 64 KiB por recibo e 4 MiB por checkpoint. Os tamanhos do SQLite são conferidos antes de ler os BLOBs. O relógio do Coordinator não pode regredir na cadeia. Corrija ou aguarde o relógio antes de retomar após retrocesso. A cadeia por hash detecta corrupção com âncora conhecida. Identidade do remetente, sigilo do lease e confiança na âncora devem vir da troca autorizada. A chave pública da fixture não fornece essas garantias para produção.

## Operação sobre arquivos

Use `python3 -B benchmarks/distributed/runtime_cli.py --help`. Os subcomandos `discover` e `work` emitem pedidos canônicos sem acessar o SQLite. `work --start` emite o início e `work --steps N` devolve um checkpoint com liberação se o trabalho for parcial. Um processo novo recebe o prefixo no próximo grant. O Coordinator executa `init`, `apply`, `status`, `snapshot` ou `recover`. Em `apply`, envie um pedido por vez. Um grant sai na lista `outcome` de um recibo `dispatch`. Preserve pedidos, grants e recibos completos localmente. O comando `snapshot` envia bytes canônicos em stdout e o SHA-256 em stderr. Entregue o pin ao recuperador por uma autoridade separada do arquivo. Trate grants e snapshots ativos como dados operacionais privados da bancada.

O SQLite está em modo rollback e `synchronous=FULL`. Um único Coordinator lógico serializa comandos com `BEGIN IMMEDIATE`. O cache novo é construído em staging privado e instalado sem sobrescrita. Após um erro na sincronização do diretório, verifique se a instalação ocorreu antes de repetir. O v1 valida programa, banco e checkpoint em operações limitadas. A durabilidade contra perda de energia, pressão real de disco e failover com múltiplos coordenadores exigem provas próprias.
