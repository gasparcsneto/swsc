# Frente A · Qualificação sintética de custódia e restauração

A revisão conferida é `2b18b10340f84f2c42d835ca2d12e1f8e0a733a4`. O checkout local comparou 60 blobs de código, testes e arquivos de build com o GitHub. A compilação `cargo build --locked --offline --release --bin sces`, com Rust 1.85.1, produziu SHA-256 `7b066059247a0c5d28be3c515977c43883001141c39f10bc11d0bc8c384a8295`. A execução usou Python 3.12.14, cryptography 50.0.0, OpenSSL 3.5.7 e Zstandard 1.5.7.

A prova criou somente dados sintéticos. Uma chave fictícia de 32 bytes foi entregue por RSA-3072 OAEP com SHA-256 e MGF1/SHA-256 em um envelope de 384 bytes. Os subprocessos confirmaram a entrada de senha sem eco por terminal PTY, a passagem da chave por pipe e a emissão de um backup Argon2id e AES-GCM de 125 bytes. A restauração recompôs dois artefatos e três segmentos, totalizando 9.553.152 bytes brutos e 1.432 bytes de envelopes SCES. Os SHA-256 e os brutos coincidiram byte a byte. O produtor sintético, seus insumos e o SQLite foram removidos antes da recuperação. A prova recusou senha errada sem produzir chave e segmento alterado sem publicar um bruto. Passaram cinco testes da unidade de backup, sete de criptografia SCES e oito de recibos SCES.

| Artefato sintético | SHA-256 bruto |
| --- | --- |
| Padrão de 9 MiB com sufixo binário | `3d3ac9bee6104da41a6b23e84f1447690255550dabc7435536203e8663c12af0` |
| Linhas repetidas | `79e28d8ca7936b6e93b4d6574130357a453749d91a4f71321599a06dbf060350` |

SHA-256 do reprodutor local é `0485d9c4eb756834cf3ee266d3ee742418b2709265b3cb61cc08d1e62d5d53de`. SHA-256 do resultado JSON é `286f82270508cc17cee743255eb06448770c10df60550aac7bfb9c922a2c2ea3`.

O ensaio ocorreu na VM original, sem acesso à chave original, a senhas reais ou ao Drive. Os dois sockets Docker documentados retornaram permissão negada e o teste de namespace de usuário falhou em um sistema de arquivos somente leitura. O ensaio comprova a cadeia lógica em Linux com estado vazio. Ambiente independente e dispositivo iPhone continuam pendentes.

A ação mínima do titular é executar no iPhone o preflight iSH com Alpine x86 suportado conforme o roteiro fixado, depois relatar o resultado e compartilhar apenas o PEM público de destinatário e o SHA-256 da chave pública em DER. Um desafio sintético por canal já autorizado deve provar posse antes de processar cobertura real. O digest da mensagem sintética permanece retido até a resposta do titular. A persistência exige releitura pelo ID do envelope validado e o gate independente requer autenticar três índices e 58 segmentos do catálogo 500 MiB, reconstruindo 537.892.900 bytes em outra VM com chave de custódia separada. B-REGEN-DURABLE também depende das condições operacionais da frente de transporte e capacidade. [Custódia iPhone](https://github.com/gasparcsneto/swsc/blob/2b18b10340f84f2c42d835ca2d12e1f8e0a733a4/docs/phase2/SCES-IPHONE-CUSTODY.md) · [Handoff](https://github.com/gasparcsneto/swsc/blob/2b18b10340f84f2c42d835ca2d12e1f8e0a733a4/docs/phase2/SCES-COLD-HANDOFF.md)

## Reprodução do ensaio sintético

Use uma área nova privada e mantenha o binário SCES compilado no SHA conferido. O reprodutor só cria material sintético e remove exclusivamente a árvore temporária que criou. Ele usa `repo/tools` e `target/release/sces` relativos ao caminho do script.

```sh
umask 077
work=$(mktemp -d)
cp benchmarks/sces/unlock-custody.py "$work/qualify.py"
ln -s "$checkout" "$work/repo"
mkdir -p "$work/target/release"
ln -s "$sces_binary" "$work/target/release/sces"
python3 -B "$work/qualify.py" > "$work/result.json"
```

[Script](../benchmarks/sces/unlock-custody.py) · [Recibo](../benchmarks/sces/unlock-custody-results.json)
