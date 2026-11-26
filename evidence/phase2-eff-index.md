# P2-INDEX · evidência da fixture fechada

Medição local em 26 de novembro de 2026 sobre a implementação candidata, com Python 3.12.14, SQLite 3.53.1 e Linux x86_64. O ensaio usa 9.600 IDs alternados entre perfis baseline e HSF, campos sintéticos de sementes e um artefato bruto de 56 bytes compartilhado. Não executa o simulador. O código gera os recibos e a ordem de forma determinística. [Fixture](../benchmarks/eff_index_fixture.py) · [Saída bruta](phase2-eff-index-fixture.json)

```sh
python3 -B -m unittest discover -s tests -p evidence_index_test.py -v
python3 -B benchmarks/eff_index_fixture.py
python3 -B benchmarks/eff_index_fixture.py --batch-size 8
```

| Operação | Unidades de trabalho | Tempo medido |
| --- | --- | --- |
| Gerar plano, artefato e 9.600 recibos | 96 lotes de 100 | 0,876 s |
| Inicializar índice | 9.600 linhas de plano | 0,216 s |
| Acrescentar todos os lotes | 9.600 recibos, 9.600 provas de plano, 95 pontas | 1,179 s |
| Auditar completamente | 9.600 recibos internos, 9.600 externos, 537.600 B de artefato | 0,974 s |
| Recuperar em novo arquivo | 9.600 recibos autoritativos, mesmo SHA-256 de checkpoint | 1,035 s |

Os 96 lotes leram 7.715.593 B de recibos e 537.600 B de artefato. O primeiro e o último lote leram 100 recibos novos cada. A releitura integral dos prefixos após cada lote exigiria `100 × (1 + … + 96) = 465.600` verificações de recibos, 374.044.899 B de recibos e 26.073.600 B do artefato sintético. Esses valores formam uma projeção aritmética de trabalho, sem medição de tempo do fluxo anterior para esta fixture. Uma leitura da ponta por lote não verifica o histórico novamente.

O pico de RSS do processo foi 32.272 KiB. O índice tinha 23.482.368 B, assim como a cópia recuperada. O total de blocos alocados em arquivos retidos ao fim foi 89.174.016 B, incluindo os dois índices e as entradas. Esse total é uma fotografia da retenção da fixture, com temporários de SQLite fora da medição. Tempo, RSS e armazenamento não caracterizam uma execução real do C07. A auditoria e a recuperação foram medidas fora do caminho incremental.

## Lotes de oito

O mesmo plano produziu o mesmo checkpoint final SHA-256 `778478712131cd24db74be35d1eaab757233f2a1de963a6ee8e1b91e9e7c0e78` tanto em lotes de 100 quanto de oito. Em 1.200 transações o caminho incremental levou 3,595236 s, com 9.600 recibos, 9.600 provas de plano, 1.199 pontas, 7.715.593 B lidos em recibos e 537.600 B lidos em artefato. O primeiro lote leu oito recibos e nenhuma ponta. O último leu oito recibos e uma ponta.

Uma verificação completa antes de cada lote releria `8 × (0 + … + 1.199) = 5.755.200` execuções anteriores, além das 9.600 novas. A releitura integral dos prefixos já com o novo lote produziria 5.764.800 verificações ao todo, 4.631.196.517 B lógicos de recibos e 322.828.800 B lógicos de artefato nesta fixture. Esses bytes foram calculados, sem materializar os prefixos.

A auditoria levou 1,068071 s e a recuperação 1,028577 s. O pico foi de 32.364 KiB de RSS. O total de blocos alocados retidos ao fim foi 89.178.112 B, incluindo as duas cópias do índice. [Saída bruta dos lotes de oito](phase2-eff-index-batch8.json)
