# Execução de verificação de memória 2.3

Base integrada `4fbba64bc5cae08e03b16bf12b62e3822acfe8b9`. Linux x86_64, Rust 1.85.1 e dependências locked/offline. `ci/check.sh` passou em formatação, Clippy, build release e smoke. Passaram 49 testes. Foram 2 unitários de dependências, 10 de CLI, 16 do motor, 11 de roteamento e 10 novos de memória.

| Verificação | Resultado |
| --- | --- |
| H-M1 | Escrita e leitura comprometidas nos ciclos 3 e 11. Confirmações em 7 e 15. Dezessete cenários de concorrência confrontados com a ordem de commit. |
| V07 | Faixas válidas e acesso ao último byte de objeto esparso. Operações inválidas preservaram os efeitos anteriores. |
| Retorno perdido | Sem rota de volta ou com FIFO de respostas cheia, o efeito permaneceu comprometido e o conhecimento ficou desconhecido. |
| Captura | Uma leitura preservou o marcador do ciclo do commit mesmo após escrita concorrente antes da confirmação. |
| Contabilidade | Estados e contadores por classe/ID e censura dos pedidos e respostas comparados. Teto de 2²⁰ segmentos testado na fronteira. |

[Contrato e fixture](../docs/phase2/MEMORY.md) · [Testes](../tests/memory.rs) · [Revisão](../reviews/phase2-2.3.md)
