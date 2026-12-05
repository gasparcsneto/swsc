# SWSC Distributed Runtime e recuperação independente

Base `85b8497798b16a5ceeccfabaed8dd24ab32dff3f`. Escopo de desenvolvimento sintético local e Zero Additional Cost. O runtime convencional usa arquivos em vez de rede. A fixture de recuperação usa SCES v1 e P2-INDEX existentes. O Persistent Storage Engine, a árvore C07, o produtor v2, os workflows, Duke OS e os registros compartilhados de governança ficam fora do diff para evitar alterações concorrentes com o MacBook. O estado deste trabalho fica no PR e neste relatório.

## Decisões de arquitetura

| Componente | Implementação experimental | Evidência reutilizada |
| --- | --- | --- |
| Coordinator | Diário operacional encadeado, exclusão de concessões, limites de fila e retomada. SQLite é uma projeção recuperável. | O #72 demonstrou reexecução, prefixo e digest de checkpoint com P2-INDEX. O #79 qualificou primitivas locais de publicação exclusiva. |
| Worker | Passos sintéticos delimitados, progresso verificável, saída por identidade lógica, peso e reserva de recursos distintos. | O #73 mostrou oito hashes iguais entre execução serial e paralela local. O erro médio de 23,31% do proxy ofertas/tempo impede tratar peso como prazo. |
| Collector | Aceite após oráculo, quarentena e preservação de observações divergentes. Recuperador SCES/P2-INDEX separado da fila. | O #71 reproduziu o binário, os 1.110 grupos de trace e os 120 pares H-S2. O #72 recuperou quatro fixtures em outro runner, sem persistência externa. |
| Edge Node | Descoberta local de slots e espaço, troca por arquivos e execução Python sem dependências novas para fila. | O #79 registrou a bancada Darwin e a sonda APFS. Monterey continua limitado a síntese local. |

