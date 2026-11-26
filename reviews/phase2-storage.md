# Parecer técnico P2-STORAGE

O Physical Design Engineer executou a bancada Zstandard. O NoC Engineer implementou e mediu o protótipo binário. O Security Engineer implementou o arquivo transacional. O Verification Engineer, separado dessa autoria, executou 12 testes de caixa preta. A revisão consultiva por IA pelo perfil RISC-V Engineer e Rust OS Engineer conferiu a decisão, as medições, SHA-256, limite de expansão, identidade do arquivo aberto, modos privados, verificação de ida e volta e restauração sem sobrescrita.

O parecer delimitou a concorrência do publicador. A publicação de diretórios usa lock cooperativo em raiz privada. A manipulação manual concorrente e uma falha de sincronização após o rename estão documentadas no ADR. A suíte testou publicadores cooperativos e conflitos existentes. O protótipo de delta permanece restrito ao experimento baseline e os dois hashes restaurados sustentam somente as duas entradas medidas.

A escolha pelo nível 1 segue as medições. O aceite do arquivo preserva todos os dados científicos em representação lossless. A capacidade agregada, a verificação v2 na execução em lotes e as condições da Fase 2.6 seguem no preflight. [ADR](../docs/phase2/STORAGE.md) · [Evidência](../evidence/phase2-storage.md)
