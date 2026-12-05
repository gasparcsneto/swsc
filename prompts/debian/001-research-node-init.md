# 001 — Inicialização e qualificação do Debian Research Node

## Missão do agente

Prepare um nó Debian 13 amd64 já autorizado e qualifique a execução serial da Research Edition. Reproduza o ELF selecionado de C07, execute os seis casos públicos de bancada e compare os resultados com o recibo Cloud do PR #82. Entregue um relatório revisável. Preserve o mesmo protocolo científico para Research e Hardened. A referência inicial é o merge `ed1a7dd8c2c57c1894276daf12397c276e35cb6a`. [PR #82](https://github.com/gasparcsneto/swsc/pull/82) · [Research Edition](../../docs/phase2/RESEARCH-EDITION.md) · [Relatório de referência](../../reports/swsc-research-edition-qualification.md)

Confirme a `main` e a árvore limpa da revisão escolhida. Leia `AGENTS.md`, governança, decisões, estado e fila do projeto, handoff, impedimentos e matriz de liberação. Registre o SHA de trabalho e a proveniência dos insumos. Para a comparação exata, use o harness e o recibo Cloud do PR #82 ou uma revisão que preserve seus bytes. Se houver diferença, examine o diff e reporte a bancada como distinta até estabelecer equivalência. Trabalhe em escopo separado do PR #81 e preserve seus registros. [Regras dos agentes](../../AGENTS.md) · [Governança](../../GOVERNANCE.md) · [Decisões](../../DECISIONS.md) · [Estado](../../PROJECT_STATE.json) · [Fila](../../TASK_QUEUE.json) · [Handoff](../../HANDOFF.md)

Mantenha C01–C08, os hashes congelados de C07, a retenção integral das 9.600 execuções principais e seus auxiliares e Duke OS somente leitura. O lote abaixo tem plano, gênese e recibos próprios. Mantenha C07 sem ativação, a Fase 2.6 bloqueada e os impedimentos sem alteração. Use um único escritor, somente fixtures públicas, sem campanhas, sem dados privados e sem transferências científicas. Zero Additional Cost é obrigatório. [Gates](../../docs/phase2/PHASE26-UNLOCK.md) · [Impedimentos](../../BLOCKERS.md)

## 1. Preparar o ambiente

