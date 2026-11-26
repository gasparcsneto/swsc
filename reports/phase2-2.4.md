# HSF abstrato com autorização e replay

O 2.4 adiciona vínculo confiável de ingresso, autorização de faixas, revalidação no commit e na liberação da confirmação, e uma janela finita de replay por sessão de contexto e destino. A operação e a marca do replay são aplicadas no mesmo passo lógico. Reset invalida a geração anterior. A perda de resposta preserva o efeito já comprometido.

O HSF é exercitado pela API Rust e por fixtures determinísticas. A plataforma física, o CLI de simulação e o modelo independente são trabalhos separados. [Uso e limites](../docs/phase2/HSF.md) · [Resultados](../evidence/phase2-2.4.md)
