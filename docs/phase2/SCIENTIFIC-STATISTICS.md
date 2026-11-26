# Objetos científicos e inferência pareada

`tools/scientific_statistics.py` transforma evidência já disponível em objetos científicos versionados e calcula contrastes planejados. A ferramenta não executa o simulador. O piloto usa a política de retenção integral vigente. Este esquema de análise é uma entrada para preparar C07 e não completa nem autoriza a coleta 2.6.

## Objeto por execução

```sh
python3 tools/scientific_statistics.py extract \
  --manifest caminho/manifest.json --manifest-sha256 SHA_MANIFESTO \
  --bundle caminho/entradas --result caminho/result.jsonl \
  --original-sha256 SHA_BRUTO --output caminho/objeto.json
```

Os pins externos devem vir de uma fonte autenticada. O extrator verifica manifesto, cenário, política, traço, cabeçalho, horizonte, contabilidade, observações e SHA bruto antes de produzir JSON canônico versão 1. Com `--output`, a publicação usa um staging no mesmo sistema de arquivos e vincula o arquivo completo ao destino exclusivo. Uma repetição com bytes iguais preserva a publicação existente e bytes diferentes fazem o comando falhar. O objeto contém pins de origem, fatores, métricas REGEN e histogramas exatos na forma `[[latência, frequência], ...]` ordenados por latência crescente. Versões do código determinam a transformação e devem ser arquivadas com o plano. Mantenha os brutos integrais sob a política vigente.

Os histogramas cobrem requisições, respostas e confirmações globais e na coorte, quando se aplicam. Uma classe aplicável sem entregas tem histograma vazio. Uma classe ausente tem valor nulo. As razões com denominador zero e os percentis sem observações também são nulos. A censura permanece identificada por estado, com horizonte, último progresso e denominadores originais. Latências usam o ciclo de oferta da respectiva classe. Confirmações usam o ciclo de oferta da requisição. A coorte de resposta e confirmação herda o ciclo da requisição original. Vazão usa ocorrências na janela, incluindo requisições ofertadas antes. Para H-P1, o objeto inclui conectividade física dos pares computação–memória originais e operacionais e maior componente operacional, calculados sem consultar a política de roteamento. Uma entrega HSF acompanha os efeitos e digests validados de v2. Contadores de recusa, descarte e confirmação são observáveis, com validação de autorização e replay sustentada pelos oráculos dirigidos em 2.4/2.5.

## Contraste planejado e recibos

Antes da coleta, o plano v1 fixa `schema_version:1`, `runs` (IDs lógicos únicos) e `contrasts`. Cada contraste contém `id`, `stratum` (fatores esperados), `negative` e `positive` (listas de 30 IDs distintas, em ordem de semente de 0 a 29), `negative_route`, `positive_route`, `metric` (caminho de uma métrica inteira ou racional) e `primary` (booleano). Use os valores de rota do cenário `xy` e `up_down`. O caminho da métrica começa em `observations` implicitamente ou começa explicitamente em `physical_connectivity`. Exemplo de métrica primária de H-N2 no estrato correspondente é `["cohort","requests","delivery_per_offer"]`. O sinal é braço positivo menos negativo. A decisão escalar exige limite inferior estritamente positivo para suporte e limite superior menor ou igual a zero para refutação. H-P1 requer a decisão conjunta da conectividade e dos bytes úteis por oferta conforme o protocolo. O programa emite os dois contrastes escalares para essa avaliação. Os oráculos dirigidos de H-N1, H-N3, H-M1, H-S1 e H-S2 mantêm seus critérios próprios.

A lista de recibos, separada do plano e fixada a cada revisão, usa `schema_version:1`, `plan_sha256` e `runs` (entradas `{id,record,sha256}`). O campo `record` é um caminho relativo à raiz de objetos. O índice pode crescer à medida que os objetos são gerados. O plano, seus contrastes e seus IDs conservam o SHA anterior à coleta. O operador deve vincular recibos e objetos à proveniência revisada. No contraste, a ferramenta confere semente, rota, fatores de estrato, geometria, carga, tamanho, gerador, tráfego materializado, horizonte e janela. Comparações entre roteamentos também exigem mesmo mapa e envelope, exceto pela rota.

```sh
python3 tools/scientific_statistics.py aggregate \
  --plan caminho/plano.json --plan-sha256 SHA_PLANO \
  --receipts caminho/recibos.json --receipts-sha256 SHA_RECIBOS \
  --records caminho/objetos --output caminho/contrastes.json
```

As médias e todos os sorteios trabalham em escala racional exata. Cada contraste reinicia SplitMix64 em `0x6A09E667F3BCC909` e usa rejeição modular. O IC reúne os postos 250 e 9.750 dos 10.000 resultados reamostrados. O braço sem execução fica indisponível. Uma métrica indefinida de execução presente fica disponível com valor nulo. Para um contraste primário, qualquer ausência impede calcular IC. Um contraste exploratório com as 60 execuções disponíveis e pelo menos dois pares definidos pode emitir IC secundário somente sobre os pares definidos, em ordem de semente. Nenhuma semente é substituída.

O extrator trabalha em fluxo com as mesmas duas passagens do verificador REGEN, usa vetores compactos por tentativa e histogramas por latência distinta. A agregação valida os objetos individualmente. A lista de recibos da invocação define o volume relido, e os brutos são desnecessários para essa etapa.

Para analisar por condição, derivar previamente um subplano determinístico contendo todos os contrastes e IDs da condição e registrar seu SHA no inventário do C07 raiz, com versão da regra de derivação. A execução requer o SHA do subplano e de seu índice de recibos. O resultado vincula ambos. Uma interrupção antes de publicar permite repetir o mesmo comando e os mesmos pins. O orquestrador que torna automática a derivação vinculada ao C07 raiz, a atualização incremental por condição e a recuperação em nova sessão permanece pendente. A capacidade completa de armazenamento, custo da auditoria e publicação durável permanecem sob B-P2-6-CAP. [Protocolo](../phase1/PROTOCOL.md)
