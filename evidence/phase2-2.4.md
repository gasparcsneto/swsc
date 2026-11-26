# Execução de verificação do HSF abstrato 2.4

Base integrada `1092b6db411104f0f6362913597d2db4c221aa1e`. Linux x86_64, Rust 1.85.1, Cargo locked/offline. O script `ci/check.sh` executou formatação, Clippy, 65 testes, build release e smoke. Passaram 2 unitários de dependências, 10 testes do CLI, 16 do motor, 11 de roteamento, 10 de memória e 16 do HSF.

- V05 e H-S1 verificaram vínculo com o ingresso confiável da fixture, negação por padrão e recusa de acesso fora do intervalo ou do destino. Um perfil de controle forneceu referência.
- V06 verificou revogação no ciclo do commit, geração obsoleta após reset e resposta obsoleta sem confirmação. Um efeito válido já comprometido foi preservado.
- O modelo aceitou sequências inéditas fora de ordem quando dentro da janela, recusou duplicatas e entradas antigas, separou sessões de contextos e verificou o teto de regras. O estímulo de duplicata é parte do harness de laboratório.
- H-S2 conferiu demoras configuradas no modelo. Censura e saturação da resposta preservaram contabilidade e conhecimento observável exatamente conforme a fixture.

Os casos validam o modelo abstrato. Criptografia, DMA real, perdas correlacionadas, segurança física e comparação científica entre implementações permanecem fora destas medições. [Contrato](../docs/phase2/HSF.md) · [Testes](../tests/hsf.rs)
