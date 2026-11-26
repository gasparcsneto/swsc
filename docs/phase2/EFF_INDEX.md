# Índice incremental de evidências C07

O P2-INDEX mantém um prefixo do plano C07 v2 em SQLite. Cada lote acrescenta recibos em uma transação única. O planejamento e a execução da campanha ficam fora deste índice. Os arquivos de cenário, traço, política, simulador e binário conservam suas referências e hashes no plano original.

## Entradas e identidade

O operador fixa externamente o SHA-256 dos bytes do plano original. A inicialização extrai, na ordem original, ID, perfil, hashes de cenário, traço e política, SHA do simulador, hash do binário, sementes e contagem oferecida. A raiz Merkle SHA-256 vincula a posição, o ID e a identidade de cada linha. Cada lote confere uma prova por nova linha sem reabrir o plano inteiro.

Os recibos ficam em `RECEIPTS/ID.json`. O envelope v1 contém `schema_version`, `id`, `plan_sha256`, `identity`, `original` e `artifacts`. A identidade contém `profile`, `scenario_sha256`, `trace_sha256`, `policy_sha256` (nulo para baseline), `simulator_commit`, `binary_sha256`, `traffic_seed`, `fault_seed` e `offered`. `original` contém `sha256` e `bytes` do resultado bruto já atestado. Cada artefato contém `kind`, `path`, `sha256` e `bytes`; o caminho é relativo à raiz de artefatos e exclui travessia e links simbólicos.

Um recibo precisa apontar para os bytes brutos (`raw`) ou para o par `archive_manifest` e `archive_payload`. O par tem os hashes dos arquivos conferidos e o índice exige que o manifesto Zstandard vincule os digests e tamanhos do bruto e do payload. São aceitos também `regeneration_manifest`, `regeneration_report` e `other` como evidência complementar. A validação semântica do resultado e a verificação lossless integral do arquivo Zstandard pertencem ao produtor do recibo e ao verificador de armazenamento. O índice confere os bytes disponíveis e seu vínculo declarado. O hash externo do plano atesta a identidade dos insumos, enquanto o recibo aprovado atesta o hash do resultado observado. Recibos fornecidos ao índice são entradas confiáveis do operador.

## Operação e limites de confiança

Use Python 3.11+ com SQLite local, uma raiz controlada pelo operador e transações de journal convencional com `synchronous=FULL`. A quantidade máxima de cada lote é 4.096. O programa imprime o checkpoint e seu SHA-256, além dos contadores de trabalho.

```sh
python3 tools/evidence_index.py init --index index.sqlite --plan plan.json --plan-sha256 PLAN_SHA
python3 tools/evidence_index.py append --index index.sqlite --plan-sha256 PLAN_SHA \
  --checkpoint-sha256 PREVIOUS_SHA --receipts receipts --artifacts artifacts --limit 100
python3 tools/evidence_index.py audit --index index.sqlite --plan plan.json --plan-sha256 PLAN_SHA \
  --checkpoint-sha256 LATEST_SHA --receipts receipts --artifacts artifacts --require-complete
python3 tools/evidence_index.py recover --index recovered.sqlite --plan plan.json --plan-sha256 PLAN_SHA \
  --checkpoint-sha256 LATEST_SHA --receipts receipts --artifacts artifacts --count N
```

Depois de cada sucesso, o operador guarda o novo SHA-256 fora do banco e do domínio de recuperação. O checkpoint agrega hash do plano, raiz Merkle, quantidade total, tamanho do prefixo e elo final. A gênese e os elos usam separadores de domínio distintos. Cada elo inclui posição, elo anterior e SHA-256 do JSON canônico do recibo. A auditoria verifica o plano bruto fixado externamente, as provas das linhas, a cadeia completa e todos os artefatos disponíveis. Se o operador fornecer a raiz dos recibos autorizados, ela compara também os recibos externos e internos em sua forma canônica. A opção `--require-complete` exige os 9.600 IDs quando o plano fixado tem 9.600 entradas.

Na retomada incremental, o índice verifica o checkpoint externo, a ponta da cadeia e as provas das linhas do lote. A leitura de recibos e artefatos históricos fica para a auditoria. Um checkpoint ausente, obsoleto ou incompatível bloqueia o append. O banco local pertence ao operador. A verificação pressupõe integridade do código, de SQLite e do ambiente. Ela detecta retrocesso face ao último checkpoint independente. A perda dessa âncora exige recuperar uma cópia confiável. Um banco com histórico corrompido pode manter a ponta intacta até uma auditoria integral. Falha no meio de um lote reverte o lote inteiro. Se o processo falhar depois do commit mas antes de persistir o SHA externo, recupere o prefixo do último checkpoint autorizado em arquivo novo e reavalie o lote sem âncora. A recuperação publica apenas após reproduzir o SHA esperado e preserva destinos existentes.

## Pré-requisitos do adaptador operacional

A integração futura deve emitir um recibo somente após a validação do checkpoint de execução, do resultado bruto e do arquivo, vincular o recibo exato ao plano C07 externo, guardar o checkpoint do índice independentemente e tornar idempotente a reconciliação de casos publicados sem âncora. Ela deve testar concorrência, recuperação após interrupção, falta de espaço durante a produção, hash de resultado e restauração de arquivo. As referências a arquivos no índice pressupõem uma política explícita de retenção no armazenamento. O executável de campanha atual permanece fora desse adaptador.

Os ensaios locais medem o mesmo conjunto fechado de 9.600 recibos em 96 lotes de 100 e em 1.200 lotes de oito. O arquivo bruto de 56 bytes é compartilhado para limitar armazenamento. O ensaio mede contagens de leitura e custo nesta fixture, com projeção aritmética de releitura integral de prefixos. O ensaio não representa o custo de I/O, compressão, retenção ou verificação do C07 real. A avaliação de capacidade da campanha e a autorização da Fase 2.6 seguem pendentes. [Dados dos lotes de 100](../../evidence/phase2-eff-index-fixture.json) · [Dados dos lotes de oito](../../evidence/phase2-eff-index-batch8.json) · [Comando e interpretação](../../evidence/phase2-eff-index.md)
