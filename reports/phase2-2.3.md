# Memória por proprietário e respostas

O 2.3 adiciona pedidos de leitura e escrita serializados pelo serviço do tile proprietário, limites de intervalos e um scratchpad esparso de marcadores simbólicos. Uma resposta é uma tentativa própria, com ID, fila e rota próprias. O resultado registra separadamente o commit, o transporte da resposta e a confirmação. A verificação de dependências inclui a fila dedicada sem manter a posse do serviço enquanto a resposta espera.

As distâncias e ciclos são abstratos. O incremento seguinte integra HSF, com identidade protegida e validação no efeito e na resposta. [Especificação de uso](../docs/phase2/MEMORY.md) · [Evidência](../evidence/phase2-2.3.md)
