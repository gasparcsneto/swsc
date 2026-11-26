# Entrega do motor determinístico do SWSC

O 2.1 executa trânsito de pacotes sobre rotas explícitas, com estágios finitos, arbitragem round-robin e conservação por ID. O cenário analítico V02 reproduziu 8 e 11 ciclos. O horizonte preserva o estado de pacotes pendentes. A API existente de validação e publicação do 2.0 passou na regressão.

A contagem de ciclos pertence ao modelo. O próximo incremento introduz XY, up*/down*, mapas estáticos de falha e análise de dependências. [Contrato](../docs/phase2/ENGINE.md) · [Evidência](../evidence/phase2-2.1.md)
