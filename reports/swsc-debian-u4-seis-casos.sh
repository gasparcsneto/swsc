#!/usr/bin/env bash
# Proposta para revisão independente. Execute somente no Terminal do proprietário,
# após aprovação, fora da sessão Codex Debian. Guarde o roteiro fora do checkout.
#
#   bash "$HOME/swsc-debian-u4-seis-casos.sh" "/caminho/do/laboratorio-reproduzido"
#
# O argumento é a bancada do PR #86 que contém image.id e work/rebuilt.
# O qualificador controla a interrupção do próprio produtor e a retomada.
# Preserve piloto/, incluindo logs, staging parcial, arquivos Zstandard, recibos,
# os dois SQLite e o bruto restaurado. O recibo comparativo fica ao lado.
# Se houver falha, preserve a tentativa e consulte o diagnóstico. Em caso de
# interrupção externa, confirme que o contêiner identificado no Terminal parou
# antes de considerar outra tentativa. O roteiro nunca repete uma execução.
#
# Referências de revisão
# https://github.com/gasparcsneto/swsc/pull/82
# https://github.com/gasparcsneto/swsc/pull/86#issuecomment-7433583294

set -euo pipefail
umask 077
export LC_ALL=C

revision=d93dda55af78ab90b2b8b404b4178e0505f7b75e
elf_sha=38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8
manifest_sha=3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8
sbom_sha=f347626fa31b201d647c66196e8878c50753cc8fa0a9bc15a7fe97a80f815359
harness_sha=384c2a15ffa37d5de55685cb292037cf4573766895ab27628478f6ae12761f53
cloud_sha=7979d6ebfe31b579a636f10d3d6d122253cbec32d15279dcb56b02358da3c1b2
out=
stage=preflight

fail() {
  printf '%s\n' "$*" >&2
  exit 1
}

