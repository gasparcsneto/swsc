# Validação independente de capacidade SWSC v1

Este diretório contém ferramentas locais para os casos de capacidade de CAP-02, CAP-03 e CAP-06. O gerador aplica a receita do pré-registro da Fase 2 aos perfis explicitamente selecionados. O oráculo valida os estados terminais e compara as transições do coletor com as do fluxo incremental. O status de todo resultado é `technical_only`. Prefixos são entradas de fronteira, preservam os IDs, ciclos e mapa do traço original e não substituem a campanha científica.

## Entradas e proveniência

| Perfil | Ofertas completas | Aquecimento | Coorte de medição | SHA-256 do NDJSON completo |
| --- | ---: | ---: | ---: | --- |
| H-P1, semente 0 | 70.156 | 6.392 | 63.764 | `cce991f343ad40f369127ddccd431f16b39ca94c5761df5f9a7fec54dec90359` |
| 8×8, semente 29, carga 25/100 | 175.483 | 16.003 | 159.480 | `1c4d7c54bab788a09c23d5ffdc825ab92630ca3544609503ca8c3981ceb32c73` |
| 16×16, semente 29, carga 25/100 | 703.522 | 63.751 | 639.771 | `a56d2ed0dce349456a16a0b3ad9a68e8063b492509fd94ed522681122250cf29` |

Os três perfis acima usam tráfego uniforme, pacotes de 32 bytes e janela de oferta de 11.000 ciclos. O H-P1 gera apenas pares computação→memória dos 128 tiles de cada metade, mesmo quando o mapa torna um par indisponível. O cenário de capacidade H-P1 seleciona o mapa original `edge-dispersed-5` da semente 0, com 24 arestas físicas removidas. O controle concentrado também remove 24 arestas e tem zero pares originais computação→memória conectados, contra 16.384 no disperso dessa semente. Isso é uma propriedade do mapa. A comparação científica exige as condições e sementes do protocolo. Os casos 8×8 e 16×16 usam M0 e roteamento up*/down*. A contagem geométrica dos mapas da campanha principal inclui pares locais. O processo uniforme de ofertas exclui autoenvio.

Os prefixos de H-P1 de 65.535, 65.536 e 65.537 linhas de oferta têm 59.143, 59.144 e 59.145 linhas na coorte. O de 65.536 termina no ciclo 10.283 e tem hash `16d18a7da8b2af69c750714808497f29425d8b3eb8b36ce0b3f93c10e181e7a0`. A janela de medição continua sendo `[1000,11000)` e a drenagem continua até 21.000 ciclos exclusivos. A largura de banda, a capacidade de filas e o mapa são os mesmos do caso completo. O resumo registra o hash dos bytes NDJSON descomprimidos incluindo o cabeçalho e o LF. Quando a opção hotspot é usada, o resultado zero do sorteio binário escolhe o hotspot.

## Reproduzir localmente

Em checkout Git com histórico, Rust 1.85.1 e cache de dependências, execute `bash benchmarks/cap06/reproduce.sh` a partir da raiz. O script gera os cinco casos, executa duas vezes cada caso com o candidato e compara o prefixo com a linha de base. Reserve espaço para os resultados retidos e as duas cópias do maior resultado durante a comparação. A trilha do coletor antigo é de referência para o mesmo motor e não representa o segundo motor independente exigido no 2.5.

As invocações individuais abaixo são relativas a `benchmarks/cap06/`.

Requer Python 3.10 ou posterior. A execução local usou Python 3.12.14. O gerador e o verificador usam apenas a biblioteca padrão. O adaptador Rust de referência está separado da implementação de streaming. O script de reprodução cria um checkout temporário `../baseline` do SHA `880878b74d9d60b3b7cd1cd7a69a19d9f8d1a4b2` ao lado do adaptador do coletor. Para o candidato usa `7cc3216577f02bb0f730094691a900b7a2bfcbb2`. Os 24 blobs do código, testes e manifestos que foram medidos no snapshot local coincidem com o candidato no GitHub. O identificador local do snapshot é preservado no campo de revisão do cabeçalho a fim de reproduzir o hash completo do artefato. [Hashes dos blobs](evidence/candidate-source-blobs.txt)

```sh
python -m unittest discover -s tools -p 'test_*.py'
python tools/preregistered_inputs.py hp1-seed0 --prefix 65536 \
  --trace /tmp/hp1-prefix.jsonl --scenario /tmp/hp1-prefix-scenario.json \
  --map edge-dispersed-5 > /tmp/hp1-prefix-summary.json
```

O CLI candidato consome o cenário, o traço e seu SHA-256. O argumento de commit identifica o snapshot do candidato. O adaptador de referência exporta os observáveis do coletor no mesmo formato, em um artefato independente, quando a entrada cabe no limite original.

```sh
python tools/result_oracle.py --trace /tmp/hp1-prefix.jsonl \
  --trace-summary /tmp/hp1-prefix-summary.json --scenario /tmp/hp1-prefix-scenario.json \
  --result /tmp/new-result.jsonl --reference /tmp/old-result.jsonl --reference-format stream
```

O oráculo verifica o vínculo de proveniência, uma oferta e um estado por ID, cronologia, admissão consistente, conservação, razões de recusa e descarte, contadores e rodapé. A equivalência exige igualdade da sequência canônica de eventos e dos estados em ordem de ID. Para diferença, registra o primeiro evento ou ID que diverge. As razões são numerador e denominador inteiros. Os percentis usam posto mais próximo e ficam nulos na ausência de amostras. A vazão considera commits na janela, enquanto a latência e as taxas de entrega seguem as tentativas da coorte até o horizonte. A censura conserva os IDs em trânsito ou pendentes.

Os testes dos próprios oráculos usam registros pequenos escritos à mão. O medidor separado `tools/measure_run.py` registra tempo monotônico e RSS máximo do subprocesso Linux, em KiB, sem instrumentar o simulador. As medidas são observações de bancada deste host e não caracterizam desempenho de wafer ou disponibilidade da campanha completa.

`tools/verify_case.sh` executa duas repetições sequenciais. Retém o primeiro artefato, compara bytes integrais com `cmp` e registra o SHA-256, o tamanho, a verificação de ledger e as duas observações de execução. O diretório de saída deve existir. O primeiro resultado e os relatórios são saídas do ensaio.

```sh
bash tools/verify_case.sh "$candidate_binary" "$candidate_sha" \
  /tmp/hp1-prefix-scenario.json /tmp/hp1-prefix.jsonl \
  /tmp/hp1-prefix-summary.json /tmp/hp1-cap-check
```

Para os cinco casos fixados, `tools/summarize_capacity.py` consolida os relatórios e as observações em JSON. Os hashes dos artefatos brutos permitem verificar uma reprodução sem adicionar os arquivos completos de centenas de MiB ao repositório. Os resultados de capacidade não fecham a comparação científica nem a revisão do segundo motor independente.
