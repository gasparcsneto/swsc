# Preflight da campanha integral da Fase 2

**Decisão operacional em 2026-11-26.** A campanha 2.6 permanece bloqueada. O arquivo sem perdas e a retomada foram verificados por execução. O armazenamento integral estimado supera o disco local observado mesmo na faixa inferior. O proprietário declarou aproximadamente 4.999,93 GB livres no Google One, de 5 TB totais com 0,07 GB usados. Esse saldo atende preliminarmente ao dimensionamento da retenção integral comprimida. A reserva operacional provisória autorizada é de 1.000 GB, ou 20% da capacidade nominal. No cenário central parcial de 148,42 GB, a folga projetada após a reserva é de 3.851,51 GB. A verificação do saldo durante a execução, os limites de transferência, o staging e a recuperação independente permanecem requisitos. [Preflight SCES](phase2-sces-preflight.md) · [Estado](../PROJECT_STATE.json) · [Impedimentos](../BLOCKERS.md)

## Volume fixado no protocolo

A contagem percorreu as janelas de 11.000 ciclos de oferta com SplitMix64, rejeição de palavras fora do múltiplo de 100 e 30 sementes para as duas geometrias. Há 240 regimes de geometria, carga e semente, repetidos 40 vezes pelas combinações de mapa, rota, padrão e tamanho. São 9.600 execuções principais e **1.732.052.880 ofertas exatas**, com 157.390.960 no aquecimento e 1.574.661.920 na coorte. A expectativa anterior é 1.731.840.000. A contagem usa a janela inteira de drenagem do protocolo sem novas ofertas. O máximo observado na enumeração é 705.662 ofertas em 16×16, carga 0,25, semente 21. Em 8×8 é 176.780, semente 13, mesma carga. [Contagem por regime](../benchmarks/preflight/counts.json) · [Protocolo](../docs/phase1/PROTOCOL.md)

A estimativa cobre o núcleo da campanha. Os ensaios de sensibilidade, H-P1, HSF e outros controles acrescentam trabalho e retenção. Os mapas, sementes, denominadores, contrastes e hipóteses do protocolo permanecem aplicáveis. A contagem só antecipa o número de linhas de oferta. O congelamento completo exige materializar e vincular os hashes de cada entrada e versão executável.

## Envelope medido e incerteza

| Projeção das 9.600 execuções | Faixa inferior | Central | Faixa superior |
| --- | ---: | ---: | ---: |
| Traços brutos, TB decimais | 0,979 | 2,316 | 10,528 |
| Traços com Zstandard nível 1, GB decimais | 61,88 | 146,26 | 673,81 |
| Simulação, compressão e descompressão sequenciais, horas | 1,84 | 4,82 | 26,77 |

As bandas são cenários de sensibilidade. A base são os 20 traços 8×8 verificados em 2.5, por mapa, rota e duas cargas, junto dos casos reais M0 em 16×16 para XY e up*/down*. A verificação reconstituiu os SHA-256 dos 20 artefatos compactados. As calibrações de 16×16 usam as medições dos respectivos modos. O estimador interpola entre cargas e aplica fatores de 0,5 e 2 aos coeficientes extremos por célula. Essa amplitude representa incerteza por tamanho de pacote, hotspot, cargas intermediárias, sementes, mapas e variação do ambiente. As bandas não têm interpretação de intervalo estatístico ou limite garantido. [Método e coeficientes](../benchmarks/preflight/measured-envelope.json) · [Estimador](../benchmarks/preflight/estimate.py)

O tempo estima o subtotal sequencial do simulador e do codec. Geração de traços, auditoria de registros por ID, sincronização em disco, reconstrução de configuração e retomadas acrescentam tempo. O executor revalida os checkpoints completos antes do próximo caso em cada chamada. Para 9.600 casos, lotes de oito com nova chamada a cada lote geram **5.755.200 verificações de checkpoints anteriores**, sem contar uma chamada final só de verificação. Esse custo depende da estratégia de lote e deve entrar em nova avaliação antes de qualquer coleta. O subtotal da tabela não dimensiona esse custo.

A auditoria Python de um bruto baseline de 621.708.059 bytes mediu 14,485 s e 13.312 KiB de RSS. Aplicar somente esse custo por byte às três projeções brutas acrescentaria 6,34, 14,99 ou 68,14 horas por uma passagem. Trata-se da sensibilidade a uma âncora, sem variação de parser, cache ou perfis. A leitura HSF independente de 384.978.141 bytes mediu 26,648 s e 12.288 KiB, registrada separadamente. [Baseline](../benchmarks/preflight/baseline-verification.json) · [HSF](../benchmarks/preflight/hsf-verification.json)

