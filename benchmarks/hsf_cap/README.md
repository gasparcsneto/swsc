# Pré-voo da capacidade HSF em fluxo

Este driver prepara duas condições de H-S2 em M0 e um caso de escala opcional. O manifesto congela as entradas para medição de capacidade técnica. As duas condições de H-S2 não abrangem o conjunto de quatro cargas e 30 sementes da campanha. O caso de escala usa 16×16 e está fora do escopo de H-S2. [Protocolo](../../docs/phase1/PROTOCOL.md#7-campanhas-pré-fixadas)

## Proveniência e autoridade

- O gerador CAP-06 reutiliza a mesma receita SplitMix64 do pré-registro e materializa os arquivos originais v1 antes do perfil HSF. Cada SHA do original é conferido com a evidência congelada. A projeção v2 conserva ID, ciclo, origem, destino, tamanho e ordem. Tanto o arquivo original quanto seu hash são retidos. [Gerador](../cap06/tools/preregistered_inputs.py)
- A ordem é XY. Os dois perfis usam malha intacta, enlaces de 16 bytes/ciclo com latência de 2 ciclos, filas de injeção, entrada direcional e recepção de quatro slots e pacotes de 32 bytes. As ofertas ocorrem em `[0,11000)`, a medição em `[1000,11000)` e o horizonte exclusivo é 21.000. O cenário baseline usa ingresso e serviço de zero ciclos. O perfil HSF usa um ciclo no ingresso e dois no serviço.
- Cada origem tem um contexto de ingresso confiável com ID próprio, domínio de bancada compartilhado e geração inicial zero. A identidade confiável é o campo de ingresso e a origem da oferta original é preservada na projeção. Cada destino possui um objeto próprio de 16 bytes. A política autoriza somente escrita no intervalo completo do objeto durante a época inicial. O efeito simbólico da tentativa é o marcador igual ao seu ID. A janela de replay é 64 e o limite de contextos por destino é o número de tiles. Este cenário não gera respostas, atualizações, revogações ou resets. Casos dirigidos cobrem a semântica desses recursos.

## Entradas efetivamente geradas

| Caso | Ofertas | Aquecimento | Coorte | SHA-256 original v1 | SHA-256 projetado v2 |
|---|---:|---:|---:|---|---|
| 8×8, 1/100, semente 0 | 6.937 | 623 | 6.314 | `0933c395355b8b516691f657d190a0219d4d48dc1dea25e1537d2b5795e2511c` | `1cb5577662c73e3e4bf468247df81f10e7ccf0af6b1655e734c5b614d03756be` |
| 8×8, 25/100, semente 29 | 175.483 | 16.003 | 159.480 | `1c4d7c54bab788a09c23d5ffdc825ab92630ca3544609503ca8c3981ceb32c73` | `d4d24789348481a92b5892317c8140f72f4dd48c7e111399963e77b7e7bf2866` |
| Exploratório 16×16, 25/100, semente 29 | 703.522 | 63.751 | 639.771 | `a56d2ed0dce349456a16a0b3ad9a68e8063b492509fd94ed522681122250cf29` | `f3e494f904a1f5b45a664609f4076a9ac37f60ca2eb80ec895f607d5820cd09d` |

Os traços v2 acima ocupam 1.290.850, 33.183.649 e 135.747.999 bytes respectivamente, sem compressão. O rótulo exploratório permanece no manifesto. Os valores descrevem entradas geradas. A execução do motor HSF é uma etapa posterior ao build do executável.

## Reprodução e limites de interpretação

A partir da raiz do repositório, com Python 3.11+ e ferramentas de shell Linux, use um diretório novo para entradas. A opção `--exploratory` acrescenta o caso 16×16.

```bash
python3 -B benchmarks/hsf_cap/prepare.py --out /tmp/swsc-hsf-inputs
bash benchmarks/hsf_cap/run.sh target/release/swsc "$(git rev-parse HEAD)" \
  /tmp/swsc-hsf-inputs hs2-load01-seed00 /tmp/swsc-hsf-low
bash benchmarks/hsf_cap/run.sh target/release/swsc "$(git rev-parse HEAD)" \
  /tmp/swsc-hsf-inputs hs2-load25-seed29 /tmp/swsc-hsf-high
```

O driver aguarda o binário candidato. Para cada caso ele executa os perfis baseline e HSF duas vezes, verifica a identidade byte a byte e retém um arquivo bruto por perfil. Mede o processo simulador com relógio monotônico, CPU e pico RSS Linux em KiB. Registra revisão e hash do binário, argumentos e envelope de host. Os bytes e SHA-256 da saída são os bytes completos sem compressão. Reserve espaço para a segunda cópia temporária, além dos artefatos retidos e da saída concorrente. A medição exclui a geração, o comparador e a conferência Python, que retém metadados por oferta.

O verificador confere identidade das entradas, projeção de todas as ofertas, proveniência no cabeçalho, sequência e conservação dos eventos, cobertura do estado por ID, rodapé e unicidade e conteúdo de cada commit. Exige correlação entre entrega e efeito escrevendo os 16 bytes lógicos esperados no objeto do destino. Uma recusa por capacidade tem classificação distinta. Permissões ou rotas erradas invalidam o caso. O relatório mantém a coorte de ofertas, entregas e censura, p50/p95/p99 por posto mais próximo e os bytes úteis entregues na janela. Em baseline a entrega abstrata é o observável de referência, enquanto no perfil HSF o verificador exige o commit para cada entrega. O pareamento controla o traço, e a diferença entre perfis inclui os atrasos de ingresso e serviço configurados. Os tempos do host dependem do volume de eventos, da política e da escrita de artefatos. As medições não sustentam conclusões de segurança em hardware, desempenho físico ou capacidade da campanha total.

A implementação também usa arquivos auxiliares temporários para localizar originais e replays. Para estas entradas só de originais, a soma lógica máxima do payload sem o cabeçalho, índice de 16 bytes/ID e stamps de 57 bytes/ID é 1.797.212, 45.993.869 e 187.105.066 bytes respectivamente. Calcule a necessidade de espaço somando os temporários ao artefato em publicação, à primeira cópia preservada e aos insumos. Esses valores são derivados do formato dos auxiliares e não medem blocos físicos, cache de páginas ou pico do sistema de arquivos. O RSS do processo não inclui todo o cache de arquivos do cgroup.

## Paridade do coletor

`parity.py` compara fixtures dirigidas de HSF e recusa traços inválidos preservando a saída anterior. `compare_low.py` compara todo o traço 8×8 de carga 0,01 com o coletor, incluindo os eventos de transporte e os commits. O [manifesto versionado](records/inputs.json) fixa os hashes de entrada. O [registro de resultados](records/results.json) guarda os hashes de saída e o SHA exercitado.