- Use um Debian 13 `amd64` existente. Se for o convidado autorizado no MacBook Intel, a referência de bancada é 2 vCPU, 3 GiB de RAM e disco expansível com teto de 32 GiB. Confirme no host que a aceleração HVF está ativa e que o APFS mantém **100 GiB livres após descontar o crescimento máximo restante da imagem e os temporários do host**. Confira antes de ligar e entre etapas. Use o convidado para as fixtures. Uma segunda VM no mesmo host e SSD não comprova independência física. [Compatibilidade e limites](../../docs/phase2/RESEARCH-EDITION.md#linux-x86-64-no-macbook-intel)
- Use um volume Linux local, com folga para o cache Cargo, build e os resultados. O harness exige reserva do volume mais **2 GiB** no início, revalida reserva mais **1 GiB** nas chamadas de produção e acrescenta o tamanho do bruto antes da restauração explícita. Some separadamente o espaço do build, o que já está retido, os logs e temporários. Em volume direto use a reserva aplicável. O valor de 4 GiB é para um convidado com orçamento limitado já aprovado, além da proteção separada do APFS. Pare se espaço, inodes ou memória estiverem abaixo do necessário. Preserve saídas anteriores.
- Use Git e certificados CA, Bash e utilitários base, Python 3.11+ com `sqlite3`, Zstandard CLI 1.5.7 para a comparação, `file`, `readelf` (binutils), compilador C e linker do build pinado, `libc6-dev` e Rust/Cargo 1.85.1. Verifique o que já está disponível. Se faltar pacote e a administração do convidado estiver autorizada, use os repositórios assinados do Debian. Examine a simulação do APT antes de instalar. Se a operação exigir instalar ou alterar o host, aguarde a autorização aplicável. [Build pinado](../../ci/c07-controls.sh) · [Debian 13](https://www.debian.org/releases/trixie/)

Se a VM estiver autorizada para preparar dependências faltantes, simule por exemplo `apt-get -s install --no-install-recommends ca-certificates git python3 zstd file`. Instale somente os itens faltantes de fonte oficial após conferir o plano. Para GCC, binutils, libc e libgcc, confira os pins no ambiente de build antes de qualquer instalação. Para Rust, reutilize a toolchain validada ou use a distribuição oficial. Se o Rustup oficial já estiver disponível e a instalação tiver sido autorizada, `rustup toolchain install 1.85.1 --profile minimal` prepara o compilador fixado. [Toolchain](../../rust-toolchain.toml) · [Distribuição Rust](https://www.rust-lang.org/tools/install)

Execute os blocos na mesma sessão Bash, na raiz do checkout. Defina `SWSC_WORK_PARENT` em um volume autorizado com capacidade antes de abrir a bancada. Defina também `SWSC_RESERVE_GIB` para o volume aprovado, se for diferente dos 100 GiB padrão. O convidado de 32 GiB pode usar 4 GiB após aferição separada da reserva do host. O diretório de trabalho será novo, privado e fora do Git.

```bash
set -euo pipefail
umask 077
unset PYTHONOPTIMIZE PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
: "${SWSC_WORK_PARENT:?Defina o diretório local autorizado para a bancada}"
test "$(uname -s)" = Linux
test "$(uname -m)" = x86_64
test "$(dpkg --print-architecture)" = amd64
test "$(cut -d. -f1 /etc/debian_version)" = 13
test -z "$(git status --porcelain)"
source_sha=787740ebe6dd2b03b870bc03944b0ae4eafd9740
if ! git cat-file -e "$source_sha^{commit}"; then
  printf 'Fonte C07 ausente. Confira o origin público e obtenha o SHA %s antes de reiniciar.\n' "$source_sha" >&2
  exit 1
fi
df -h -- "$SWSC_WORK_PARENT"
df -i -- "$SWSC_WORK_PARENT"
free -m
reserve_gib=${SWSC_RESERVE_GIB:-100}
python3 -I - "$SWSC_WORK_PARENT" "$reserve_gib" <<'PY'
import shutil
import sys

reserve = int(sys.argv[2])
if reserve < 1 or shutil.disk_usage(sys.argv[1]).free < (reserve + 2) * (1 << 30):
    raise SystemExit("Saldo insuficiente para a reserva e o piso de bancada")
PY
work=$(mktemp -d "${SWSC_WORK_PARENT%/}/swsc-research-node.XXXXXXXX")
{
  date -u +'%Y-%m-%dT%H:%M:%SZ'
  git rev-parse HEAD
  uname -srmo
  cat /etc/debian_version
  nproc
  python3 -c 'import sqlite3, sys; assert sys.version_info >= (3, 11); print(sys.version); print(sqlite3.sqlite_version)'
  zstd --version
  file --version | sed -n '1p'
  readelf --version | sed -n '1p'
  cc --version | sed -n '1p'
  ld --version | sed -n '1p'
  free -m
  df -Pk -- "$work"
  df -Pi -- "$work"
} > "$work/environment.txt"
```

## 2. Reproduzir o ELF congelado

Use a fonte atestada **`787740ebe6dd2b03b870bc03944b0ae4eafd9740`** para compilar. Use as ferramentas, os recibos e o manifesto da revisão integrada para verificar. Uma árvore atual de desenvolvimento e um build Cargo solto podem produzir outros bytes. Mantenha o checkout e o lockfile congelados. O download inicial de dependências públicas ocorre antes do build offline em cache dedicado. Se usar uma toolchain oficial existente fora do Rustup, defina `SWSC_RUST_TOOLCHAIN` como o diretório que contém `bin/rustc` e `bin/cargo`. Para usar um cache já disponível, defina `SWSC_SEED_CACHE` como a raiz que contém `registry/` e registre sua proveniência. [Procedimento C07](../../ci/c07-controls.sh) · [Build científico](../../tools/scientific_build.py)

```bash
candidate=benchmarks/c07/binary-candidate
if [[ -n "${SWSC_RUST_TOOLCHAIN:-}" ]]; then
  toolchain=$(realpath -- "$SWSC_RUST_TOOLCHAIN")
else
  rustc_bin=$(rustup which --toolchain 1.85.1 rustc)
  toolchain=${rustc_bin%/bin/rustc}
fi
rustc_bin="$toolchain/bin/rustc"
mkdir "$work/source"
git archive "$source_sha" | tar -x -C "$work/source"
if [[ -n "${SWSC_SEED_CACHE:-}" ]]; then
  seed_cache=$(realpath -- "$SWSC_SEED_CACHE")
  test -d "$seed_cache/registry"
else
  seed_cache="$work/cargo-cache"
  mkdir "$seed_cache"
  CARGO_HOME="$seed_cache" CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse \
    RUSTC="$rustc_bin" "$toolchain/bin/cargo" fetch --locked \
    --manifest-path "$work/source/Cargo.toml"
fi
```

Se `git cat-file` indicar ausência em checkout raso, confira o origin público oficial, execute `git fetch --no-tags origin 787740ebe6dd2b03b870bc03944b0ae4eafd9740` e reinicie na preparação. `cargo fetch` sem `--target` popula também as dependências condicionais do lockfile. Use um cache existente validável quando a rede estiver fora do escopo. Depois do preparo, o build verifica os arquivos da fonte, os checksums do cache e os hashes de Rust, Cargo, compilador C e linker em área de compilação isolada.

Antes do build, reproduza localmente a checagem de dependências nativas do controle C07. Divergência interrompe o caminho nativo. A rota de referência é o ambiente descartável do controle oficial, com imagem Debian pela digest e snapshot assinado de 20/09/2026. Em Debian 13 cuja toolchain de sistema divirja, use esse ambiente somente se já disponível e autorizado. O wrapper `cold-build` comprova os pins, mas descarta a saída temporária no fim. Para qualificar o nó, execute o comando `scientific_build.py` abaixo dentro de um ambiente de build equivalente, com a fonte, o cache e a toolchain disponíveis e uma saída local retida. Preserve a versão do host e as proteções do APT. Se nenhum ambiente pinado estiver disponível, reporte o bloqueio e pare antes do piloto. [Recebimento de bibliotecas](../../benchmarks/c07/binary-candidate/candidate-qa.json) · [Ambiente exato do controle](../../ci/c07-controls.sh)

```bash
python3 -I - "$candidate/candidate-qa.json" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

pins = json.loads(Path(sys.argv[1]).read_bytes())["direct_native_dependencies"]
for name, pin in pins.items():
    library = Path("/usr/lib/x86_64-linux-gnu") / name
    with library.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == pin["sha256"], name
    assert library.stat().st_size == pin["bytes"], name
PY

python3 -B tools/scientific_build.py \
  --source "$work/source" --cache "$seed_cache" --toolchain "$toolchain" \
  --commit "$source_sha" --source-receipt "$candidate/source-receipt.json" \
  --receipt-sha256 5af55a74356c5a97201a70fdd347b381f2b90342c557bd6c9e6fce863c3bafff \
  --expected-manifest "$candidate/manifest.json" \
  --expected-manifest-sha256 3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8 \
  --output "$work/rebuilt" | tee "$work/build.txt"

binary="$work/rebuilt/swsc"
printf '%s  %s\n' 38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8 "$binary" \
  | sha256sum --check
test "$(stat -c %s -- "$binary")" = 1483736
cmp "$work/rebuilt/manifest.json" "$candidate/manifest.json"
cmp "$work/rebuilt/sbom.json" "$candidate/sbom.json"
{
  file "$binary"
  readelf -h -l -d --version-info "$binary"
} > "$work/elf.txt"
/lib64/ld-linux-x86-64.so.2 --verify "$binary"
/lib64/ld-linux-x86-64.so.2 --list "$binary" >> "$work/elf.txt"
```

Registre o formato ELF x86-64, o interpretador `/lib64/ld-linux-x86-64.so.2`, `libgcc_s.so.1`, `libc.so.6` e versões de símbolos glibc até `GLIBC_2.34`. Se o build ocorrer numa instância diferente da que vai executar, confira o SHA e o tamanho antes e depois da disponibilização por meio autorizado. Preserve os bytes, o manifesto de build e o SBOM. Confira a compatibilidade do loader e das bibliotecas no executor. [Manifesto congelado](../../benchmarks/c07/binary-candidate/manifest.json) · [C07](../../docs/phase2/C07-FREEZE.md)

## 3. Executar a qualificação e os benchmarks

Use o harness existente, sem alterações aos parâmetros, sem abrir o plano da campanha. O tempo e a capacidade devem ser medidos no nó real. Deixe o host sem cargas concorrentes da bancada e registre pressão de memória, swap e saldo antes e depois. A preparação e o build ficam fora da comparação de tempo da rodada. Use o valor de reserva registrado na preparação.

```bash
python3 -B benchmarks/c07/freeze.py --check
sha256sum benchmarks/research/qualify.py
python3 -B benchmarks/research/qualify.py \
  --binary "$binary" --work "$work/pilot" --reserve-gib "$reserve_gib" \
  > "$work/debian-qualification.json" 2> "$work/pilot.stderr"
{
  df -Pk -- "$work"
  df -Pi -- "$work"
  free -m
} > "$work/resources-after.txt"
```

| ID do caso | Perfil | Ofertas |
| --- | --- | ---: |
| `research-qual-16-xy` | CAP-04 16×16 XY | 16.384 |
| `research-qual-16-updown` | CAP-04 16×16 up/down | 16.384 |
| `research-qual-8-low-baseline` | H-S2 8×8, 1%, baseline | 6.937 |
| `research-qual-8-low-hsf` | H-S2 8×8, 1%, HSF | 6.937 |
| `research-qual-8-high-baseline` | H-S2 8×8, 25%, baseline | 12.288 |
| `research-qual-8-high-hsf` | H-S2 8×8, 25%, HSF | 12.288 |

O harness usa os prefixos públicos, valida semanticamente o NDJSON, publica os manifestos e verifica o Zstandard. Recusa a capacidade insuficiente e interrompe o próprio produtor depois de o segundo NDJSON aparecer em staging, antes da publicação desse caso. A retomada verifica o primeiro resultado e termina o lote. O retry final só verifica os seis resultados. A passagem serial nova mede a reprodução em raiz diferente. O harness descomprime e verifica os seis arquivos, materializa uma restauração integral e reconstitui os seis recibos em SQLite novo com o mesmo checkpoint, na própria instância. Não envie sinais manuais a outros processos. Em caso de erro, preserve os logs e o staging da fixture, reporte a fronteira atingida e execute uma tentativa posterior em raiz nova só após corrigir a causa. [Harness](../../benchmarks/research/qualify.py) · [Retomada](../../docs/phase2/RESUME.md) · [Índice](../../docs/phase2/EFF_INDEX.md)

Execute as suítes direcionadas com o ELF verificado. Registre cada código de saída.

```bash
export SWSC_TEST_BINARY="$binary"
for suite in campaign_v2_test.py archive_result_test.py evidence_index_test.py; do
  python3 -B -m unittest discover -s tests -p "$suite"
done
```

## 4. Comparar com o recibo Cloud

Use `benchmarks/research/qualification-v1.json` do PR #82. A referência registrou 71.218 ofertas, **231.218.758 B brutos**, **15.270.331 B comprimidos**, **15,14×** e **10,25 s** de parede na passagem serial nova. Compare primeiro identidade e integridade. O checkpoint vincula os membros arquivados. Uma mudança dos bytes comprimidos pode alterar o checkpoint mesmo com o bruto igual. Preserve ambos os recibos, inspecione versões e compare as identidades antes de classificar qualquer divergência. Mantenha o estado pendente se faltar equivalência. [Recibo Cloud](../../benchmarks/research/qualification-v1.json) · [Relatório Cloud](../../reports/swsc-research-edition-qualification.md)

```bash
python3 -I - benchmarks/research/qualification-v1.json "$work/debian-qualification.json" <<'PY'
import json
from pathlib import Path
import sys

cloud, debian = (json.loads(Path(name).read_bytes()) for name in sys.argv[1:])
assert cloud["scope"] == debian["scope"] == "public_qualification_only"
assert debian["campaign_started"] is False and debian["independent_host_verified"] is False
assert cloud["receipt_count"] == debian["receipt_count"] == 6
for key in ("harness_sha256", "binary_sha256", "plan_sha256"):
    assert cloud[key] == debian[key], key
rows = tuple(zip(cloud["cases"], debian["cases"], strict=True))
assert len(rows) == 6
assert sum(case["offers"] for _, case in rows) == 71218
for expected, observed in rows:
    for key in ("id", "profile", "offers", "inputs", "raw", "zstd"):
        assert expected[key] == observed[key], (observed["id"], key)
assert debian["checkpoint_sha256"] == cloud["checkpoint_sha256"]
assert debian["events"]["reserve_rejection"]["exit_code"] == 1
assert debian["events"]["interrupted"]["exit_code"] == -9
assert all(event["exit_code"] == 0 for name, event in debian["events"].items()
           if name not in {"reserve_rejection", "interrupted"})
for name, run in (("Cloud", cloud), ("Debian", debian)):
    wall = run["events"]["reproduction"]["seconds"]
    peak = max(event["sampled_allocated_peak_bytes"] for event in run["events"].values())
    print(f"{name}: {wall:.3f} s serial, {71218 / wall:.1f} ofertas/s, pico amostrado {peak} B")
PY
```

Compare as mesmas janelas `reproduction` e `verified_retry`. Na primeira, reporte parede, CPU de usuário e de sistema, ofertas por segundo e relação Debian/Cloud. Para lotes de um, informe separadamente o custo de revalidar prefixos. Reporte por caso os bytes brutos e Zstandard, a razão bruto/comprimido e o hash. Separe bytes lógicos de alocação real, staging parcial, acervo retido e espaço total da bancada. O RSS no recibo é a máxima acumulada dos processos filhos recolhidos, não o pico da VM. O pico de disco é amostrado na árvore de saídas e pode omitir transientes, insumos e outros diretórios. Compare os valores com orçamento, vCPU, RAM, swap, armazenamento e versão das dependências de cada ambiente. Tempo e memória podem divergir sem afetar a identidade científica da fixture. A amostra não sustenta inferência científica ou capacidade da campanha integral.

## 5. Entregar o relatório

Produza um relatório versionado para a bancada Debian com as seguintes seções.

1. **Escopo e proveniência.** Revisão do prompt e do checkout, data UTC, autorização aplicável, referência Cloud, Debian, arquitetura, vCPU, RAM, tipo de disco, virtualização, espaço e inodes antes e depois, reserva do convidado e reserva do host quando aplicável.
2. **Reprodução do ELF.** Fonte, toolchain, versões nativas, proveniência e verificação do cache, tamanho e SHA do ELF, identidade do manifesto e SBOM, compatibilidade do loader e logs sanitizados.
3. **Resultados.** Seis casos, 71.218 ofertas, SHA do plano e checkpoint, integridade dos brutos e arquivos, recusa de capacidade, fronteira da interrupção, retomada e reconstrução do SQLite. Declare precisamente o ambiente onde ocorreu a restauração.
4. **Benchmarks.** Tabela lado a lado com parede, CPU, RSS, volumes, compressão, espaço temporário, taxa de ofertas e limitações. Explique diferenças de configuração e medições ausentes. Use `PASSOU`, `FALHOU` ou `NÃO EXECUTADO` por controle, conforme as evidências.
5. **Decisão.** Diga se o nó passou no escopo de bancada. Relacione os impedimentos abertos e o próximo pré-requisito verificável. C07 operacional ainda requer recuperação independente, vínculo do produtor e aceite por SHA. B-P2-6-CAP e B-REGEN-DURABLE requerem capacidade e retenção demonstradas. Respeite B-SCES-REVIEW, B-SCES-RECOVERY e os demais gates aplicáveis à rota. Mantenha a Fase 2.6 bloqueada. [Matriz vigente](../../docs/phase2/PHASE26-UNLOCK.md)

Conserve evidência bruta e arquivos na raiz local autorizada. Publique somente documentação, métricas e recibos da fixture pública previamente revisados, quando permitido, em PR separado. Revise os logs para excluir caminhos e identificadores privados, credenciais, chaves e dados científicos. Registre o autor, a revisão independente disponível, o SHA exato e o resultado do CI padrão gratuito conforme a governança. Um teste pulado não conta como aprovado. [Governança de merge](../../GOVERNANCE.md#gate-de-merge) · [CI oficial](../../docs/phase2/CI.md)