O overlay compartilhado por `/workspace` e `/tmp` tinha 33,77 GB totais e 7,50 GB livres na medição do envelope. A cota de CPU é de quatro vCPUs e o cgroup tem teto de 16 GiB, com cerca de 4,53 GB em uso na medição. O maior staging bruto observado foi 1.324.289.520 bytes para HSF 16×16 exploratório, além de spools de até 187.105.105 bytes, arquivo compactado e arquivos já retidos. A retomada também precisa materializar um bruto de cada vez. Em traços com capturas extensas, o custo do validador depende do maior registro de leitura. Meça o vértice de staging mais exigente antes de aumentar a concorrência. [Dados do ambiente e staging](../benchmarks/preflight/measured-envelope.json) · [Ensaio HSF](../evidence/phase2-hsf-cap.md)

O status do ambiente Codex Cloud confirmou execução corrente e não expôs prazo de sessão, cota restante ou disponibilidade contínua. A documentação da OpenAI indica recuperação padrão do estado salvo por até sete dias após o último início de turno ou retomada. Uma nova tarefa usa workspace separado. Use esse mecanismo para retomar lotes no mesmo ambiente e trate a retenção científica de longo prazo como condição própria. [Codex Cloud](https://help.openai.com/en/articles/20001545-using-codex-cloud) · [Limites de uso por plano](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)

## Capacidade declarada e reserva operacional

A âncora inicial de **4.999,93 GB** vem da declaração do proprietário em 2026-11-26. Subtraída a reserva provisória de **1.000 GB**, restam **3.999,93 GB** para o dimensionamento. A tabela combina o subtotal integral parcial de resultados Zstd L1 com entradas, manifestos científicos, E, ferramentas e índice. As bandas usam GB decimais e permanecem projeções. [Base SCES](phase2-sces-preflight.md#volume-e-objetos) · [Envelope P2-EFF](../benchmarks/eff_preflight/projected-envelope.json)

| Banda | Subtotal integral parcial | Folga após a reserva e o subtotal |
| --- | ---: | ---: |
| Baixa | 63,84 GB | 3.936,09 GB |
| Central | 148,42 GB | 3.851,51 GB |
| Alta | 676,88 GB | 3.323,05 GB |

Antes de admitir um lote, confirmar saldo recente com o proprietário e descontar novos objetos e duplicatas desde a âncora, incluindo commits, órfãos e custos pendentes de gravações ainda sem conciliação. Reancorar com gravações pausadas e horário de corte documentado. Conservar o extrato e subtrair da nova âncora somente os débitos ainda fora do novo saldo. A condição conservadora exige proteger a reserva e cobrir o acervo restante, evidências auxiliares, contingência D, cópias, órfãos e staging remoto previsto. O staging local, a janela de transferência, o tempo de auditoria e a recuperação independente têm requisitos próprios. A folga da tabela antecede essas verificações e parcelas adicionais. [Controle do saldo](phase2-sces-preflight.md#controle-operacional-do-saldo) · [Retomada](../docs/phase2/RESUME.md)

## Execução retomável

A v2 vincula todo o plano, binário, revisão, sementes, configuração, política HSF, traço, horizonte e contagem. Cada lote publica execuções completas. O checkpoint só referencia o arquivo após verificação do resultado bruto e da compactação sem perdas. A retomada rederiva o manifesto canônico do cenário, confere tamanho e hash no CAS, valida o espaço para restaurar e relê o resultado. O validador HSF é estrutural, vincula os controles à política fixada e verifica a ordem global, commits, respostas, confirmações, IDs, conservação e censura. Os testes diferenciais de 2.5 e HSF cobrem a semântica de autorização, replay e reset no binário. [Operação](../docs/phase2/RESUME.md) · [Execução diferencial](../evidence/phase2-hsf-cap.md)

O teste local usou o binário real para lotes baseline e HSF, retomada após indisponibilidade temporária do traço, restauração verificável, deduplicação e casos de corrupção. Rejeitou política alterada, plano reduzido, arquivo corrompido, manifesto de cenário incompatível mesmo com hash interno refeito e divergência de tamanho. A barreira de espaço evitou lançar um simulador. Um validador separado releu as 175.483 ofertas já produzidas em H-S2. [Testes de retomada](../tests/campaign_v2_test.py) · [Validação da saída integral](../benchmarks/preflight/hsf-verification.json)

## Gate de entrada em 2.6

1. Comprovar retenção durável sem custo adicional para todos os traços obrigatórios e temporários, incluindo hashes e restauração. A capacidade deve ser demonstrada para a representação adotada.
2. Verificar saldo, reserva e custos conservadores antes de programar lotes. Atualizar o orçamento de tempo end-to-end com retomada, auditoria, geração, verificação e limites de sessão. Medir o staging do maior caso.
3. Fixar o plano científico completo com hashes de cenário, política, traços, revisão, binário, universos de mapas e sementes, multiplicidades, janelas e denominadores. Reexecutar C07 e a verificação de reconstrução no plano fixado.
4. Registrar os itens satisfeitos no estado e conferir a revisão exata. Se os recursos disponíveis continuarem abaixo do envelope necessário, preservar a campanha bloqueada sob Zero Additional Cost. Qualquer mudança de protocolo segue decisão científica anterior à coleta.

B-CI01 segue aberto. Os gates executados foram locais e reproduzíveis. [CI](ci-b-ci01.md) · [Verificação](../docs/phase1/PHASE2_GATE.md)
