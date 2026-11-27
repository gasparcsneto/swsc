# Análise pareada H-S2 com dois pins de traço

O adaptador recebe um índice de vínculos com SHA-256 fornecido externamente. Ele relê as provas de projeção v1/v2, confere o plano executável e os recibos P2-INDEX e deriva as métricas dos brutos já materializados. Os dois hashes integrais de traço permanecem distintos. [Verificador de projeção](hs2_projection.py) · [Congelamento C07](../../docs/phase2/C07-FREEZE.md)

```sh
python3 -B benchmarks/c07/hs2_analysis.py \
  --bindings "$metadata/hs2-bindings.json" --bindings-sha256 "$bindings_sha256" \
  --bundle "$materialized_inputs" --artifacts "$materialized_results" \
  --output "$analysis_report"
```

O JSON de vínculos tem `schema_version: 1`, `scope`, `freeze_sha256`, `execution_plan`, `pairs` e `receipts`. Cada referência de arquivo tem exatamente `path` e `sha256`. Esses caminhos são relativos ao diretório do próprio JSON de vínculos. As entradas seguem os caminhos internos do manifesto de insumos, relativos a `--bundle`. Os artefatos dos recibos usam caminhos relativos a `--artifacts`. [Recibos P2-INDEX](../../docs/phase2/EFF_INDEX.md)

| Campo | Contrato |
| --- | --- |
| `execution_plan` | Referência ao JSON v2 do plano executável. Cada par usa os IDs lógicos da matriz H-S2 congelada. |
| `pairs` | Lista de `{case, inputs, projection}`. `case` é `hs2-loadNN-seedNN`. `inputs` fixa o manifesto de insumos e `projection` fixa o recibo de projeção rederivado pelo adaptador. |
| `receipts` | Lista de `{id, receipt}`. Cada referência fixa o recibo P2-INDEX v1 do braço. O recibo precisa identificar um artefato `raw` restaurado e verificável. Um braço ainda indisponível fica fora da lista. |

O escopo `historical_controls` usa os [recibos de projeção históricos](hs2-projection-controls.json) e os [resultados de referência](../hsf_cap/records/results.json) como âncoras. As diferenças verificadas nesse escopo são descritivas. O escopo `campaign` exige previamente as 120 provas de entrada, uma para cada combinação de carga e semente, todas vinculadas ao plano executável. Para um par da campanha, gere o recibo individual com `hs2_projection.py` a partir do manifesto autoritativo de insumos. [Pinos e controles](hs2-projection-controls.json)

Para repetir a análise histórica, o [recibo dos controles](hs2-analysis-controls.json) registra a receita `reproduction`. Copie os bytes de cada `published_inputs.source` para o `path` indicado em um diretório novo. Grave cada `metadata.document` no `path` correspondente com a serialização `regen.canonical` e confira todos os SHA-256. Use nesse diretório o `bindings.json` e seu pin. Os quatro brutos ficam nos caminhos de `artifacts` dos recibos e a análise lê esses arquivos em fluxo.

As condições publicam HSF menos baseline em pacotes e bytes úteis por ciclo e nos percentis p50, p95 e p99 da coorte. Sementes ficam em ordem crescente. O cálculo delega média e reamostragem racional exata ao P2-STAT histórico. Uma condição com braço ausente mantém o IC nulo. Se todos os braços existirem e somente parte das métricas estiver definida, aplica-se a regra secundária já estabelecida no protocolo. [Protocolo](../../docs/phase1/PROTOCOL.md#janelas-métricas-e-teste)

A indicação de binário é vinculada ao plano e aos recibos. A validação da mídia de execução, a inclusão de recibos no checkpoint autoritativo, a recuperação durável das entradas e dos brutos e a autorização da campanha têm seus próprios gates. [Plano de retomada](../../docs/phase2/RESUME.md)
