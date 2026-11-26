# Evidência de execução e retomada

- A contagem exata dos 240 regimes foi reproduzida byte a byte pelo exemplo Rust. As âncoras do CAP-06 e as máximas nas duas geometrias foram conferidas com a implementação Python do gerador. [Dados](../benchmarks/preflight/counts.json)
- Foram verificados os hashes dos 20 artefatos 2.5 comprimidos. A bancada mediu dois artefatos 16×16 XY adicionais, baseline e HSF. [Medições](../benchmarks/preflight/measured-envelope.json)
- A suíte da campanha inclui cinco regressões do plano v1 e sete testes de lote, preservação e integridade v2. Os testes v2 de integração usam o binário SWSC completo. [Testes](../tests/campaign_v2_test.py)
- O validador leu resultados HSF reais e rejeitou incoerências de registros, horizonte e controles. Os ensaios de auditoria reutilizaram saídas integrais H-S2 de 175.483 ofertas e CAP-06 de 703.522 ofertas. [Auditoria baseline](../benchmarks/preflight/baseline-verification.json) Um ensaio separado do validador aceitou a linha sintética com 1.048.576 segmentos, sem truncamento. [Validador](../tools/hsf_result.py) · [Saída verificada](../benchmarks/preflight/hsf-verification.json)

A projeção explica condições não medidas e exclui a coleta integral. [Relatório](../reports/phase2-preflight.md)
