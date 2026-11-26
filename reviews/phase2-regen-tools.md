# Revisão técnica independente das ferramentas de regeneração

**Parecer inicial.** A associação entre `source_commit` e os bytes reconstruídos deve bloquear o merge até correção. Os testes de reconstrução históricos e o inventário externo de blobs complementam a evidência, mas a ferramenta precisa aplicar o vínculo em cada captura e reconstrução.

## Impeditivo de proveniência Git

[`attest_source`](../tools/regen.py) verifica o `HEAD` quando `.git` está presente e confere os arquivos locais contra os hashes informados no próprio manifesto ou plano. Um checkout com `HEAD` correto, `src/*.rs` alterado e hashes do plano atualizados ainda passa pela atestação. Um export sem `.git` pula a verificação de commit. A reconstrução pode ser exata em relação à referência local e ainda atribuir os bytes de fonte ao commit errado.

A aceitação exige confrontar a lista e os bytes da closure (`Cargo.toml`, `Cargo.lock`, `rust-toolchain.toml` e fontes Rust) com o objeto do commit pinado. Caso exports sejam suportados, associe-os à atestação externa de blobs desse commit de forma verificável. Cubra com regressão checkout alterado com hash de plano atualizado, export sem atestação caso recusado e checkout exato. `wire_commit` identifica o cabeçalho histórico e pode diferir de `source_commit`.

## Evidência técnica e limites

- [`regen.py`](../tools/regen.py) exige SHA-256 externo para ler o manifesto canônico. Relaciona os pins de cenário, traço e política ao cabeçalho do resultado, reconfirma configuração e horizonte com `publish` do simulador pinado e compara observações e bytes antes de publicar. Para binário fornecido, o SHA-256 prova igualdade com a referência, cuja associação à compilação precisa vir da evidência de origem. No caminho de compilação local, `--offline --locked`, as versões e o SHA-256 do executável reconstruído são exigidos. O cache e o ambiente local de execução fazem parte das premissas operacionais. A portabilidade entre caches requer demonstração. Igualdade científica diagnóstica não substitui igualdade do binário ou de bytes.
- Os destinos passam por criação exclusiva e a reconstrução publica o par `result.jsonl`/`report.json` em diretório privado usando `renameat2(RENAME_NOREPLACE)` no Linux. Uma colisão aceita apenas o par esperado, com proprietário e permissões privadas. A captura publica o manifesto sem substituir o destino. Os arquivos lidos recebem checagens de tipo e de estabilidade. A operação supõe diretórios pais sob controle do operador, porque a validação dos ancestrais e a resolução posterior do caminho são chamadas distintas. Permissões dos temporários e publicação exclusiva também não certificam durabilidade em qualquer sistema de arquivos.
- [`regen_observations.py`](../tools/regen_observations.py) valida v1/v2 com os leitores já usados em campanha, recalcula o hash integral em segunda passagem e mantém digests separados para sequência, terminais, commits, efeitos, respostas e confirmações. Usa percentis exatos por posto inteiro e diferencia coorte por ciclo de oferta de throughput por ciclo de entrega. Janela de medição e bytes de cabeçalho são parâmetros pinados pelo plano de auditoria. Os resultados precisam manter esses parâmetros pré-fixados. Os vetores crescem com o número de ofertas e os histogramas com o número de latências distintas, o que deve entrar no orçamento de staging e reauditoria. O leitor oferece observação do wire, e a validação independente de semântica continua vinculada aos oráculos da campanha.

A revisão cobre apenas ferramentas e suas interfaces. A retenção integral permanece vigente e a campanha 2.6 permanece bloqueada.

Foram executados os 13 testes de caixa-preta em `tests/regen_test.py` com o executável release HSF disponível no workspace e Rust 1.85.1. Todos passaram na versão inicial. Essa bateria cobre corrupção, colisão, falhas e interrupção. O teste de alteração do lockfile conserva o hash antigo e, por isso, não cobre a alteração simultânea do arquivo e do hash enquanto se mantém o commit original.

## Reavaliação após a correção

**Parecer técnico favorável para as ferramentas nos hashes abaixo.** O impeditivo de proveniência foi sanado. `checkout_blobs` lista a closure a partir do objeto pinado com substituições Git desligadas. `attest_source` compara o inventário, o SHA-256 e o objeto blob de cada arquivo antes de copiá-lo ao snapshot privado. Um export exige recibo de inventário com SHA-256 externo e commit correspondente. A confiança no export depende da origem autenticada do pin do recibo.

A identidade das quatro fontes do verificador entra no manifesto. Rebuild revalida a identidade e conserva os requisitos de binário e resultado byte a byte. Um resultado estruturalmente válido e divergente só pode ser publicado no destino diagnóstico separado e exclusivo, marcado como `divergent`, com retorno de falha. O hash do binário é conferido antes da reprodução oficial. Um eventual experimento com binário recompilado e incompatível fica fora dessa via de validação.

| Fonte revisada | SHA-256 |
| --- | --- |
| `tools/regen.py` | `33b36e18570199ea16f0cc62e8851de511f3644d093d14cf52693c291c701e17` |
| `tools/regen_observations.py` | `e0251dae5e1af55daf05f81ab8823bde41a19bdce116742b898ba4413bb24834` |
| `tools/campaign.py` | `ad1468ca1c904e83ab8d067b80cd4a4dad0c9a66c4ca96b9832f8bbf9c2dd295` |
| `tools/hsf_result.py` | `72c5e56e83348aa59189d4e38b10005dcd27ba49f2193308663e6fab9cf54dfc` |

No mesmo ambiente, a suíte voltou a passar 13/13. Executei ainda três verificações pontuais com o harness independente. Fonte alterada com pin SHA-256 atualizado e HEAD preservado foi rejeitada por divergência de blob. Export sem recibo ou com SHA-256 incorreto foi rejeitado e o recibo correto permitiu a captura. Referência autenticada com divergência de bytes produziu somente o diagnóstico, com status de falha e ausência do destino oficial.

| Critérios | Escopo deste parecer |
| --- | --- |
| C01–C02 | Digests preservam a sequência auditada e seus estados. Ordenação do motor, reservas, grafo de canais e vivacidade continuam apoiados pela verificação dos incrementos. |
| C03–C05 | O perfil HSF mantém entradas e controles pinados e digests separados para commit, efeito, resposta e confirmação. Replay, ingresso e delegação continuam sujeitos aos oráculos HSF. |
| C06 | Regeneração usa o mesmo simulador. O diferencial 2.5 permanece a evidência do modelo independente. |
| C07 | Sementes, janela, entradas e observações são pinadas por execução. Plano pré-coleta completo, análise pareada e cobertura da campanha continuam pendentes. |
| C08 | As verificações cobrem rejeição, interrupção, colisão e integridade da publicação no piloto. Capacidade durável e orçamento do universo completo continuam pendentes. |

O parecer técnico tem escopo restrito à revisão, aos testes e aos hashes acima. Adoção de retenção híbrida exige decisão formal separada. B-P2-6-CAP permanece aberto e a campanha 2.6 bloqueada.
