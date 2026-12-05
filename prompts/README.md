# Instruções de trabalho dos agentes SWSC

Escolha o diretório do ambiente onde a tarefa será executada. Antes de usar uma instrução, confira a revisão integrada, o escopo autorizado e os gates em vigor. A versão da instrução e o SHA da árvore exercitada devem constar da evidência. [Regras dos agentes](../AGENTS.md) · [Governança](../GOVERNANCE.md) · [Matriz de liberação](../docs/phase2/PHASE26-UNLOCK.md)

| Ambiente | Ponto de entrada |
| --- | --- |
| Debian | [Debian Research Node](debian/001-research-node-init.md) |
| macOS | [Instruções do ambiente macOS](macos/README.md) |
| Cloud | [Instruções do ambiente Cloud](cloud/README.md) |

Use arquivos `NNN-descricao.md` para tarefas específicas. Cada instrução registra autorização, entradas, comandos, critérios de aceitação, condições de parada e evidência esperada. Preserve a numeração e cite o prompt por caminho e revisão ao delegar. O prompt descreve a operação. A governança e a autorização vigente determinam o que pode ser executado.

Mantenha credenciais, material de custódia, dados privados e detalhes de acesso fora destes diretórios e da evidência pública. Use somente recursos existentes sob Zero Additional Cost.