[Controles do #71](https://github.com/gasparcsneto/swsc/actions/runs/47032654270) · [Piloto do #72](https://github.com/gasparcsneto/swsc/actions/runs/47123464756) · [Medição do #73](phase26-critical-path.md#medições-e-estimativa) · [Remediação do #79](edge-node-macos-remediation.md) · [Protocolo](../docs/phase2/DISTRIBUTED-RUNTIME.md)

O oráculo pequeno é restrito ao runtime. A fixture de recuperação é um ensaio separado para que a validação cruzada use criptografia, contêineres e índice do projeto diretamente. Ambos permitem testar recuperação sem executar nenhuma linha científica da campanha. A fixture deriva entradas e SHA-256 dos brutos e do plano deterministicamente de sementes públicas, por origem. A chave é derivada de material público exclusivo da fixture. Cada exportação usa os nonces normais do SCES e produz uma nova âncora que fixa os bytes daquela emissão. Na recuperação, expectativa de origem, tamanho, SHA-256, autenticação, P2-INDEX e conteúdo integral são verificados antes da publicação em destino novo.

## Riscos e limites

| Risco | Mitigação exercitada | Limite residual |
| --- | --- | --- |
| Colisão de atribuição ou crash durante atualização | Transação serial, lease aleatório, deduplicação por recibo e rollback. Recuperação reexecuta a cadeia em SQLite novo. | O protocolo tem um único Coordinator ativo. Replicação por consenso e falha de energia ficam sem qualificação. |
| Atraso, checkpoint corrompido ou replay | Fencing por prazo, oráculo do prefixo e verificação da âncora independente. Um resultado atrasado não conclui a tarefa. | O relógio do Coordinator pode sofrer saltos. Pin com origem não autenticada não confere autoridade. Preserve a âncora mais recente fora do cache. |
| Divergência ou duplicidade de entrega | Um bruto elegível por ID. Recibos conflitantes levam a quarentena e permanecem auditáveis. | Uma referência SCES intercambiada ainda precisa de readback e AEAD. O runtime não tem destino externo para revogar ou publicar entregas. |
| Pressão de recursos e estimativas imprecisas | Backpressure, limites de staging e do diário, disponibilidade por worker e distribuição ponderada determinística. | O orçamento de staging é declarado. A v1 não mede RSS, espaço durante execução, disponibilidade de I/O sustentado ou tempo de campanha. |
| Exposição ou falsa prova de recuperação | Somente entradas sintéticas, nenhuma chave de produção, nenhuma atividade de rede. Guarda separada da âncora no ensaio futuro. | Um teste na mesma VM, mesmo com raiz nova, não comprova independência de host. O destinatário posterior deve registrar o ambiente e sua falta de acesso ao produtor. |

## Validação e continuidade

Execute na raiz do checkout.

```sh
python3 -B -m unittest discover -s tests -p distributed_runtime_test.py -v
CARGO_NET_OFFLINE=true cargo build --release --locked --bin sces
SWSC_RUNTIME_SCES_BIN="$PWD/target/release/sces" python3 -B -m unittest discover -s tests -p runtime_recovery_test.py -v
```

Em Linux x86_64 com Python 3.12.14 e Zstandard 1.5.7, passaram 11 testes do runtime e 10 da recuperação. O ensaio exercitou dois processos Worker, dois escritores disputando um grant, backpressure, pausa, interrupção durante uma transação, retomada de lease em outro worker, divergência e reconstrução do diário sem o SQLite original. A fixture testou bytes modificados, autenticação AEAD, pin externo, vínculo de origem e publicação sem sobrescrita. Em uma execução adicional com o rótulo Linux, o pacote de 5.900 B restaurou dois brutos de 1.119 B cada. O P2-INDEX reconstruiu uma posição e anexou a segunda, reproduzindo o checkpoint completo `380fdf7f69f7d962bfb3dffd1ab9be6e9a5e951f90a383ccbae7df3d4559162e`. O SO registrado foi Linux nos dois lados. A prova Mac/Linux segue pendente. [Fixture](../benchmarks/runtime_recovery/fixture.py) · [Instruções MacBook](../docs/phase2/DISTRIBUTED-RECOVERY-MAC.md)

O Codex Cloud implementou o Coordinator, a interface, os testes de runtime e a documentação. Um perfil separado implementou a fixture e seus testes. A revisão consultiva por IA separada da autoria motivou a validação de limites e sequências do SQLite antes de carregar os recibos e a instalação exclusiva do diretório completo da fixture. A revisão independente do PR e os checks do head publicado são o próximo gate. Gates de produção, incluindo B-SCES-REVIEW e B-SCES-RECOVERY, permanecem abertos. A Fase 2.6 segue bloqueada. C01–C08, retenção integral e Duke OS somente leitura permanecem vigentes.

## Remediação para revisão independente

A revisão independente do head `9c97473821b5ed03574ade0d53c949bfdfe8d20f` demonstrou falhas de reserva, exaustão por consultas e recuo do cache. A remediação v2 torna obrigatória a reserva de 100 GiB na descoberta e no avanço do Edge Node. A admissão inclui o staging de tarefas Completed. Consultas sem transição deixam o diário intacto, e a janela reserva capacidade para iniciar, concluir ou interromper o trabalho já ativo e verificar seus resultados.

Concessões e âncoras usam Ed25519 com chave de confiança exclusiva da bancada. O Worker confere a assinatura e os campos vinculados ao manifesto confiável. A troca por arquivos continua sem identidade de transporte implícita. A autoridade separada confirma cada commit antes da atualização do cache, preserva a cadeia completa após rotação e recusa checkpoints que não coincidam com seu tip mais recente. A API de replay devolve somente metadados históricos e nenhuma autorização de entrega.

Os testes da remediação usam exclusivamente fixtures locais, disco livre simulado, chaves Ed25519 efêmeras e ambientes de cache e autoridade distintos por diretório. A prova de recuperação SCES entre máquinas permanece pendente. Os resultados da implementação v1 registrados acima são históricos. [Parecer independente](https://github.com/gasparcsneto/swsc/pull/81#pullrequestreview-6181478807) · [Protocolo v2 e mudanças incompatíveis](../docs/phase2/DISTRIBUTED-RUNTIME.md)

## Recuperação com proteção contra rollback

O PR #80 foi integrado após parecer APTO e autorização do Supervisor. A base conjunta é `e8df86d0eae0312dd7946bdc6bca86b0043c96d8`. A revisão do head `10b42c3bbd89e91dcd29e3ad8ec5bba068f273dc` encontrou dois defeitos de recuperação. Em réplicas SQLite descartáveis com Ed25519 real, um cache íntegro com uma entrega verificada na sequência 5 foi substituído pela sequência 0 ao indicar a cópia antiga da autoridade. O teste com outra autoridade, a mesma chave e o mesmo manifesto aceitou também a troca de identidade. [Integração do PR #80](https://github.com/gasparcsneto/swsc/pull/80) · [Parecer do runtime](https://github.com/gasparcsneto/swsc/pull/81#pullrequestreview-6181780316)

A API exige uma âncora do tip atual retida independentemente. Ela valida o ID e manifesto, os limites conhecidos de sequência e época e a igualdade da âncora na posição correspondente da cadeia. Um cache local válido acrescenta sua própria âncora como limite. Um cache ausente ou ilegível depende da prova independente. Uma nova autoridade usa inicialização separada. O disco temporário e as chaves descartáveis usados nos testes simulam os perímetros de confiança. A operação futura precisa de uma testemunha realmente independente e atual, especialmente após perda simultânea do cache e da autoridade. [Regras de recuperação](../docs/phase2/DISTRIBUTED-RUNTIME.md#evidência-obrigatória-para-recuperação)

Os 34 testes focais de Edge e runtime passaram em Linux, incluindo dez regressões específicas de recuperação. Os cenários usam cópias assinadas legítimas em uma sequência anterior, instâncias que compartilham a chave, cadeias divergentes, regressão de época, cache ausente ou danificado e interrupção antes do commit local. O cache válido preservou a entrega verificada e a próxima gravação usou a sequência 6. A CLI também recusou uma âncora antiga e uma âncora no diretório da autoridade. Os 18 testes do Storage Engine passaram na mesma base integrada sem alterações nos arquivos do PR #80. [Regressões](../tests/distributed_recovery_pin_test.py) · [Suíte do motor](../tests/sces_storage_test.py)

## Testemunha independente de recuperação

O parecer do head `edbd31f3368e63f933680f4b7c1640fc34161492` foi reproduzido em Linux com SQLite descartável. O CLI antigo rejeitou a âncora ao lado do SQLite de origem. Após copiá-la byte a byte para um diretório irmão, o CLI exportou o candidato da sequência 0 e instalou um cache ausente sem entregas verificadas. A autoridade corrente da mesma identidade continuou na sequência 5 com uma entrega verificada. [Parecer no MacBook](https://github.com/gasparcsneto/swsc/pull/81#pullrequestreview-6182004114)

A correção introduz um observador que assina com chave distinta, conserva o histórico monotônico e exige um digest de seu estado corrente retido independentemente. A confirmação assina o desafio de uso único e o estado testemunhado. A nova API somente instala um cache quando confirmar o tip exato do candidato e, se presente, a continuidade da âncora local. Um export de candidato continua possível para inspeção e não decide a elegibilidade de recuperação.

Os testes exercitam o protocolo e a separação lógica de chaves e referências em um host. A observação independente atual, a proteção do digest externo e a independência física permanecem premissas operacionais. Se houver commit do produtor ainda não observado, uma assinatura fresca sobre um estado anterior não prova que esse estado está atual. A prova Mac/Linux entre hosts e a custódia de produção seguem pendentes. A nova correção preserva os arquivos do Storage Engine e C07 da base `e8df86d0eae0312dd7946bdc6bca86b0043c96d8`. [Especificação](../docs/phase2/DISTRIBUTED-TRUST-WITNESS.md) · [Testes](../tests/distributed_trust_witness_test.py)

Em Linux, passaram 48 testes focais, incluindo 14 da testemunha. Foram exercitados a cópia da âncora para diretório irmão, cache ausente ou corrompido, testemunha indisponível, troca de chave e identidade, assinatura pelo produtor, replay, nonce incorreto, expiração, divergência e regressão, interrupção e rollback da base da testemunha. Um ensaio adicional pela CLI observou um avanço, recusou o candidato anterior, instalou o candidato atual e recusou o reaproveitamento da confirmação persistida. Todos os ensaios usaram chaves descartáveis e arquivos temporários locais. [Regressões](../tests/distributed_trust_witness_test.py)
