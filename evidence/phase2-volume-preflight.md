# Pré-verificação do volume experimental

Em 2026-11-26, o perfil Physical Design Engineer avaliou o envelope por análise separada. A coordenação reproduziu a contagem de Bernoulli prevista no [protocolo](../docs/phase1/PROTOCOL.md). A contagem usa SplitMix64, rejeição acima do limiar de denominador 100, e 11.000 ciclos de oferta. O fluxo de destinos é independente, portanto a contagem dispensa materializar destinos e simular tráfego.

| Caso | Semente | Fontes | Numerador | Ofertas contadas |
| --- | ---: | ---: | ---: | ---: |
| Comparação 8×8 | 29 | 64 | 25 | 175.483 |
| Campanha 16×16 | 29 | 256 | 25 | 703.522 |
| H-P1 | 0 | 128 | 5 | 70.156 |

```python
mask = (1 << 64) - 1
cut = (1 << 64) - ((1 << 64) % 100)

def count(seed, sources, numerator):
    state = seed
    offers = 0
    for _ in range(11_000 * sources):
        while True:
            state = (state + 0x9E3779B97F4A7C15) & mask
            z = ((state ^ (state >> 30)) * 0xBF58476D1CE4E5B9) & mask
            z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & mask
            z ^= z >> 31
            if z < cut:
                break
        offers += z % 100 < numerator
    return offers

for case in [(29, 64, 25), (29, 256, 25), (0, 128, 5)]:
    print(case, count(*case))
```

P2-CAP deve evitar materializar um caminho por oferta, preservar o traço integral versionado e medir memória, disco e tempo em entradas representativas do máximo previsto. O pré-registro da campanha principal prevê 9.600 execuções e cerca de 1,73 bilhão de ofertas em expectativa, antes de sensibilidade e hipóteses adicionais. A contagem executada é aritmética de entrada e deixa resultados científicos pendentes. As execuções completas exigem teste de retomada, hashes de entradas e saídas, e orçamento medido antes da coleta. [Limites do adaptador](../docs/phase2/ROUTING.md)
