# Recuperação independente e qualificação SWSC

Data UTC 2026-11-27. Base confirmada em main: `ffb2a54f11e3c321805c39a1dd88b9622ba8007c`. Os PRs #61, #62 e #63 formam a referência operacional. O GitHub forneceu os registros e fontes usados na inspeção. A VM atual apresentou workspace sem checkout do SWSC. A execução usou área nova e nenhuma dependência local da instância produtora. A comparação formal com o identificador privado da VM de origem continua pendente.

## SCES 500 MiB

A listagem da pasta autorizada encontrou exatamente um catálogo esperado. A consulta de metadados retornou 17.185 bytes e compartilhamento desabilitado. A leitura oficial retornou referência autenticada e tamanho de 17.185 bytes, sem bytes locais materializados. A sessão não apresentou uma função de materialização dessa referência para o shell. O SHA-256 do catálogo, os SHA-256 dos 61 envelopes, AEAD, os três brutos e a reconstrução do índice continuam pendentes. IDs privados e referências autenticadas foram excluídos deste registro.

A configuração oficial da instância informou zero vínculos de segredos e a checagem de presença de `SWSC_SCES_KEY_B64` foi negativa. O proprietário deve vincular no Personal Vault, pela configuração oficial de uma tarefa autorizada, os 32 bytes da **chave original** (Base64 privado como variável direta `SWSC_SCES_KEY_B64`). Deve usar uma VM cujo identificador possa ser comparado de forma privada ao da origem e cujo conector materialize os arquivos para o ambiente de execução. A seguir aplica-se o [handoff de recuperação](../docs/phase2/SCES-COLD-HANDOFF.md).

## C07

Python 3.12.14 recalculou SHA-256 dos bytes versionados dos recibos H-S2, do documento de identidade do candidato, do recibo de build, do catálogo de entradas, do TSV de traços e dos recibos de projeção dos controles históricos. Todos coincidiram com os pins. O conjunto H-S2 tem SHA-256 `af599064b14f2a7804aa235510f7898c44d6f986cca9e4dbb45adadc9dcdd517`.

Recalculei os 120 hashes individuais por serialização JSON canônica com quebra de linha final, excluindo de cada par o campo de hash do vínculo. Os 120 IDs baseline e os 120 IDs HSF são únicos em seus braços. Os digests do plano, raiz e checkpoint registrados coincidem entre o conjunto de recibos e a identidade candidata, que declara zero recibos de campanha. O roteiro completo de projeção exige o gerador Rust e a regeneração do plano e dos traços. O binário científico selecionado, seu ambiente e os insumos integrais continuam pendentes de recuperação independente. C07 permanece inativo e o pré-registro foi preservado.

## Transporte

Preservada a janela remota com 108 confirmações registradas. Nenhuma gravação, tentativa de reenvio ou configuração de conta externa foi executada. O [pacote de preparação do Pi](../docs/phase2/sces-rclone-pi/RCLONE-COLD-PREP.md) usa reserva e recibos existentes do SCES. Validamos sintaxe Shell/Python e três casos simulados do processo de transferência: envio e leitura, reentrada e conflito sem sobrescrita. O gerenciador systemd do ambiente não estava disponível para verificação operacional da unidade. Pi, OAuth, cota real, falhas em trânsito, integração autenticada e capacidade sustentada continuam pendentes. B-SCES-REVIEW segue aberto.

## Staging e capacidade

O overlay disponibilizou 32.034.361.344 bytes no início da medição. `fallocate` alocou simultaneamente seis arquivos de 1.324.289.520 bytes e um de 48.822.167 bytes, correspondentes a seis cópias de tamanho do maior bruto histórico e um traço no maior tamanho candidato. O diretório ocupou 7.994.593.280 bytes alocados e o saldo caiu para 24.039.772.160 bytes. A medição é física no overlay para arquivos sintéticos pré-alocados. O maior caso real, seus temporários e a auditoria ponta a ponta seguem sem demonstração. As margens de capacidade remota continuam provisórias. O orçamento preserva a reserva de 1 TB e a retenção integral das 9.600 execuções.

## CI e governança

A tentativa de consultar o Git por HTTPS pela VM falhou na conexão ao proxy. A verificação direta também não resolveu o host. A VM não apresentou Cargo/Rust ou Rust 1.85.1, embora tenha Python, cryptography e Zstandard 1.5.7. Repetir `bash ci/check.sh` requer checkout íntegro no SHA exato, toolchain, rustfmt, Clippy e dependências verificáveis. A consulta do conector por runs vinculadas ao SHA filtrava eventos de PR e trouxe lista vazia. Isso não estabelece estado de runs de push. O B-CI01 segue aberto. Uma execução local independente não equivale à execução oficial do workflow.

O pacote é proposto para revisão. O gate obrigatório de merge não foi executado. C07 e Fase 2.6 seguem bloqueados. O trabalho utilizou os recursos existentes sem contratação adicional e sem alterações no Duke OS.

## Verificações posteriores

Após a inspeção inicial acima, o bootstrap autorizado instalou Rust 1.85.1 e executou `ci/check.sh` offline no head original do PR (#64, `e16c43446adf215b7b402d9820c8bb1942ab50ce`). O gate terminou com código 0, com 82 testes Rust e 140 testes Python reportados. SHA-256 do log: `e3d7cda8c1a2c8aeea5e7e20f6c196ae91367aa21deb93bb8f355b81d722a3f0`. [Registro do bootstrap](https://github.com/gasparcsneto/swsc/pull/64#issuecomment-7209266776)

O [parecer posterior](https://github.com/gasparcsneto/swsc/pull/64#issuecomment-7217564427) motivou a consulta exata por pai e nome, leitura por ID, verificação da conta e ACL, livro persistente da capacidade e testes versionados com AEAD e confirmação SCES simuladas. Foram testadas 1.000 consultas com uma requisição mockada por busca, tamanho de página de dois e recusa de duplicação, paginação ou busca incompleta. Esta é uma medição da quantidade de requisições do cliente, com latência e comportamento do provedor ainda por verificar. O roteiro independente prepara a restauração no Pi via transporte autorizado. A prova Codex→Pi e a restauração com a chave original permanecem pendentes. B-CI01, B-SCES-REVIEW e os gates de C07 e da Fase 2.6 permanecem abertos.
