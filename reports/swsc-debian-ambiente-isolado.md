# SWSC Research Edition — procedimento administrativo para reproduzir o ELF C07

**Para revisão do proprietário. Nenhum comando foi executado no Debian Research Node nesta revisão.** A rota usa o Podman 5.4.2 rootless já validado pelo proprietário, em primeiro plano e fora da sessão Codex Debian e da fila. O acesso do agente ao runtime continua restrito. Execute as etapas somente no Terminal do proprietário após a autorização administrativa. Se uma etapa falhar por permissão, recurso ou integridade, pare no ponto da falha e preserve a evidência.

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

## 1. Conferir os insumos locais e criar a bancada

Execute os blocos na mesma sessão Bash. O checkout e toda a sua pasta `.git` serão montados em `/swsc` somente para leitura. A saída fica fora dele, em uma pasta privada nova no disco do convidado, montada sempre em `/out`. O bootstrap confere `HEAD`, limpeza e ancestralidade com o `origin/main` local. O objeto da fonte congelada e seus blobs precisam estar presentes. Se a referência ou os objetos faltarem, pare e prepare o checkout oficial no Terminal antes de repetir a checagem. O contêiner não busca objetos Git. [Verificações do bootstrap](https://github.com/gasparcsneto/swsc/blob/d93dda55af78ab90b2b8b404b4178e0505f7b75e/scripts/debian_bootstrap.py)

```bash
set -euo pipefail
umask 077
cd "$HOME/swsc-science"
repo=$(pwd -P)
rev=d93dda55af78ab90b2b8b404b4178e0505f7b75e
source_rev=787740ebe6dd2b03b870bc03944b0ae4eafd9740
base=docker.io/library/debian@sha256:a617c1cdde36a7e0194b2f07dff669e1753c03c3205356b94f9f350b0f9a57d1

test "$(id -u)" -ne 0
test -d .git
test "$(git rev-parse HEAD)" = "$rev"
test "$(git remote get-url origin)" = https://github.com/gasparcsneto/swsc.git
test -z "$(git --no-optional-locks -c core.fsmonitor=false status --porcelain --untracked-files=all)"
git merge-base --is-ancestor "$rev" refs/remotes/origin/main
GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL= git cat-file -e "$source_rev^{commit}"
test "$(podman --remote=false info --format '{{.Host.Security.Rootless}} {{.Host.CgroupsVersion}}')" = 'true v2'
podman --remote=false image exists "$base"
test "$(podman --remote=false image inspect --format '{{.Os}}/{{.Architecture}}' "$base")" = linux/amd64

graphroot=$(podman --remote=false info --format '{{.Store.GraphRoot}}')
df -h -- "$HOME" "$graphroot"
df -i -- "$HOME" "$graphroot"
free -h

lab=$(mktemp -d "$HOME/swsc-c07-u4.XXXXXXXX")
mkdir "$lab/image" "$lab/work" "$lab/source"
printf '%s\n' "$lab"
printf '%s\n' "$rev" > "$lab/checkout.sha"
podman --remote=false --version > "$lab/podman-version.txt"
podman --remote=false image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$base" > "$lab/base-image.txt"
dpkg-query -W -f='${Package}\t${Version}\n' libc6 libc-bin libc6-dev > "$lab/debian-principal-antes.tsv"
GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL= git archive "$source_rev" | tar -x -C "$lab/source"
```

## 2. Construir a imagem derivada u4

Grave o bloco abaixo em `$lab/image/Containerfile`. O APT dentro da imagem usa o snapshot oficial assinado de 20/09/2026. Mantém TLS e verificação de assinatura, com a exceção temporal já prevista no controle C07 limitada à fonte histórica. A CA do nó é montada no passo de build e sua cópia transitória, legível pelo APT, é removida na mesma camada. A atualização u3 → u4 não exige `--allow-downgrades`. O comando só usa a imagem-base local por digest. O build da imagem recebe os mesmos limites de memória e CPU. Os dois contêineres seguintes leem os valores efetivamente aplicados em cgroups antes de executar. [Referência dos pins](https://github.com/gasparcsneto/swsc/blob/d93dda55af78ab90b2b8b404b4178e0505f7b75e/ci/c07-controls.sh) · [Podman build 5.4.2](https://docs.podman.io/en/v5.4.2/markdown/podman-build.1.html)

```dockerfile
FROM docker.io/library/debian@sha256:a617c1cdde36a7e0194b2f07dff669e1753c03c3205356b94f9f350b0f9a57d1
RUN --mount=type=secret,id=swsc_ca \
    set -eu; \
    install -m 0444 /run/secrets/swsc_ca /tmp/swsc-ca.pem; \
    printf '%s\n' 'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20260920T000000Z/ trixie main' > /tmp/swsc.list; \
    set -- -o Dir::Etc::sourcelist=/tmp/swsc.list -o Dir::Etc::sourceparts=- \
           -o Acquire::https::CaInfo=/tmp/swsc-ca.pem; \
    apt-get "$@" update; \
    apt-get "$@" install -y --no-install-recommends \
      ca-certificates git python3 zstd \
      gcc=4:14.2.0-1 gcc-14=14.2.0-19 gcc-14-x86-64-linux-gnu=14.2.0-19 \
      libgcc-14-dev=14.2.0-19 libgcc-s1=14.2.0-19 \
      binutils=2.44-3 binutils-x86-64-linux-gnu=2.44-3 \
      libc6=2.41-12+deb13u4 libc-bin=2.41-12+deb13u4 libc6-dev=2.41-12+deb13u4; \
    apt-get clean; \
    rm -f /tmp/swsc.list /tmp/swsc-ca.pem; \
    rm -rf /var/lib/apt/lists/*
```

```bash
df -h -- "$lab" "$graphroot"
test ! -e "$lab/image.id"
podman --remote=false build --pull=never --platform linux/amd64 \
  --memory=2147483648 --cpu-period=100000 --cpu-quota=200000 \
  --iidfile "$lab/image.id" \
  --secret id=swsc_ca,src=/etc/ssl/certs/ca-certificates.crt "$lab/image" \
  2>&1 | tee -a "$lab/image-build.log"
image=$(cat "$lab/image.id")
podman --remote=false image exists "$image"
```

## 3. Preparar toolchain e cache na imagem u4

`--userns=keep-id` preserva UID e GID do proprietário, e o processo usa esse UID ordinário. O bootstrap desativa locks opcionais e FSMonitor nas leituras Git, confere a revisão e rejeita filtros locais que podem executar programas. O Git trabalha em `/swsc:ro`. Downloads, arquivos temporários, instalação e relatório são gravados em `/out`. O Podman elimina o contêiner com `--rm` e conserva o diretório vinculado no convidado. O bootstrap imprime um comando de exportação com caminhos absolutos **dentro** do contêiner. Use o comando somente no contêiner posterior, com a mesma imagem e o mesmo diretório montado em `/out`. [Bootstrap](https://github.com/gasparcsneto/swsc/blob/d93dda55af78ab90b2b8b404b4178e0505f7b75e/scripts/debian_bootstrap.py) · [Podman run 5.4.2](https://docs.podman.io/en/v5.4.2/markdown/podman-run.1.html)

```bash
df -h -- "$lab" "$graphroot"
common=(--rm --pull=never --userns=keep-id --user "$(id -u):$(id -g)"
        --cap-drop=ALL --security-opt=no-new-privileges --cgroupns=private
        --memory=2147483648 --cpu-period=100000 --cpu-quota=200000
        --read-only --workdir /swsc
        --mount "type=bind,src=$repo,dst=/swsc,ro"
        --mount "type=bind,src=$lab/work,dst=/out,rw")
test ! -e "$lab/work/bootstrap"
podman --remote=false run -i "${common[@]}" "$image" bash -euo pipefail <<'PREP' 2>&1 | tee -a "$lab/bootstrap.log"
umask 077
test "$(id -u)" -ne 0
test "$(cat /sys/fs/cgroup/memory.max)" = 2147483648
test "$(cat /sys/fs/cgroup/cpu.max)" = '200000 100000'
awk '$5 == "/swsc" && $6 ~ /(^|,)ro(,|$)/ {ro=1} END {exit !ro}' /proc/self/mountinfo
test -w /out
printf 'checkout=read-only\nmemory.max=%s\ncpu.max=%s\n' \
  "$(cat /sys/fs/cgroup/memory.max)" "$(cat /sys/fs/cgroup/cpu.max)" > /out/bootstrap-cgroups.txt
python3 -ESB scripts/debian_bootstrap.py --state /out/bootstrap --reserve-gib 4
PREP
```

Prossiga somente após `READY`. Preserve a tentativa inteira em `$lab/work/bootstrap/attempt-…`, com `report.json`, `environment.sh`, toolchain e cache. O relatório verifica a origem Rust, os pins nativos, os 21 arquivos de registro e a resolução offline. Caso haja `BLOCKED`, interrupção ou mais de uma tentativa no mesmo diretório, pare e preserve a bancada. Para nova preparação, use uma raiz nova depois de resolver a causa.

## 4. Reproduzir o ELF offline e preservar a saída

Use o mesmo ID de imagem, UID/GID e montagem `/out`. A fonte congelada preparada na etapa 1 também entra somente para leitura. O script integrado `scientific_build.py` grava em `/out/rebuilt` e exige que o destino ainda não exista. Os três objetos nativos são verificados antes da compilação. Nenhum simulador ou fixture é executado. [Construtor científico](https://github.com/gasparcsneto/swsc/blob/d93dda55af78ab90b2b8b404b4178e0505f7b75e/tools/scientific_build.py)

```bash
df -h -- "$lab" "$graphroot"
test ! -e "$lab/work/rebuilt"
podman --remote=false run -i "${common[@]}" --network=none --http-proxy=false \
  --mount "type=bind,src=$lab/source,dst=/selected-source,ro" \
  "$image" bash -euo pipefail <<'BUILD' 2>&1 | tee -a "$lab/cold-build.log"
umask 077
test "$(cat /sys/fs/cgroup/memory.max)" = 2147483648
test "$(cat /sys/fs/cgroup/cpu.max)" = '200000 100000'
printf 'memory.max=%s\ncpu.max=%s\n' \
  "$(cat /sys/fs/cgroup/memory.max)" "$(cat /sys/fs/cgroup/cpu.max)" > /out/build-cgroups.txt
shopt -s nullglob
attempts=(/out/bootstrap/attempt-*)
(( ${#attempts[@]} == 1 ))
attempt=${attempts[0]}
python3 -ESB - "$attempt/report.json" <<'PY'
import hashlib
import json
import os
from pathlib import Path
import sys

report = json.loads(Path(sys.argv[1]).read_bytes())
assert report["status"] == "READY" and report["offline_resolved"] is True
assert report["checkout"] == "d93dda55af78ab90b2b8b404b4178e0505f7b75e"
assert report["verified_registry_archives"] == 21
vfs = os.statvfs("/out")
assert vfs.f_bavail * vfs.f_frsize >= 6 * (1 << 30), "reserva e staging em /out"
ref = Path("benchmarks/c07/binary-candidate/candidate-qa.json")
pins = json.loads(ref.read_bytes())["direct_native_dependencies"]
for name, pin in pins.items():
    path = Path("/usr/lib/x86_64-linux-gnu") / name
    assert path.stat().st_size == pin["bytes"]
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == pin["sha256"]
PY
. "$attempt/environment.sh"
test "$SWSC_RUST_TOOLCHAIN" = "$attempt/toolchain"
test "$SWSC_SEED_CACHE" = "$attempt/seed-cache"
test -x "$SWSC_RUST_TOOLCHAIN/bin/rustc"
test -d "$SWSC_SEED_CACHE/registry"
ref=benchmarks/c07/binary-candidate
python3 -ESB tools/scientific_build.py \
  --source /selected-source --cache "$SWSC_SEED_CACHE" --toolchain "$SWSC_RUST_TOOLCHAIN" \
  --commit 787740ebe6dd2b03b870bc03944b0ae4eafd9740 \
  --source-receipt "$ref/source-receipt.json" \
  --receipt-sha256 5af55a74356c5a97201a70fdd347b381f2b90342c557bd6c9e6fce863c3bafff \
  --expected-manifest "$ref/manifest.json" \
  --expected-manifest-sha256 3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8 \
  --output /out/rebuilt
cmp /out/rebuilt/manifest.json "$ref/manifest.json"
cmp /out/rebuilt/sbom.json "$ref/sbom.json"
BUILD
```

Valide os artefatos pelo volume do convidado, depois que o contêiner sair. O ELF selecionado tem 1.483.736 bytes.

```bash
(
  set -euo pipefail
  cd "$lab/work/rebuilt"
  test "$(stat -c %s swsc)" = 1483736
  sha256sum swsc manifest.json sbom.json | tee "$lab/artifacts.sha256"
  sha256sum --check - <<'SHA'
38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8  swsc
3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8  manifest.json
f347626fa31b201d647c66196e8878c50753cc8fa0a9bc15a7fe97a80f815359  sbom.json
SHA
)
dpkg-query -W -f='${Package}\t${Version}\n' libc6 libc-bin libc6-dev > "$lab/debian-principal-depois.tsv"
cmp "$lab/debian-principal-antes.tsv" "$lab/debian-principal-depois.tsv"
test "$(git rev-parse HEAD)" = "$rev"
test -z "$(git --no-optional-locks -c core.fsmonitor=false status --porcelain --untracked-files=all)"
df -h -- "$lab" "$graphroot"
du -sh -- "$lab"
printf 'Evidências locais em %s\n' "$lab"
```

Guarde `$lab`, o ID local da imagem derivada, o Containerfile, os logs privados, os limites medidos, o recibo `READY` e os três artefatos. Os arquivos de saída ficam no disco do convidado depois de `--rm`. Eles não dependem de um contêiner em execução. A imagem derivada continua necessária para repetir o procedimento com o mesmo rootfs. Preserve-a enquanto esse caminho de reprodução for usado. A retenção local não prova recuperação em outro ambiente.

O worker atual continua fora do procedimento. Seus dois exports não substituem as bibliotecas `u4`. A prova administrativa mede apenas a reprodução do ELF congelado. Um eventual build de pesquisa em u5 é uma qualificação separada, com manifesto e validação próprios. Zero Additional Cost, C01–C08, retenção integral, Duke OS somente leitura, fila intacta, **C07 inativo** e **Fase 2.6 bloqueada** permanecem vigentes.
