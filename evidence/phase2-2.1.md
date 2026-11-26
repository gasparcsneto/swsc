# Execução de verificação do motor 2.1

Base de integração `0a2f6d9bc88e634219bb31ecf7a10506177a98b9`. Linux x86_64, Rust 1.85.1, dependências travadas e cache offline. A validação em diretório de compilação limpo executou `SWSC_CARGO_OFFLINE=1 bash ci/check.sh SHA`. Passaram formatação, Clippy com warnings como erros, 10 testes CLI, 16 do motor, build release e comparação byte a byte de dois manifestos.

| Caso | Observação |
| --- | --- |
| V02 | Com banda de 8 bytes/ciclo, latência de 2 ciclos e três saltos, os pacotes de 8 e 16 bytes completam em 8 e 11 ciclos. |
| Arbitragem | Capacidade congelada, prioridade inicial, rodadas e cursor após ociosidade conferidos nos traços. |
| Controles | Reset e revogação sintéticos vencem o commit no mesmo ciclo. Reset preserva a contabilidade de reservas. |
| Limites | Aritmética de ciclo no limite inteiro, filas cheias e horizontes exclusivos mantêm estado terminal ou pendente identificável. |
| Repetibilidade | Normalização JSON, permutação da lista de enlaces e prefixos causais verificados. |

[A API e reprodução](../docs/phase2/ENGINE.md) · [Suíte](../tests/engine.rs) · [Revisão separada da autoria](../reviews/phase2-2.1.md)
