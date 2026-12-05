# Ensaio posterior no MacBook Intel

Use o SHA revisado do PR, com Python, Rust e Zstandard já disponíveis no Mac. Execute somente com as fixtures públicas. A chave é derivada de uma frase pública e é descartável. Prepare um checkout e um diretório de saída separados da bancada original. A execução não instala serviços nem configura acesso remoto.

## Verificação local

Na raiz do checkout do Mac ou do Linux, rode:

```sh
python3 -B -m unittest discover -s tests -p distributed_runtime_test.py -v
cargo build --release --locked --offline --bin sces
```

## Linux → MacBook

No Linux produtor, crie um diretório novo.

```sh
python3 -B benchmarks/runtime_recovery/fixture.py export \
  --sces-bin target/release/sces --origin linux --out linux-public-fixture
```

No MacBook, coloque `bundle.json` e `anchor.json` em um diretório de entrada por uma troca de fixture autorizada. Obtenha o valor `anchor_sha256` do recibo do produtor por uma referência confiável separada. Execute sem acesso ao host produtor, cache ou SQLite de origem.

```sh
python3 -B benchmarks/runtime_recovery/fixture.py recover \
  --sces-bin target/release/sces --expect-origin linux \
  --bundle entrada-linux/bundle.json --anchor entrada-linux/anchor.json \
  --anchor-sha256 '<SHA-256 do recibo do produtor>' --out mac-restaurado
```

## MacBook → Linux

No MacBook, rode o mesmo export com `--origin mac --out mac-public-fixture`. Em um Linux independente, rode o recover com `--expect-origin mac`, os dois arquivos dessa emissão, o SHA-256 do seu recibo e um diretório de saída novo, por exemplo `linux-restaurado`. Para retentar uma execução interrompida, use um destino novo e preserve os arquivos da tentativa anterior até conferir o resultado.

O recibo de recuperação deve registrar `producer_platform` e `recovery_platform` distintos na direção esperada, o plano e os dois checkpoints P2-INDEX idênticos aos do produtor e dois brutos autenticados. O destino terá duas saídas `runtime-fixture-*.jsonl` e um SQLite reconstruído a partir do primeiro recibo, com `resumed_from_indexed` igual a 1. Registre também o SHA do checkout e do binário SCES local, a origem independente da âncora e a falta de acesso ao host, cache ou SQLite originais. Confirme as duas direções antes de declarar o ensaio cruzado concluído. B-SCES-RECOVERY de produção tem critérios de custódia e durabilidade próprios.
