# Evidência · Lote técnico de P2-PREFLIGHT-V3

Fonte histórica do simulador em `e1b33e333691e0c06fbe736e64b64512124dbeed`, binário `34ece4322b82ae7fb3af908fd1ea8afd40d7120317c7a98e11df153ab9d416b9`. O piloto reutilizou dois controles de diversidade CODEC e dois HSF dirigidos com hashes publicados. Seu plano técnico tem SHA-256 `34cbd62b8db3451b0c0d42580f92e54c5433298fab83dc58ec6a51497d282c05` e fica fora da matriz científica. [Controles CODEC](../reports/phase2-codec.md) · [Pins HSF](../benchmarks/hsf_cap/records/directed-parity.json)

```sh
python3 -B benchmarks/cap06/tools/measure_run.py \
  python3 -B benchmarks/eff_preflight/pilot.py \
  --binary "$HISTORICAL_SWSC" --codec "$CODEC_BINARY" \
  --source "$HSF_SOURCE" --attestation "$HSF_SOURCE_ATTESTATION" \
  --diversity "$DIVERSITY_CONTROLS" --hsf "$DIRECTED_HSF" \
  --out "$NEW_LOCAL_DIRECTORY"
python3 -B benchmarks/eff_preflight/budget.py \
  --free-bytes 1818411008 --toolchain-bytes 545418894
```

O medidor Linux registrou 1.941.342.811 ns, 29.400 KiB de pico RSS dos filhos, 1,363 s de CPU usuário e 0,374 s de CPU sistema. O cronômetro interno leu 1.837.456.404 ns. O teste preservou os brutos, manifestos, objetos E e arquivos Zstandard vigentes. O codec candidato foi um artefato adicional. [Driver](../benchmarks/eff_preflight/pilot.py) · [Registros](../benchmarks/eff_preflight/pilot-results.json)

A transação interrompida retornou -15. A mesma âncora permitiu auditar o prefixo e retomar o append. A recuperação dos recibos construiu um índice separado com o mesmo checkpoint. A auditoria conferiu artefatos originais, arquivo Zstandard, objetos científicos e candidato. O filesystem, a VM e o ambiente de execução foram os mesmos. [Relatório](../reports/phase2-eff-preflight.md)
