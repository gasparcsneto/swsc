# Manifesto científico e reconstrução exata · v1

O piloto de REGEN captura observáveis de resultados em fluxo baseline v1 e HSF v2. A origem da referência é um resultado já preservado. A ferramenta reconstrói uma execução completa do ciclo zero com o mesmo simulador e as mesmas entradas e compara os bytes publicados, eventos, estados terminais, contabilidade, censura e métricas. A retenção integral continua em vigor durante o piloto. [Proposta científica](REGEN-PROTOCOL-PROPOSAL.md) · [Armazenamento vigente](STORAGE.md)

## Insumos de confiança

- Use Python 3.11+ e Linux, com um destino privado sob controle do operador que suporte sincronia de arquivos e publicação por `renameat2(RENAME_NOREPLACE)`. Mantenha os arquivos e diretórios ancestrais fora do controle de outros escritores.
- Separe a revisão Git que fornece a fonte do identificador emitido no protocolo. Em um checkout, use o commit original em `HEAD` e preserve a árvore das fontes em bytes. Para um export com `Cargo.toml`, `Cargo.lock`, `rust-toolchain.toml` e `src/**/*.rs`, forneça um atestado externo de blobs Git com `schema_version: 1`, `source_commit` e `blobs` (objeto caminho → SHA Git). Ancore o SHA-256 desse atestado em um inventário confiável que tenha conferido o commit e a árvore no repositório original.
- Conserve o executável exato, a versão do Rust e do Cargo, o alvo, os insumos do build e os arquivos de dependências para o cache offline. O SHA-256 do executável é obrigatório mesmo na compilação a partir das fontes. O caminho absoluto de caches, componentes nativos e linker podem alterar o executável mesmo com as mesmas versões de crates. Porte ou troca de toolchain requer estudo separado.
- Conserve a configuração, o traço integral e a política HSF, quando aplicável. Use um diretório de entradas com caminhos relativos e hashes registrados. Guarde o resultado original, os vínculos de proveniência e as evidências de falha. Mantenha o digest de referência fora do diretório de staging em um índice protegido.

## Capturar

O spec JSON v1 descreve `id`, `profile` (`baseline` ou `hsf`), `provenance` (commits da fonte e da publicação, SHA-256 do executável, saída de `rustc -vV` e de `cargo -V` e hashes SHA-256 da árvore), `inputs` (`scenario`, `trace`, `policy`, cada qual com caminho e SHA-256, com política nula para o baseline) e `experiment` (sementes de tráfego e falhas, algoritmo/versão do gerador, horizonte, ofertas, janela de medição, bytes de cabeçalho, classificação e referência histórica). A configuração normalizada publicada inclui topologia, mapa, parâmetros, capacidade, tempos e regras. O manifesto contém a configuração, o fechamento de dependências, o estado observado e os digests de auditoria. Cada digest de sequência usa a ordem publicada pelo perfil. O SHA-256 do resultado cobre todos os bytes, incluindo o cabeçalho, os registros de controle e o LF final.

```sh
python3 tools/regen.py capture --spec run.spec.json --original original.jsonl \
  --bundle inputs --source swsc-source --binary preserved/swsc \
  --output run.manifest.json
```

Para export, acrescente `--source-attestation tree.json --source-attestation-sha256 <SHA-256 vindo do índice>` aos dois comandos. Registre a saída de `capture` como o digest do manifesto em um registro independente da cópia a verificar. Use o SHA-256 original do bruto como referência histórica, quando disponível.

## Reconstruir e retomar

```sh
python3 tools/regen.py rebuild --manifest run.manifest.json \
  --manifest-sha256 '<SHA-256 vindo do índice>' --bundle inputs \
  --source swsc-source --binary preserved/swsc --output verified/run
```

A ferramenta valida manifesto, fontes, dependências, compilador e entradas. Execute sem `--binary` para compilar offline com o lockfile em staging; uma discrepância no SHA-256 recusa o executável. A saída aceita contém `result.jsonl` e `report.json`. A publicação exige bytes e observáveis idênticos e nunca sobrescreve um resultado. Reexecute o comando com o mesmo destino para revalidar um par concluído. Se interrompida antes da publicação, repita a execução completa. Uma interrupção abrupta pode deixar staging órfão, que deve ser inventariado antes de reutilizar o espaço. O piloto não grava estado interno do simulador.

Para preservar um candidato completo divergente depois de uma verificação, use inicialmente um caminho livre em `--diagnostic-output`, no mesmo sistema de arquivos. A saída normal permanece bloqueada, o processo retorna erro e o relatório do candidato registra os digests observado e esperado. Falhas de IO, resultados parciais e saídas estruturalmente inválidas ainda requerem coleta externa de diagnósticos antes da adoção de retenção híbrida. Reserve espaço para o resultado original, spools, o candidato e evidências de falha. [Retomada](RESUME.md)

O piloto comprova a reprodução do mesmo modelo e dos observáveis implementados no verificador. A análise de H-P1 do grafo físico, os insumos estatísticos de toda a campanha e o inventário de C07 permanecem requisitos científicos. A comparação entre modelos continua sendo a verificação 2.5. [Protocolo](../phase1/PROTOCOL.md) · [Gate C01–C08](../phase1/PHASE2_GATE.md)
