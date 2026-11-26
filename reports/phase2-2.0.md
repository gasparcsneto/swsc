# Fase 2.0 — Infraestrutura científica e ambiente reproduzível

O incremento implementa a validação de cenários e a publicação de manifestos de reprodução no SWSC. O perfil Rust OS Engineer escreveu a biblioteca e o CLI. O perfil Verification Engineer, separado da implementação, escreveu a suíte de integração e revisou o resultado. A revisão foi técnica por IA. O Chief Architect Executivo fixou a base, instalou a toolchain, executou as verificações em um diretório de compilação limpo e consolidou a entrega.

| Critério do 2.0 | Resultado verificado |
| --- | --- |
| Toolchain e dependências travadas | Rust 1.85.1, Cargo.lock versionado, build release e lint com dependências em cache. |
| Configuração válida, inválida e fora dos limites | A suíte cobre esquema v1, geometria, vizinhança, direção de links, falhas simétricas em up/down, filas, limites escalares, política e orçamento agregado. O validador calcula a envoltória de bytes de pacotes sem reservá-los. |
| Reprodutibilidade | Cenários equivalentes produzem manifesto byte a byte idêntico. Teste confere o SHA-256 do cenário canônico. |
| Publicação e preservação | A suíte cobre substituição de manifesto válido, preservação de saída anterior em falhas de validação ou metadado, e remoção de arquivo temporário quando o rename falha. |

A base de trabalho foi `ed10c892407d699840622884c7a60a32ad896d5d`. O manifesto publica a versão do esquema, revisão informada pelo chamador, toolchain fixada, operação de hash, cenário canônico e contadores de orçamento. Trata-se de um artefato de preparação. Saturação, censura e conservação de pacotes serão verificadas nos incrementos que introduzem o motor. A publicação foi exercitada no Linux e a atomicidade testada se refere à visibilidade e às falhas retornadas pelo processo.

[Operação do CLI](../docs/phase2/INFRASTRUCTURE.md) · [Comandos e ambiente](../evidence/phase2-2.0.md) · [Revisão técnica](../reviews/phase2-2.0.md)
