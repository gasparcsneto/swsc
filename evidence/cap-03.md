# CAP-03 · Verificação do fluxo

O perfil Rust OS Engineer implementou o fluxo unidirecional preservando o motor, a arbitragem e a contabilidade. O perfil Physical Design Engineer revisou o processamento e encontrou a colisão entre cenário de entrada e saída. A regressão valida caminhos diretos, equivalentes e links simbólicos, preservando os arquivos originais. O executor verificou a correção no código integrado ao PR. A revisão foi técnica por IA e separada da autoria.

A suíte verifica equivalência por evento e estado final entre os coletores sobre o mesmo motor, cancelamento após alteração do traço entre duas passagens e limpeza do staging. A saída versão 1 classifica cada ID até o horizonte, incluindo censura. O perfil em fluxo foi especificado para tráfego unidirecional baseline e os perfis HSF e memória conservam suas entradas e verificações anteriores. [Contrato](../docs/phase2/STREAMING.md)
