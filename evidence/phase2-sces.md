# P2-DURABLE-SCES · Evidência do piloto

Base de desenvolvimento `11acaab4ff0cdb69ef9a3c68ba3ee09621d023bd`. Os PRs #48 e #49 registram a prova de integração e o teto de materialização do conector. Este piloto usa uma subpasta privada dedicada da área de testes autorizada. Os objetos SCES são novos, cifrados antes do envio e contêm exclusivamente dados de teste sintéticos. A área de produção ficou intacta. Os testes não alteraram permissões, fontes originais ou registros experimentais. [Antecedente](phase2-native-drive.md) · [Contrato](../docs/phase2/SCES.md)

## Resultados locais

| Entrada | Segmentos ordenados | Empacotar | Restaurar e comparar | Resultado |
| ---: | ---: | ---: | ---: | --- |
| 100 MiB | 12 | 0,658 s | 0,274 s | Igualdade exata |
| 250 MiB | 28 | 0,686 s | 0,765 s | Igualdade exata |
| 500 MiB | 56 | 1,316 s | 1,496 s | Igualdade exata |
| 1 GiB | 114 | 2,651 s | 2,891 s | Igualdade exata |

Subprocessos Linux separados, Rust 1.85.1 e Zstandard CLI 1.5.7. Pico máximo por processo observado de 10.732 KiB. As quatro origens esparsas com faixas repetidas continuam preservadas. A compressibilidade e a deduplicação dessas fixtures não representam os traços da campanha. O registro inclui hashes, alocação do CAS, byte count e medições por etapa. [Bancada](../benchmarks/sces/local_probe.py) · [Resultados](../benchmarks/sces/local-results.json)

O núcleo rejeitou objeto ausente/corrompido, posição repetida/fora de ordem e tamanho inválido. Os testes Python exercitaram envelopes incompatíveis ou truncados, chaves incorretas, SHA cifrado incorreto, limites, conflito de destino, retomada, falhas de publicação e reconstrução SQLite. A revisão separada reproduziu um hot journal por SIGKILL e confirmou o reparo, além de restaurar um segundo artefato sintético local. [Revisão por IA](../reviews/phase2-sces.md)

## Publicação e recuperação com Google Drive

| Unidade confirmada | Bytes cifrados | Upload | Metadados, download e materialização inicial |
| --- | ---: | ---: | ---: |
| Objeto 0 | 9.437.682 | 13,133 s | 5,909 s |
| Objeto 1 | 2.097.314 | 8,974 s | 4,366 s |
| Manifesto | 607 | 7,987 s | 2,964 s |

Resultado de 11.535.603 bytes cifrados confirmados e 23.071.206 bytes materializados nos dois percursos registrados. O artefato bruto tem 11.534.336 bytes, com SHA-256 `4c7ceed3111cfa30681453a8a169fb5c43468306d8b8e740f191f8f9eefa8490`. O manifesto foi enviado depois da confirmação dos dois objetos. Os metadados de cada ID indicaram a pasta de teste e estado privado. Os hashes foram computados a partir dos bytes efetivamente materializados. [Recibo sanitizado](../benchmarks/sces/remote-pilot.json)

A tentativa inicial de conciliar o objeto 0 leu `name` onde o conector apresenta `title`. A tentativa gerou um duplicado. A listagem corrigida detectou as duas cópias. A recuperação usou o ID retornado pela primeira operação e verificou o SHA-256. Ambas as cópias foram preservadas. O total enviado incluindo a cópia foi 20.973.285 bytes. Para o objeto 1, a operação foi interrompida deliberadamente após a resposta de upload. Uma nova invocação viu a reserva persistente e confirmou a cópia existente sem novo upload. O teste comprova retomada entre operações do conector.

O SQLite foi deslocado para preservar a projeção antiga. A reconstrução produziu um plano, dois recibos e uma entrega com resultado idêntico. Em seguida, um percurso frio baixou novamente os três envelopes por ID. Uma sessão POSIX separada, na mesma VM do Codex, restaurou para um CAS novo e uma saída nova. O `cmp` e o SHA-256 integral coincidiram. Uma segunda recuperação local para outra raiz, com o binário final do piloto, confirmou novamente a igualdade em 0,501 s com pico observado de 46.524 KiB. A verificação em outra sessão do Codex com ambiente independente permanece pendente. [Recibo sanitizado](../benchmarks/sces/remote-pilot.json)

## Escopo aceito

- SCES-01/02/05 têm contrato, implementação, testes locais e percurso sintético verificado.
- SCES-03 comprovou reconstrução local até 1 GiB e publicação/retomada no Drive com objetos até 9.437.682 bytes. O teto v1 de 10 MiB permanece. Transferência parcial em trânsito e recuperação em outro ambiente permanecem por qualificar.
- SCES-04/06 têm medições iniciais e orçamento condicional. Faltam cota residual autenticada, limites de transferência, custódia independente da chave e do catálogo e medição de staging, auditoria e taxa sustentada em lote representativo.
- O piloto utilizou os recursos existentes, com as operações nativas autorizadas. A retenção integral, os casos negativos e o pré-registro científico continuam exigidos. B-REGEN-DURABLE, B-P2-6-CAP e o congelamento C07 continuam abertos. [Preflight](../reports/phase2-sces-preflight.md) · [Impedimentos](../BLOCKERS.md)

## Preparação local da automação

A listagem paginada foi exercitada em testes sintéticos com o formato normalizado do conector. A ferramenta rejeitou cadeia incompleta, token cíclico, ID repetido, homônimos sem ID anterior, candidato de tamanho, pasta ou privacidade incompatíveis e o campo bruto `name` desacompanhado de `title`. A saída padrão do processo contém somente o estado. A seleção por ID permanece em arquivo privado, sujeita a readback e verificação de integridade. A qualificação do transporte foi preservada como tarefa separada. [Procedimento](../docs/phase2/SCES.md#reconciliação-local-de-listagem-paginada)

Em leitura autorizada da pasta do piloto sintético, quatro páginas retornaram quatro itens. A listagem omitiu `parent_ids`; consultas oficiais pelo ID exato forneceram o vínculo com a pasta. A ferramenta selecionou o manifesto e a cópia original de um objeto duplicado como candidatos a readback. Recusou três casos sem saída permissiva: pai ausente, homônimos sem ID da tentativa e metadados de outro ID. A verificação usou apenas listagem e metadados na sessão corrente. Nenhum objeto foi transferido ou alterado. Onze testes unitários adicionais cobrem o reconciliador. A recuperação entre ambientes e a automação de publicação continuam pendentes.
