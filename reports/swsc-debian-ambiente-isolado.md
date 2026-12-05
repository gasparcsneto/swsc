# SWSC Research Edition — procedimento administrativo para reproduzir o ELF C07

**Para revisão do proprietário. Nenhum comando foi executado no Debian Research Node nesta revisão.** A rota usa o Podman 5.4.2 rootless já validado pelo proprietário, em primeiro plano e fora da sessão Codex Debian e da fila. O acesso do agente ao runtime continua restrito. O roteiro é destinado ao Terminal do proprietário após a autorização administrativa. Se uma etapa falhar por permissão, recurso ou integridade, pare no ponto da falha e preserve a evidência.

## Diagnóstico e condições verificadas

| Item | Resultado no nó |
| --- | --- |
| Runtime | Podman 5.4.2 local e rootless, cgroups v2 |
| Imagem OCI de referência | Baixada e executada. A imagem original usa glibc `2.41-12+deb13u3`. |
| Debian principal | Usa glibc `2.41-12+deb13u5`. O bootstrap nativo bloqueou conforme os pins. |
| Ambiente científico requerido | glibc `2.41-12+deb13u4` e os objetos nativos fixados por C07 |
| Limites medidos | `memory.max=2147483648` bytes e `cpu.max=200000 100000`, equivalentes a 2 GiB e a uma quota de duas CPUs |
| Espaço | 24 GiB livres no convidado e 254 GiB livres no APFS, segundo as medições informadas |
| Fonte operacional | Checkout standalone limpo em `~/swsc-science`, SHA `d93dda55af78ab90b2b8b404b4178e0505f7b75e` |

A alteração de u3 para u4 ocorre somente na imagem derivada, a partir da imagem OCI congelada já local. O Debian principal continua com u5. O snapshot e os pins são os do controle oficial. A referência de build em Cloud com u4 já reproduziu, byte a byte, ELF, manifesto e SBOM. O êxito do Podman inicial no nó confirma o runtime e os cgroups. A imagem derivada, o bootstrap dentro dela com o checkout somente leitura e a reprodução no nó ainda aguardam a execução administrativa. [Controle C07](https://github.com/gasparcsneto/swsc/blob/d93dda55af78ab90b2b8b404b4178e0505f7b75e/ci/c07-controls.sh)

Os 24 GiB deixam cerca de 20 GiB acima da reserva de 4 GiB no convidado, antes de novas alocações. Use 6 GiB adicionais como orçamento inicial de trabalho para imagem, downloads, toolchain, cache e build. Confirme o volume do Podman e o volume do laboratório separadamente quando forem diferentes. O bootstrap exige no seu volume 4 GiB de reserva e 2 GiB adicionais para iniciar a preparação. No APFS, dos 254 GiB informados, 154 GiB ficam acima da reserva antes de descontar o crescimento restante da imagem UTM e os temporários do Mac. Reconfirme que sobram pelo menos 100 GiB depois desses descontos. Execute uma etapa por vez, sem outra tarefa pesada. [Bootstrap integrado](https://github.com/gasparcsneto/swsc/blob/d93dda55af78ab90b2b8b404b4178e0505f7b75e/docs/phase2/DEBIAN-RESEARCH-BOOTSTRAP.md)

## Roteiro único para revisão

Revise o [roteiro Bash](swsc-debian-ambiente-isolado.sh) no SHA do PR e mantenha a cópia fora de `~/swsc-science` para preservar a limpeza do checkout. O comando abaixo fica reservado ao proprietário, depois da aprovação administrativa.

```bash
bash ~/swsc-debian-ambiente-isolado.sh
```

| Confirmação solicitada no Terminal | Operação autorizada |
| --- | --- |
| `IMAGEM` | Cria uma bancada privada e o Containerfile. Extrai a fonte congelada do Git local e prepara a imagem u4 a partir do digest já presente, com pacotes nativos do snapshot Debian assinado. |
| `BOOTSTRAP` | Na mesma imagem, confere cgroups e a montagem somente leitura, verifica os pins nativos e prepara a toolchain Rust 1.85.1 e o cache Cargo. Usa rede para os downloads oficiais e verifica a resolução offline dos 21 arquivos de registro. |
| `OFFLINE` | Usa a mesma imagem com rede desabilitada, confere o recibo `READY`, a fonte, o lockfile e as bibliotecas fixadas. Compila e confere o ELF de 1.483.736 bytes, o manifesto e o SBOM pelos hashes congelados. |

Para cada etapa, o proprietário reconfirma o saldo de 100 GiB no APFS após o crescimento restante do disco UTM e os temporários do Mac. No convidado, o roteiro exige 10 GiB livres antes da imagem, 6 GiB antes de cada uma das etapas seguintes e 4 GiB ao final. Esses limites são verificações pontuais nos volumes da bancada e do Podman, com pelo menos 10.000 inodes livres em cada um. Antes das três etapas, o roteiro também exige 1 GiB de RAM disponível. Os limites de memória e CPU são solicitados na criação da imagem e verificados nos cgroups dos dois contêineres de execução. As leituras de `mountinfo` e a sondagem sem escrita verificam a proteção do checkout naquele contêiner. O roteiro revalida o checkout após cada confirmação e no final.

O roteiro requer o checkout standalone e limpo, a revisão integrada, os objetos locais do Git e a imagem-base já disponível por digest. A montagem `/swsc:ro` inclui a pasta `.git`. O Git não busca objetos ausentes. A escrita fica no laboratório, em `~/swsc-c07-u4.*`. Toolchain, cache, recibo e artefatos ficam sob `work/`, montado no mesmo caminho `/out` durante as duas últimas etapas. Os caminhos internos só valem nesse contexto e não preparam o worker.

Havendo falha, interrupção ou confirmação divergente, preserve a bancada e os logs. Uma nova preparação, depois de esclarecer a causa, usa uma raiz nova. Guarde o Containerfile, o ID da imagem, o recibo de bootstrap, os cgroups observados, os logs privados e os três artefatos. A retenção local não demonstra recuperação independente. O parecer do supervisor cobre a abordagem documental. O fluxo administrativo completo ainda precisa de confirmação nativa, inclusive o uso do secret do Podman, o snapshot, os downloads e as montagens nas novas etapas. [Revisão independente](https://github.com/gasparcsneto/swsc/pull/86#pullrequestreview-6200989148)

A glibc u5 do Debian principal permanece intacta. A comparação de versões instalada antes e depois fica na bancada. Um eventual build em u5 exige qualificação separada. O roteiro preserva Zero Additional Cost, C01–C08, retenção integral e Duke OS somente leitura. O worker, a fila, o sandbox e o simulador ficam fora da operação. **C07 permanece inativo e a Fase 2.6 continua bloqueada.**
