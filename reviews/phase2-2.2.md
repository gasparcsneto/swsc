# Revisão técnica da NoC 2.2

O perfil NoC Engineer escreveu a implementação. O perfil Verification Engineer escreveu as integrações e conferiu os resultados com oráculos de alcançabilidade e ordem de rotas. A revisão técnica por IA foi separada da autoria da implementação.

O desempate up*/down* passou a seguir N, E, S, W em vez de ID crescente do vizinho. O teste de regressão confere o caminho [2,5,4,3,0] no caso de empate da malha 3×3. O diagnóstico de ciclo preserva a cadeia e a rota que originou cada aresta. A avaliação de dependências cobre recursos e rotas estáticas do modo unidirecional. O alcance de provas de vivacidade depende da disponibilidade dos consumidores, da arbitragem e do serviço descritos na especificação.

A capacidade dos maiores cenários foi registrada para o 2.6. Falhas dinâmicas, fila de resposta, consistência de memória, autorização e modelo independente de simulação permanecem em incrementos próprios. [Evidências](../evidence/phase2-2.2.md)
