# Contingência SCES no Raspberry Pi 4B

A preparação usa o livro de recibos SCES como fila persistente e processa uma reserva por janela. O serviço copia ciphertext e devolve bytes e metadados de transporte. O operador SCES autentica o readback e confirma a reserva no livro original da rota de contingência.

1. Confirme que a API oficial e o Pi são autorizados a custo incremental zero. Mantenha as gravações do piloto de 1 GiB suspensas até esclarecer B-SCES-REVIEW. Use uma raiz separada e um único escritor para a qualificação com fixture sintética.
2. No Pi, confira arquitetura, relógio, disco, origem e versão do Rclone e Python. Em conta de serviço dedicada e sem privilégios, execute `sh install.sh` após revisar os arquivos. Recarregue o gerenciador da conta com `systemctl --user daemon-reload`. A unidade é acionada por reserva, sem timer.
3. Configure `~/.local/state/sces-rclone/rclone.conf` com modo 0600. Use somente o remoto `swsc`, com `type = drive`, `scope = drive.file` e `root_folder_id` da pasta privada criada pela própria aplicação OAuth. Siga o consentimento oficial do Rclone no terminal privado e o procedimento headless em DRIVE.md. Crie uma pasta filha exclusiva `objects` na raiz autorizada e confira sua unicidade. Confirme a cota com `rclone --config "$config" about swsc: --json`. Preserve o token renovável e a chave AES em custódias privadas separadas. O Pi precisa da autorização OAuth para transporte. O processo de transporte recebe somente ciphertext.
4. Exporte do SCES uma reserva para essa raiz. Preserve os bytes exatos em `reserved/<nome opaco SCES>` no diretório de estado. Publique atomicamente `pending.json` em modo 0600 com `name` (nome opaco), `bytes` (inteiro), `sha256` (envelope cifrado) e `remaining_budget_bytes` (inteiro conciliado, inclusive a janela e as margens do acervo restante). Sincronize os arquivos e o diretório antes de acionar o serviço. Confira separadamente o staging do SCES e a capacidade para a recuperação integral. A transferência verifica cota consultada, o mínimo de 1 TB após o orçamento e o espaço para readback local.
5. Acione `systemctl --user start sces-rclone.service`. Confirme o resultado sanitizado do serviço. Use `readback/<nome>` e os metadados `readback/<nome>.json` com o restaurador SCES e a chave recuperada em processo separado. Valide também a identidade e privacidade remotas. Só avance a fila após `confirm` ou `confirm-final` no livro SCES. Preserve as âncoras do índice por canal independente.
6. Após interrupção, mantenha a mesma reserva e o mesmo envelope. Reconcilie o motivo e as permissões antes de acionar de novo. O serviço verifica a entrada já existente, relê e compara os bytes. Pause se houver ambiguidade, divergência, falha de política ou cota. Preserve os readbacks e evidências de erro conforme a política de retenção. Para qualificar, teste reinício, conflito, auth, cota, recuperação noutra VM e um controle representativo autorizado. Registre o pico de staging e a vazão do Pi.

Referências

- [Rota Drive](../DRIVE.md)
- [SCES](../SCES.md)
- [Autorização headless](https://rclone.org/remote_setup/)
