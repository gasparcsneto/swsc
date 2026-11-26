# Verificação independente de SWSC 2.5

O modelo de referência usa Python 3.11+ e a biblioteca padrão. Ele executa cada ciclo do horizonte e implementa sua própria topologia, caminhos, arbitragem, filas, reservas, tempos, scratchpads e controles HSF. Os autores de transporte e endpoints desenvolveram as transições a partir dos contratos normativos. O adaptador Rust em [examples](../examples/phase2_differential.rs) traduz fixtures para as APIs públicas do motor de eventos. Os dois processos compartilham os arquivos de entrada e o formato dos resultados. [Contrato de verificação](../docs/phase1/PROTOCOL.md#6-segundo-modelo-obrigatório)

## Casos dirigidos e invariantes

```sh
cargo build --locked --release --example phase2_differential
python3 verification/differential.py \
  --adapter target/release/examples/phase2_differential --out /tmp/swsc-directed
python3 -m verification.dependency_audit
python3 verification/mutation_checks.py
```

O comparador grava a fixture, as duas saídas e a primeira divergência. Compara eventos, controles, estados e seus ciclos, hops, commits, efeitos, respostas e conhecimento. Os oráculos analíticos conferem independentemente os desempates e os casos V01–V08. Casos inválidos devem ser recusados por ambos. O arquivo guarda diagnósticos, cuja redação pode diferir. Esse harness usa fixtures canônicas do projeto e os negativos enumerados. A validação da entrada pública do simulador principal continua coberta pela suíte Rust. O modo dirigido também reconstrói o estado ativo a cada microfase do segundo modelo. Os mutantes deliberados alteram o comportamento executado para verificar se os oráculos detectam erros de XY, autorização por época e capacidade direcional.

## Traços integrais

```sh
cargo build --locked --release
python3 verification/full_traces.py --out /tmp/swsc-2.5-full --prepare-only
cmp verification/records/frozen-full-inputs.json /tmp/swsc-2.5-full/inputs.json
python3 verification/full_traces.py --out /tmp/swsc-2.5-full \
  --binary target/release/swsc --revision "$(git rev-parse HEAD)"
```

A preparação é anterior à comparação. Os 20 casos usam os mapas M0–M4, os dois algoritmos, as cargas 1/100 e 25/100 e as sementes 0 e 29. A execução produz os registros brutos em NDJSON e dois digests normalizados por caso. Compare a ordem de eventos e a igualdade de estados por ID. O motor principal emite estados terminais junto dos eventos correspondentes. A saída do modelo por ciclos apresenta os mesmos estados ao final em ordem de ID. A separação das duas sequências na comparação preserva os valores e a ordem dos eventos. Ao fim de cada microfase, o modelo reconta reservas e ocupação usando os registros ativos. O comparador verifica também as duas identidades de conservação por microfase e confere o estado contábil de cada ID no horizonte.

O laço por ciclos é a referência para verificação. O custo de análise inclui leitura e comparação dos registros. As fixtures HSF cobrem o perfil abstrato, inclusive tráfego em nome de DMA, modelado como contexto de ingresso provisionado. Comandos de controle pertencem ao harness confiável. Uma tentativa de passar um comando por um pacote de dados é rejeitada pela gramática da operação.

A análise de BookSim fixa a revisão primária e explica as diferenças de contagem de hops e latência. [Nota complementar](../reports/phase2-2.5-booksim.md)
