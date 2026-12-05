#!/usr/bin/env bash
# Para revisão. Execução administrativa no Terminal do proprietário.
set -euo pipefail
umask 077
export LC_ALL=C

lab=
stage=preflight
on_exit() {
  local rc=$?
  if (( rc != 0 )); then
    printf 'BLOCKED | etapa=%s | saída=%s\n' "$stage" "$rc" >&2
    if [[ -n "$lab" ]]; then
      printf 'BLOCKED | etapa=%s | saída=%s\n' "$stage" "$rc" >> "$lab/resultado.txt" || :
      printf 'Preserve a bancada e os logs em %s.\n' "$lab" >&2
    fi
  fi
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

require() {
  local message=$1
  shift
  if ! "$@"; then
    printf '%s\n' "$message" >&2
    exit 1
  fi
}

git_local() {
  GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL= GIT_NO_REPLACE_OBJECTS=1 \
    GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0 \
    git --no-optional-locks -c core.fsmonitor=false "$@"
}

check_disk() {
  local minimum_gib=$1 path bytes inodes
  df -h -- "${lab:-$HOME}" "$graphroot"
  df -i -- "${lab:-$HOME}" "$graphroot"
  for path in "${lab:-$HOME}" "$graphroot"; do
    bytes=$(df -B1 --output=avail -- "$path" | awk 'NR == 2 {print $1}')
    inodes=$(df --output=iavail -- "$path" | awk 'NR == 2 {print $1}')
    require "Espaço insuficiente em $path: mínimo de $minimum_gib GiB livres." \
      test "${bytes:-0}" -ge "$((minimum_gib << 30))"
    require "Menos de 10.000 inodes livres em $path." test "${inodes:-0}" -ge 10000
  done
}

check_guest() {
  check_disk "$1"
  free -h
  local available_kib
  available_kib=$(awk '$1 == "MemAvailable:" {print $2}' /proc/meminfo)
  require 'Menos de 1 GiB de RAM disponível no convidado.' \
    test "${available_kib:-0}" -ge 1048576
}

check_checkout() {
  local checkout_status
  require 'É necessário um checkout standalone.' test -d .git
  require 'A pasta .git deve pertencer ao checkout.' test ! -L .git
  require 'O Git deve usar os metadados deste checkout.' \
    test "$(git_local rev-parse --absolute-git-dir)" = "$repo/.git"
  require 'HEAD diferente da revisão aprovada.' test "$(git_local rev-parse HEAD)" = "$rev"
  require 'Origem inesperada.' \
    test "$(git_local remote get-url origin)" = https://github.com/gasparcsneto/swsc.git
  if git_local config --includes --name-only --get-regexp '^filter\..*\.(clean|process)$' >/dev/null; then
    printf '%s\n' 'Filtro executável do checkout.' >&2
    exit 1
  else
    [[ $? -eq 1 ]]
  fi
  checkout_status=$(git_local status --porcelain --untracked-files=all --ignore-submodules=none)
  require 'O checkout deve estar limpo.' test -z "$checkout_status"
  git_local merge-base --is-ancestor "$rev" refs/remotes/origin/main
}

confirm_stage() {
  local token=$1 minimum_gib=$2 description=$3 response
  printf '\n%s\n' "$description" >&3
  printf '%s\n' 'Confirme no Mac que o APFS manterá 100 GiB livres após descontar o crescimento restante do disco UTM e os temporários, e que não há outra tarefa pesada.' >&3
  printf 'Para autorizar somente esta etapa, digite %s: ' "$token" >&3
  if ! IFS= read -r response <&3 || [[ "$response" != "$token" ]]; then
    printf '%s\n' 'Etapa não autorizada. Preserve a bancada existente.' >&2
    exit 1
  fi
  if [[ -n "$lab" ]]; then
    check_guest "$minimum_gib" 2>&1 | tee -a "$lab/recursos.log"
  else
    check_guest "$minimum_gib"
  fi
  check_checkout
}

[[ $# -eq 0 ]]
if ! { exec 3<>/dev/tty; }; then
  printf '%s\n' 'É necessário o Terminal interativo do proprietário.' >&2
  exit 1
fi
require 'Execute como usuário comum no Debian amd64.' test "$(id -u)" -ne 0
require 'Arquitetura Debian inesperada.' test "$(dpkg --print-architecture)" = amd64
grep -qx 'ID=debian' /etc/os-release
require 'Runtime diferente do Podman 5.4.2 validado.' \
  test "$(podman --remote=false --version)" = 'podman version 5.4.2'
cd "$HOME/swsc-science"
repo=$(pwd -P)
rev=d93dda55af78ab90b2b8b404b4178e0505f7b75e
source_rev=787740ebe6dd2b03b870bc03944b0ae4eafd9740
base=docker.io/library/debian@sha256:a617c1cdde36a7e0194b2f07dff669e1753c03c3205356b94f9f350b0f9a57d1

check_checkout
require 'A fonte congelada precisa estar presente no Git local.' git_local cat-file -e "$source_rev^{commit}"

require 'É necessário Podman local rootless com cgroups v2.' \
  test "$(podman --remote=false info --format '{{.Host.Security.Rootless}} {{.Host.CgroupsVersion}}')" = 'true v2'
require 'A imagem por digest deve estar presente; não há pull automático.' \
  podman --remote=false image exists "$base"
require 'Plataforma incorreta da imagem-base.' \
  test "$(podman --remote=false image inspect --format '{{.Os}}/{{.Architecture}}' "$base")" = linux/amd64
test -s /etc/ssl/certs/ca-certificates.crt
graphroot=$(podman --remote=false info --format '{{.Store.GraphRoot}}')
test -d "$graphroot"

stage=imagem
confirm_stage IMAGEM 10 'Preparar a imagem u4 com o snapshot Debian oficial e extrair a fonte Git local.'
lab=$(mktemp -d "$HOME/swsc-c07-u4.XXXXXXXX")
mkdir "$lab/image" "$lab/work" "$lab/source"
printf '%s\n' "$lab"
check_guest 10 2>&1 | tee "$lab/recursos.log"
printf '%s\n' "$rev" > "$lab/checkout.sha"
podman --remote=false --version > "$lab/podman-version.txt"
podman --remote=false image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$base" > "$lab/base-image.txt"
dpkg-query -W -f='${Package}\t${Version}\n' libc6 libc-bin libc6-dev > "$lab/debian-principal-antes.tsv"
git_local archive "$source_rev" 2>> "$lab/source.log" | tar -x -C "$lab/source" 2>> "$lab/source.log"
cat > "$lab/image/Containerfile" <<'CONTAINERFILE'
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
CONTAINERFILE
test ! -e "$lab/image.id"
podman --remote=false build --pull=never --platform linux/amd64 \
  --memory=2147483648 --cpu-period=100000 --cpu-quota=200000 \
  --iidfile "$lab/image.id" \
  --secret id=swsc_ca,src=/etc/ssl/certs/ca-certificates.crt "$lab/image" \
  2>&1 | tee -a "$lab/image-build.log"
image=$(cat "$lab/image.id")
podman --remote=false image exists "$image"

stage=bootstrap
confirm_stage BOOTSTRAP 6 'Preparar a toolchain Rust e o cache Cargo na imagem u4.'
common=(--rm --pull=never --userns=keep-id --user "$(id -u):$(id -g)"
        --cap-drop=ALL --security-opt=no-new-privileges --cgroupns=private
        --memory=2147483648 --cpu-period=100000 --cpu-quota=200000
        --read-only --workdir /swsc
        --mount "type=bind,src=$repo,dst=/swsc,ro=true,bind-nonrecursive"
        --mount "type=bind,src=$lab/work,dst=/out,ro=false")
test ! -e "$lab/work/bootstrap"
podman --remote=false run -i "${common[@]}" "$image" bash -euo pipefail <<'PREP' 2>&1 | tee -a "$lab/bootstrap.log"
umask 077
test "$(id -u)" -ne 0
test "$(cat /sys/fs/cgroup/memory.max)" = 2147483648
test "$(cat /sys/fs/cgroup/cpu.max)" = '200000 100000'
awk '$5 == "/swsc" && $6 ~ /(^|,)ro(,|$)/ {ro=1} END {exit !ro}' /proc/self/mountinfo
# Prova pontual, sem criar, truncar ou escrever no checkout.
python3 -ESB - <<'PY'
import errno
import os

try:
    fd = os.open("/swsc/AGENTS.md", os.O_WRONLY | os.O_NOFOLLOW)
except OSError as error:
    if error.errno != errno.EROFS:
        raise
else:
    os.close(fd)
    raise SystemExit("/swsc aceitou abrir para escrita")
PY
test -w /out
printf 'checkout=read-only\nmemory.max=%s\ncpu.max=%s\n' \
  "$(cat /sys/fs/cgroup/memory.max)" "$(cat /sys/fs/cgroup/cpu.max)" > /out/bootstrap-cgroups.txt
python3 -ESB scripts/debian_bootstrap.py --state /out/bootstrap --reserve-gib 4
PREP

stage=offline
confirm_stage OFFLINE 6 'Reproduzir o ELF, manifesto e SBOM em contêiner sem rede.'
test ! -e "$lab/work/rebuilt"
podman --remote=false run -i "${common[@]}" --network=none --http-proxy=false \
  --mount "type=bind,src=$lab/source,dst=/selected-source,ro=true,bind-nonrecursive" \
  "$image" bash -euo pipefail <<'BUILD' 2>&1 | tee -a "$lab/cold-build.log"
umask 077
test "$(cat /sys/fs/cgroup/memory.max)" = 2147483648
test "$(cat /sys/fs/cgroup/cpu.max)" = '200000 100000'
awk '$5 == "/swsc" && $6 ~ /(^|,)ro(,|$)/ {ro=1} END {exit !ro}' /proc/self/mountinfo
awk '$5 == "/selected-source" && $6 ~ /(^|,)ro(,|$)/ {ro=1} END {exit !ro}' /proc/self/mountinfo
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
assert report["source"] == "787740ebe6dd2b03b870bc03944b0ae4eafd9740"
assert report["lock_sha256"] == "b5a55d87e9f857a07a54c03d22d8b776f0b6645ba094106451101e3a5cf29201"
assert report["rust_version"] == "1.85.1"
assert report["rust_target"] == "x86_64-unknown-linux-gnu"
assert report["verified_registry_archives"] == 21
assert report["handoff"] == {
    "SWSC_RUST_TOOLCHAIN": "toolchain", "SWSC_SEED_CACHE": "seed-cache", "file": "environment.sh"
}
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
test -s "$attempt/environment.sh"
# Usar os caminhos internos verificados sem executar o arquivo de handoff.
export SWSC_RUST_TOOLCHAIN="$attempt/toolchain"
export SWSC_SEED_CACHE="$attempt/seed-cache"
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
check_checkout
check_disk 4 2>&1 | tee -a "$lab/recursos.log"
du -sh -- "$lab"
printf '%s\n' 'REPRODUZIDO | ELF, manifesto e SBOM conferidos' > "$lab/resultado.txt"
printf 'Evidências locais em %s\n' "$lab"