on_exit() {
  local rc=$?
  if (( rc != 0 )); then
    printf 'BLOCKED | etapa=%s | saída=%s\n' "$stage" "$rc" >&2
    if [[ -n "$out" ]]; then
      printf 'BLOCKED | etapa=%s | saída=%s\n' "$stage" "$rc" > "$out/estado.txt" || :
      printf 'Preserve a tentativa em %s.\n' "$out" >&2
    fi
  fi
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

git_local() {
  GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_NO_LAZY_FETCH=1 \
    GIT_NO_REPLACE_OBJECTS=1 GIT_ALLOW_PROTOCOL= GIT_TERMINAL_PROMPT=0 \
    git --no-optional-locks -C "$repo" -c core.fsmonitor=false "$@"
}

verify_checkout() {
  local status
  [[ -d "$repo/.git" && ! -L "$repo/.git" ]]
  [[ $(git_local rev-parse --show-toplevel) == "$repo" ]]
  [[ $(git_local rev-parse --absolute-git-dir) == "$repo/.git" ]]
  [[ $(git_local rev-parse HEAD) == "$revision" ]]
  [[ $(git_local remote get-url origin) == https://github.com/gasparcsneto/swsc.git ]]
  git_local merge-base --is-ancestor "$revision" refs/remotes/origin/main
  if git_local config --includes --name-only --get-regexp '^filter\..*\.(clean|process)$' >/dev/null; then
    fail 'O checkout tem filtro Git executável.'
  else
    [[ $? -eq 1 ]]
  fi
  status=$(git_local status --porcelain --untracked-files=all --ignore-submodules=none)
  [[ -z "$status" ]] || fail 'O checkout científico deve estar limpo.'
  status=$(git_local status --porcelain --ignored=matching --untracked-files=all -- benchmarks tools)
  [[ -z "$status" ]] || fail 'Há arquivos locais nas árvores de qualificação.'
  (
    cd -- "$repo"
    printf '%s  benchmarks/research/qualify.py\n%s  benchmarks/research/qualification-v1.json\n' \
      "$harness_sha" "$cloud_sha" | sha256sum --check
  )
}

check_disk() {
  local gib=$1 path bytes inodes
  df -h -- "${out:-$debian_home}" "$graphroot"
  df -i -- "${out:-$debian_home}" "$graphroot"
  for path in "${out:-$debian_home}" "$graphroot"; do
    bytes=$(df -B1 --output=avail -- "$path" | awk 'NR == 2 {print $1}')
    inodes=$(df --output=iavail -- "$path" | awk 'NR == 2 {print $1}')
    [[ ${bytes:-0} -ge $((gib << 30)) && ${inodes:-0} -ge 10000 ]] ||
      fail "Saldo insuficiente em $path. Exigidos $gib GiB e 10.000 inodes livres."
  done
}

verify_artifacts() (
  cd -- "$rebuilt"
  for artifact in swsc manifest.json sbom.json; do
    [[ -f "$artifact" && ! -L "$artifact" ]]
  done
  [[ -x swsc && $(stat -c %s swsc) -eq 1483736 ]]
  printf '%s  swsc\n%s  manifest.json\n%s  sbom.json\n' \
    "$elf_sha" "$manifest_sha" "$sbom_sha" | sha256sum --check
)

[[ $# -eq 1 ]] || fail 'Informe o diretório da bancada que reproduziu os três artefatos.'
[[ $(id -u) -ne 0 ]] || fail 'Execute com seu usuário comum.'
[[ $(dpkg --print-architecture) == amd64 ]] || fail 'É necessário Debian amd64.'
grep -Eqx 'ID=(debian|"debian")' /etc/os-release || fail 'É necessário Debian.'
grep -Eqx 'VERSION_ID=(13|"13")' /etc/os-release || fail 'É necessário Debian 13.'
{ exec 3<>/dev/tty; } || fail 'Use o Terminal interativo do proprietário.'

debian_home=$(cd -- "$HOME" && pwd -P)
repo=$(cd -- "$debian_home/swsc-science" && pwd -P)
lab=$(cd -- "$1" && pwd -P)
rebuilt=$(cd -- "$lab/work/rebuilt" && pwd -P)
for path in "$debian_home" "$repo" "$rebuilt"; do
  [[ "$path" != *','* && "$path" != *$'\n'* ]] || fail 'Caminho incompatível com bind do Podman.'
done
[[ "$rebuilt" == "$lab/work/rebuilt" && "$debian_home" != "$repo" ]]
[[ $(<"$lab/checkout.sha") == "$revision" ]]
[[ $(<"$lab/resultado.txt") == 'REPRODUZIDO | ELF, manifesto e SBOM conferidos' ]]
image=$(<"$lab/image.id")
[[ "$image" =~ ^(sha256:)?[0-9a-f]{64}$ ]] || fail 'ID inválido no recibo da imagem.'
image=sha256:${image#sha256:}

[[ $(podman --remote=false --version) == 'podman version 5.4.2' ]]
[[ $(podman --remote=false info --format '{{.Host.Security.Rootless}} {{.Host.CgroupsVersion}}') == 'true v2' ]]
image_info=$(podman --remote=false image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$image")
[[ "${image_info#sha256:}" == "${image#sha256:} linux/amd64" ]]
graphroot=$(podman --remote=false info --format '{{.Store.GraphRoot}}')
[[ -d "$graphroot" ]]
check_disk 6

printf '%s\n' \
  'No MacBook, confirme pelo APFS (df -h /System/Volumes/Data) que restam ao menos 100 GiB após descontar o crescimento restante do disco UTM e os temporários.' \
  'Confirme que não há outra tarefa pesada. Para autorizar somente os seis casos públicos, digite QUALIFICAR:' >&3
IFS= read -r confirmation <&3 || fail 'Confirmação indisponível.'
[[ "$confirmation" == QUALIFICAR ]] || fail 'Qualificação não autorizada.'
exec 3>&-

verify_checkout
verify_artifacts
check_disk 6
out=$(mktemp -d "$debian_home/swsc-research-u4.XXXXXXXX")
container="swsc-research-${out##*.}"
printf 'Tentativa privada em %s, contêiner %s.\n' "$out" "$container"
check_disk 6 > "$out/disco-antes.txt"
printf 'checkout=%s\nimagem=%s\nutc=%s\napfs_reserva_min_gib=100\napfs_confirmada_pelo_proprietario=true\n' \
  "$revision" "$image" "$(date -u +%FT%TZ)" > "$out/execucao.txt"

stage=qualificacao
podman --remote=false run --rm -i --name "$container" --pull=never --network=none \
  --http-proxy=false --userns=keep-id --user "$(id -u):$(id -g)" \
  --cap-drop=ALL --security-opt=no-new-privileges --cgroupns=private \
  --memory=2147483648 --cpu-period=100000 --cpu-quota=200000 \
  --read-only --workdir /swsc --env LC_ALL=C --env TZ=UTC \
  --env PYTHONPATH= --env PYTHONNOUSERSITE=1 --env PYTHONDONTWRITEBYTECODE=1 \
  --mount "type=bind,src=$repo,dst=/swsc,ro=true,bind-nonrecursive" \
  --mount "type=bind,src=$rebuilt,dst=/elf,ro=true,bind-nonrecursive" \
  --mount "type=bind,src=$out,dst=/out,ro=false,bind-nonrecursive" \
  "$image" bash -euo pipefail > "$out/console.log" 2> "$out/diagnostico.log" <<'CONTAINER'
umask 077
memory=$(cat /sys/fs/cgroup/memory.max)
cpu=$(cat /sys/fs/cgroup/cpu.max)
printf 'memory.max=%s\ncpu.max=%s\n' "$memory" "$cpu" > /out/cgroups.txt
[[ "$memory" == 2147483648 && "$cpu" == '200000 100000' ]]
[[ $(id -u) -ne 0 && $(uname -m) == x86_64 ]]
awk '$5 == "/swsc" && $6 ~ /(^|,)ro(,|$)/ {checkout=1}
     $5 == "/elf" && $6 ~ /(^|,)ro(,|$)/ {elf=1}
     $5 == "/out" && $6 ~ /(^|,)rw(,|$)/ {output=1}
     END {exit !(checkout && elf && output)}' /proc/self/mountinfo
[[ -x /lib64/ld-linux-x86-64.so.2 && -x /elf/swsc ]]
for package in libc6 libc-bin libc6-dev; do
  [[ $(dpkg-query -W -f='${Version}' "$package") == '2.41-12+deb13u4' ]]
done
zstd_version=$(zstd --version)
python3 -ESB - "$zstd_version" <<'PY'
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

assert sys.version_info >= (3, 11)
with sqlite3.connect(":memory:") as db:
    assert db.execute("select 1").fetchone() == (1,)
cloud = json.loads(Path("benchmarks/research/qualification-v1.json").read_bytes())
if sys.argv[1].strip() != cloud["zstd"]:
    raise SystemExit("Zstandard difere da versão registrada na qualificação Cloud")
pins = json.loads(Path("benchmarks/c07/binary-candidate/candidate-qa.json").read_bytes())
for name, pin in pins["direct_native_dependencies"].items():
    library = Path("/usr/lib/x86_64-linux-gnu") / name
    assert library.stat().st_size == pin["bytes"]
    with library.open("rb") as file:
        assert hashlib.file_digest(file, "sha256").hexdigest() == pin["sha256"]
PY

test ! -e /out/piloto
python3 -ESB benchmarks/research/qualify.py --binary /elf/swsc --work /out/piloto \
  --reserve-gib 4 > /out/debian.json.part
mv -- /out/debian.json.part /out/debian.json

python3 -ESB - /out/debian.json benchmarks/research/qualification-v1.json \
  > /out/comparacao.md <<'PY'
import json
from pathlib import Path
import sys

debian, cloud = (json.loads(Path(filename).read_bytes()) for filename in sys.argv[1:])
issues = []
for field in ("schema_version", "scope", "harness_sha256", "binary_sha256",
              "plan_sha256", "checkpoint_sha256", "reserve_bytes", "zstd"):
    if debian[field] != cloud[field]:
        issues.append(field)
if debian["campaign_started"] is not False or debian["independent_host_verified"] is not False:
    issues.append("escopo ou recuperação independente")
if len(debian["cases"]) != 6 or debian["receipt_count"] != 6:
    issues.append("quantidade de casos ou recibos")
offers = sum(case["offers"] for case in debian["cases"])
if offers != 71_218:
    issues.append("quantidade de ofertas")
for local, reference in zip(debian["cases"], cloud["cases"]):
    if local != reference:
        issues.append(f"identidade, insumos ou artefatos de {reference['id']}")
statuses = lambda result: {name: event["exit_code"] for name, event in result["events"].items()}
if statuses(debian) != statuses(cloud):
    issues.append("códigos da recusa de capacidade, interrupção, retomada ou verificação")

print("# SWSC Research Edition — Debian u4 e Codex Cloud")
print()
print(f"Debian • UTC {debian['started_at_utc']} • Python {debian['python']} • SQLite {debian['sqlite']}")
print(f"Cloud PR #82 • UTC {cloud['started_at_utc']} • Python {cloud['python']} • SQLite {cloud['sqlite']}")
print("Debian com quota de 2 CPUs e 2 GiB. Cloud com quota de 4 CPUs e 16 GiB.")
print()
if issues:
    print("**Divergência. Preserve o recibo e os resultados locais.**")
    for issue in issues:
        print(f"- {issue}")
    raise SystemExit(1)

print("Os seis casos e as 71.218 ofertas coincidem com a referência em identidade, insumos, hashes e tamanhos dos artefatos.")
print(f"Plano {debian['plan_sha256']} e checkpoint {debian['checkpoint_sha256']}.")
print("O qualificador confirmou recusa de capacidade, interrupção controlada, retomada, retry sem nova produção, reprodução, restauração de um bruto e reconstrução local do SQLite.")
print()
print("| Caso | Ofertas | Bruto (B) | Zstd (B) | Bruto ÷ Zstd |")
print("| --- | ---: | ---: | ---: | ---: |")
totals = {"raw": 0, "zstd": 0}
for case in debian["cases"]:
    raw, compressed = case["raw"]["bytes"], case["zstd"]["bytes"]
    totals["raw"] += raw
    totals["zstd"] += compressed
    print(f"| {case['id']} | {case['offers']} | {raw} | {compressed} | {raw / compressed:.2f}× |")
raw, compressed = totals["raw"], totals["zstd"]
print(f"| **Total** | {offers} | {raw} | {compressed} | {raw / compressed:.2f}× |")
print()
print("| Ambiente | Janela | Parede (s) | CPU dos filhos (s) | Ofertas/s |")
print("| --- | --- | ---: | ---: | ---: |")
for label, result in (("Debian", debian), ("Cloud", cloud)):
    events = result["events"]
    production = [events["first"], *(events[row["id"]] for row in result["cases"][1:])]
    for name, rows, produced in (
        ("Seis chamadas bem-sucedidas", production, offers),
        ("Reprodução serial", [events["reproduction"]], offers),
        ("Retry de verificação", [events["verified_retry"]], 0),
        ("Tentativa interrompida", [events["interrupted"]], 0),
    ):
        wall = sum(event["seconds"] for event in rows)
        cpu = sum(event["user_seconds"] + event["system_seconds"] for event in rows)
        rate = f"{produced / wall:.2f}" if produced else "—"
        print(f"| {label} | {name} | {wall:.6f} | {cpu:.6f} | {rate} |")
print()
print("| Ambiente | Maior RSS acumulado de filhos (KiB) | Pico amostrado de saídas (B) | Insumos alocados (B) | Área retida (B) | Área final (B) |")
print("| --- | ---: | ---: | ---: | ---: | ---: |")
for label, result in (("Debian", debian), ("Cloud", cloud)):
    rows = result["events"].values()
    rss = max(event["child_rss_highwater_kib"] for event in rows)
    peak = max(event["sampled_allocated_peak_bytes"] for event in rows)
    print(f"| {label} | {rss} | {peak} | {result['input_allocated_bytes']} | "
          f"{result['retained_allocated_bytes']} | {result['completed_work_allocated_bytes']} |")
print()
print("CPU é a soma de tempo de usuário e sistema dos filhos recolhidos. RSS é a marca acumulada de processos filhos, sem agregação de RSS concorrente. O pico de disco é amostrado e cobre a árvore observada de cada chamada. A área final inclui insumos, cópias e restauração. A tabela de vazão usa as mesmas janelas da referência.")
print()
print("Qualificação pública delimitada com reconstrução local. Zero Additional Cost. C07 inativo e Fase 2.6 bloqueada.")
PY
CONTAINER

stage=verificacao-final
verify_checkout
verify_artifacts
check_disk 4 > "$out/disco-depois.txt"
(
  cd -- "$out"
  sha256sum debian.json comparacao.md piloto/plan.json piloto/checkpoint.json > evidencias.sha256
)
printf '%s\n' 'QUALIFICACAO_PUBLICA_VERIFICADA' > "$out/estado.txt"
cat -- "$out/comparacao.md"
printf '\nPreserve toda a tentativa local em %s. Publique somente metadados sanitizados após revisão.\n' "$out"
