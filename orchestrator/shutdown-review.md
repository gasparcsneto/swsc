# Encerramento supervisionado do PR #84

O parecer sobre `de7e0f9c0f9a24084dfd132a47875044f4cad8d1` demonstrou que um produtor em sessão própria sobrevive ao encerramento do PGID do líder. A reprodução local nesse SHA criou um launcher e um produtor Python sintético com `start_new_session=True`. A função original retornou com o produtor ainda ativo. A bancada limpou o processo sintético em seguida. [Parecer macOS](https://github.com/gasparcsneto/swsc/pull/84#pullrequestreview-6199936003)

O supervisor registra o censo do UID e a identidade do host antes de liberar o launcher por um pipe. Acompanha PID e nascimento para propagar o vínculo de parentesco mesmo que um produtor mude de sessão. Na parada, sinaliza somente processos vinculados, passa de SIGTERM a SIGKILL quando necessário e exige dois censos sem sobreviventes ativos associados ou desconhecidos. No Linux usa os dados de `/proc` e sinaliza via pidfd quando disponível. No Darwin usa a identidade de nascimento de `PROC_PIDTBSDINFO` e revalida a identidade antes de cada sinal. Zombies confirmados já não executam. [Interface Darwin](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/proc_info.h) · [Implementação](supervision.py)

O gate mantém a concessão se a observação falhar ou se houver sobreviventes sem vínculo comprovável. A transição `cleanup_unconfirmed` bloqueia a tentativa e continua impedindo nova concessão pesada ou para o mesmo agente. Um SIGKILL do próprio supervisor deixa o registro persistente anterior em vigor. A reconciliação local precisa da linha de base do host e do mesmo boot, do lock disponível e de inventários atualizados. Uma queda antes de gravar a linha de base deixa a concessão retida sem reconciliação automática, embora a porta de lançamento ainda esteja fechada. Logs e arquivos parciais permanecem na raiz privada da tentativa.

O censo é uma proteção operacional para processos do mesmo UID executados na bancada controlada. Processos não relacionados iniciados durante a janela podem atrasar o encerramento. A observação também pode falhar em plataforma com visibilidade reduzida. Não se usa este mecanismo como isolamento contra código que muda de UID ou delega trabalho a serviços fora do executor. A revisão nativa no MacBook deve repetir as regressões sintéticas e confirmar o acesso a `proc_pidinfo` e ao identificador de boot do Monterey.

Os testes locais cobrem cancelamento, timeout, processo resistente a SIGTERM, SIGKILL do líder, SIGTERM e SIGKILL do supervisor, processo não classificado, retenção de concessão e preservação de evidência. Execute somente as fixtures simuladas. [Testes](test_orchestrator.py)

```sh
python3 -B -m unittest orchestrator.test_orchestrator -v
```

C07 segue inativo. A Fase 2.6 e os bloqueios vigentes permanecem. A reprodução e a correção não executaram a campanha, agentes reais nem experimentos científicos.
