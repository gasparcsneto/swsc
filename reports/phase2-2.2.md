# Roteamento e falhas estáticas

O 2.2 calcula rotas XY e up*/down* em mapas estáticos, separa rota roteável de alcançabilidade física e verifica o grafo de dependências antes da injeção. O motor recebe o caminho completo para preservar a fase up/down entre saltos. A evidência cobre todas as 16 máscaras de enlaces de uma malha 2×2 e casos dirigidos adicionais.

O próximo incremento usa o término do serviço para modelar efeitos de memória e respostas best effort. A fila de resposta terá recurso próprio e falha de entrega não deve reverter commit. [Contrato atual](../docs/phase2/ROUTING.md) · [Plano da Fase 2](../docs/phase1/PHASE2_GATE.md)
