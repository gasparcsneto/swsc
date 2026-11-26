# P2-STAT · Evidência local

O extrator foi exercitado sobre dois brutos integrais já disponíveis do piloto REGEN, com pins publicados de manifesto, entrada e resultado. A leitura verificou digests, observações e contabilidade antes de gravar os objetos científicos. As saídas foram geradas em /tmp e as referências foram lidas em modo somente leitura. [Contrato de análise](../docs/phase2/SCIENTIFIC-STATISTICS.md) · [Pins de REGEN](../benchmarks/regen/validation-results.json)

| Caso | Ofertas | Bruto (bytes) | Objeto científico (bytes) | Tempo observado (s) | Pico RSS observado (KiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prefixo técnico H-P1 | 65.536 | 134.516.852 | 30.440 | 7,67 | 20.192 |
| H-S2 semente 29, 8×8, carga 25/100 | 175.483 | 384.978.141 | 10.318 | 39,95 | 21.056 |

Os SHA-256 dos objetos são `bf2c76315231a7dc32b7ba77981b47db5a72eba352f5c2dd65fd01d9753b0065` e `9b1266aec0dde6bf9a86fe51803262b79a80f02f90e5b23fe34a5d69ea118f05`, respectivamente. As medições usaram relógio monotônico e o máximo RSS de processos filhos no Linux em sequência. O caso HSF pode ter concorrido com o início da bancada de codecs. Estes tempos descrevem o ambiente observado.

Os testes usam brutos dirigidos de simulador Rust para conferir histogramas de requisição e de resposta contra um leitor separado que conta os registros terminais e associa ofertas por ID. O teste estatístico dos 30 pares verifica o intervalo bootstrap por vetores conferidos em JavaScript BigInt. A agregação incremental de um recibo é confrontada com o plano ainda vazio, os pins e o mesmo par sem substituição. Há também cobertura de falta, métrica nula, adulteração e denominadores topológicos. [Testes](../tests/scientific_statistics_test.py)

A regressão de publicação interrompe a escrita em staging após dois bytes, verifica ausência de publicação, repete até sucesso, verifica a identidade do arquivo no retry e confirma que um conflito preserva a saída anterior. O teste injeta a interrupção em Python. A recuperação durável entre sessões segue pendente.

O prefixo tem finalidade técnica. O caso H-S2 usa uma única semente e mantém respostas desativadas. As fixtures dirigidas exercitam as respostas. C07 e a análise integral seguem pendentes. A retenção vigente e B-P2-6-CAP seguem aplicáveis.
