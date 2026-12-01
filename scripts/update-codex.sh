#!/usr/bin/env bash
set -euo pipefail

MODE=""
ARCHIVE=""
STAGING=""
PUBLISHED_PATHS=()
PUBLISHED_IDENTITIES=()
PUBLISH_COMPLETE=0
CHECKSUM_DESTINATION=""
CHECKSUM_IDENTITY=""

function printhelp() {
    local exit_status="${1}"
    cat <<EOF
Usage: bash ${0} [--build | --install ARCHIVE]

  -b, --build            Build a native Linux GNU package with dev.Dockerfile (default).
  -i, --install ARCHIVE  Verify and install a trusted package into the existing daemon.
  -h, --help             Show this help.

Build requires a clean checkout, Git, Docker and flock; it reuses the existing caches.
Install requires Linux, Bash and Python 3. Copy this script, the .tar.gz and its
adjacent .sha256 file to the server. Use the daemon's user and CODEX_HOME.
The checksum checks integrity, not publisher identity: use a trusted package.
Installation pins this package and restarts a running daemon. No sudo is used.
This script does not fetch, merge or push Git branches.
EOF
    exit "${exit_status}"
}

function invalidargument() {
    printf 'Error: Invalid argument "%s" for option "%s".\n' "${2}" "${1}" >&2
    printhelp 1
}

function checkargsvalid() {
    local argument_value="${2-}"
    if [[ -z "${argument_value}" || "${argument_value}" == '-'* ]]; then
        invalidargument "${1}" "${argument_value}"
    fi
}

function checkexpectedargs() {
    local argument_value="${2--}"
    if [[ "${argument_value}" != '-'* ]]; then
        invalidargument "${1}" "${argument_value}"
    fi
}

function cleanup() {
    local index current_identity
    # The last rename commits the package, including a signal just after mv returns.
    if [[ -n "${CHECKSUM_DESTINATION}" && ( -e "${CHECKSUM_DESTINATION}" || -L "${CHECKSUM_DESTINATION}" ) ]]; then
        if current_identity="$(stat -c '%d:%i' -- "${CHECKSUM_DESTINATION}")"; then
            if [[ "${current_identity}" == "${CHECKSUM_IDENTITY}" ]]; then
                PUBLISH_COMPLETE=1
            fi
        fi
    fi
    if [[ "${PUBLISH_COMPLETE}" == 0 ]]; then
        for index in "${!PUBLISHED_PATHS[@]}"; do
            if [[ -e "${PUBLISHED_PATHS[index]}" || -L "${PUBLISHED_PATHS[index]}" ]]; then
                if current_identity="$(stat -c '%d:%i' -- "${PUBLISHED_PATHS[index]}")"; then
                    if [[ "${current_identity}" == "${PUBLISHED_IDENTITIES[index]}" ]]; then
                        printf 'Rolling back incomplete output: %s\n' "${PUBLISHED_PATHS[index]}" >&2
                        if ! rm -rf -- "${PUBLISHED_PATHS[index]}"; then
                            printf 'Error: Could not remove incomplete output: %s\n' "${PUBLISHED_PATHS[index]}" >&2
                        fi
                    fi
                fi
            fi
        done
    fi
    if [[ -n "${STAGING}" ]]; then
        rm -rf -- "${STAGING}"
    fi
}

function publish_artifact() {
    local source="${1}" destination="${2}" identity
    [[ ! -e "${destination}" && ! -L "${destination}" ]] || {
        printf 'Error: Publication destination appeared during build: %s\n' "${destination}" >&2
        return 1
    }
    identity="$(stat -c '%d:%i' -- "${source}")"
    # Register before mv, so an interrupt cannot strand an unregistered output.
    PUBLISHED_PATHS+=("${destination}")
    PUBLISHED_IDENTITIES+=("${identity}")
    mv --no-target-directory --no-clobber -- "${source}" "${destination}"
    if [[ -e "${source}" || -L "${source}" ]]; then
        printf 'Error: Publication destination already exists: %s\n' "${destination}" >&2
        return 1
    fi
}

function install_package() {
    STAGING="$(mktemp -d)"
    python3 - "${ARCHIVE}" "${STAGING}" <<'PY'
import hashlib
import json
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import sys
import tarfile

archive, staging = map(Path, sys.argv[1:])
checksum = Path(str(archive) + ".sha256")
for path in (archive, checksum):
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"Expected a regular file: {path}")
match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *]([^\r\n]+)\n?", checksum.read_text())
if match is None or match[2] != archive.name:
    raise SystemExit("Checksum file must contain exactly one entry for this archive")
digest = hashlib.sha256()
private_archive = staging / "verified.tar.gz"
with archive.open("rb") as source, private_archive.open("xb") as destination:
    while chunk := source.read(1024 * 1024):
        digest.update(chunk)
        destination.write(chunk)
if digest.hexdigest() != match[1].lower():
    raise SystemExit("Archive SHA-256 mismatch; daemon was not called")
package = staging / "package"
package.mkdir()
with tarfile.open(private_archive, "r:gz") as source:
    members = source.getmembers()
    names = set()
    for member in members:
        path = PurePosixPath(member.name)
        if (path.is_absolute() or ".." in path.parts or not path.parts
                or not (member.isfile() or member.isdir()) or path in names):
            raise SystemExit(f"Unsafe or duplicate archive member: {member.name!r}")
        names.add(path)
    # Create regular files ourselves: never restore links, owners or special mode bits.
    for member in members:
        destination = package.joinpath(*PurePosixPath(member.name).parts)
        if member.isdir():
            destination.mkdir(parents=True, exist_ok=True)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as content, destination.open("xb") as output:
                shutil.copyfileobj(content, output)
            destination.chmod(member.mode & 0o755)
manifest = json.loads((package / "codex-package.json").read_text())
target = {"x86_64": "x86_64", "aarch64": "aarch64"}.get(platform.machine())
expected = {"layoutVersion": 1, "variant": "codex", "entrypoint": "bin/codex",
            "execServer": "bin/codex-exec-server", "resourcesDir": "codex-resources",
            "pathDir": "codex-path", "target": f"{target}-unknown-linux-gnu"}
if sys.platform != "linux" or target is None or any(manifest.get(k) != v for k, v in expected.items()):
    raise SystemExit("Package layout or target does not match this Linux server")
for name in ("bin/codex", "bin/codex-code-mode-host", "bin/codex-exec-server",
             "codex-path/rg", "codex-resources/bwrap"):
    path = package / name
    if not path.is_file() or not path.stat().st_mode & stat.S_IXUSR:
        raise SystemExit(f"Missing executable: {name}")
print(f"Verified package {manifest.get('version', '(unknown version)')}", flush=True)
PY
    printf 'Selecting and pinning this package; a running daemon will restart.\n'
    "${STAGING}/package/bin/codex" app-server daemon update --from-cli --yes
}

function build_package() {
    local root target_dir build_dir head revision metadata target version archive_name package_dir container_stage build_lock changes current_head
    local -a mounts fields
    root="$(cd -- "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")/.." && pwd -P)"
    [[ -f "${root}/dev.Dockerfile" && -f "${root}/dev.Dockerfile.dockerignore" ]] || {
        printf 'Error: Run --build from a checkout containing dev.Dockerfile and its ignore file.\n' >&2
        return 1
    }
    changes="$(git --no-optional-locks -C "${root}" status --porcelain=v1 --untracked-files=normal)"
    if [[ -n "${changes}" ]]; then
        printf 'Error: Commit or preserve local changes before building a revision-labelled package.\n' >&2
        return 1
    fi
    head="$(git -C "${root}" rev-parse HEAD)"
    revision="$(git -C "${root}" rev-parse --short=12 "${head}")"
    target_dir="${root}/codex-rs/target"
    build_dir="${target_dir}/dev-build"
    for package_dir in "${root}/codex-rs" "${target_dir}" "${build_dir}" "${target_dir}/dev-cargo"; do
        [[ ! -L "${package_dir}" ]] || { printf 'Error: Symlinked build path: %s\n' "${package_dir}" >&2; return 1; }
    done
    mkdir -p -- "${target_dir}"
    exec {build_lock}<"${target_dir}"
    flock --nonblock "${build_lock}" || { printf 'Error: Another build or cleanup holds the build lock.\n' >&2; return 1; }
    mkdir -p -- "${build_dir}" "${target_dir}/dev-cargo"
    docker build -f "${root}/dev.Dockerfile" -t codex-server-dev:local \
        --build-arg "USER_UID=$(id -u)" --build-arg "USER_GID=$(id -g)" "${root}"
    mounts=(--mount "type=bind,src=${root},dst=/workspace,readonly"
        --mount "type=bind,src=${target_dir},dst=/workspace/codex-rs/target"
        --mount "type=bind,src=${target_dir}/dev-cargo,dst=/opt/cargo"
        --mount "type=bind,src=${build_dir},dst=/opt/target"
        -e CARGO_PROFILE_DEV_DEBUG=0 -e CARGO_PROFILE_TEST_DEBUG=0 -e CODEX_REPO_ROOT=/workspace)
    metadata="$(docker run --rm --init -i "${mounts[@]}" --entrypoint python3 codex-server-dev:local - "${revision}" <<'PY'
import subprocess
import sys
import tomllib
from pathlib import Path

host = next(line[6:] for line in subprocess.check_output(["rustc", "-vV"], text=True).splitlines()
            if line.startswith("host: "))
version = tomllib.loads(Path("/workspace/codex-rs/Cargo.toml").read_text())["workspace"]["package"]["version"]
base, separator, metadata = version.partition("+")
print(host)
print(f"{base}-fork.r{sys.argv[1]}" + (f"+{metadata}" if separator else ""))
PY
    )"
    mapfile -t fields <<<"${metadata}"
    [[ "${#fields[@]}" == 2 ]] || { printf 'Error: Unexpected Docker build metadata.\n' >&2; return 1; }
    target="${fields[0]}"
    version="${fields[1]}"
    case "${target}" in
        x86_64-unknown-linux-gnu|aarch64-unknown-linux-gnu) ;;
        *) printf 'Error: Unsupported native build target: %s\n' "${target}" >&2; return 1 ;;
    esac
    archive_name="codex-${version}-${target}.tar.gz"
    package_dir="${build_dir}/package-${revision}"
    if [[ -e "${package_dir}" || -L "${package_dir}" || -e "${build_dir}/${archive_name}" || -L "${build_dir}/${archive_name}" || -e "${build_dir}/${archive_name}.sha256" || -L "${build_dir}/${archive_name}.sha256" ]]; then
        printf 'Error: Output already exists for revision %s; inspect it before rebuilding:\n%s\n' "${revision}" "${build_dir}" >&2
        return 1
    fi
    STAGING="$(mktemp -d "${build_dir}/.codex-package.XXXXXX")"
    container_stage="/opt/target/${STAGING##*/}"
    docker run --rm --init "${mounts[@]}" codex-server-dev:local \
        build --locked --release --target "${target}" \
        --bin codex --bin codex-code-mode-host --bin codex-exec-server --bin bwrap
    docker run --rm --init "${mounts[@]}" --entrypoint python3 codex-server-dev:local \
        /workspace/scripts/build_codex_package.py --target "${target}" --cargo-profile release --strip all \
        --package-version "${version}" \
        --entrypoint-bin "/opt/target/${target}/release/codex" \
        --code-mode-host-bin "/opt/target/${target}/release/codex-code-mode-host" \
        --exec-server-bin "/opt/target/${target}/release/codex-exec-server" \
        --bwrap-bin "/opt/target/${target}/release/bwrap" \
        --package-dir "${container_stage}/package" --archive-output "${container_stage}/${archive_name}"
    docker run --rm --init "${mounts[@]}" --workdir "${container_stage}" \
        --entrypoint bash codex-server-dev:local -c '
set -euo pipefail
sha256sum "$1" > "$1.sha256"
sha256sum --check "$1.sha256"
./package/bin/codex --version
' -- "${archive_name}"
    current_head="$(git -C "${root}" rev-parse HEAD)"
    changes="$(git --no-optional-locks -C "${root}" status --porcelain=v1 --untracked-files=normal)"
    if [[ "${current_head}" != "${head}" || -n "${changes}" ]]; then
        printf 'Error: Checkout changed during the build; package was not published.\n' >&2
        return 1
    fi
    CHECKSUM_IDENTITY="$(stat -c '%d:%i' -- "${STAGING}/${archive_name}.sha256")"
    CHECKSUM_DESTINATION="${build_dir}/${archive_name}.sha256"
    publish_artifact "${STAGING}/package" "${package_dir}"
    publish_artifact "${STAGING}/${archive_name}" "${build_dir}/${archive_name}"
    publish_artifact "${STAGING}/${archive_name}.sha256" "${CHECKSUM_DESTINATION}"
    PUBLISH_COMPLETE=1
    printf 'Package: %s\nChecksum: %s\n' "${build_dir}/${archive_name}" "${build_dir}/${archive_name}.sha256"
    printf 'Copy scripts/update-codex.sh and both files to the server, then run:\n'
    printf 'bash update-codex.sh --install %q\n' "${archive_name}"
}

while [[ $# -gt 0 ]]; do
    case "${1}" in
        -h|--help) checkexpectedargs "${1}" "${2--}"; printhelp 0 ;;
        -b|--build)
            checkexpectedargs "${1}" "${2--}"
            [[ -z "${MODE}" ]] || invalidargument "${1}" 'choose one mode'
            MODE=build
            shift
            ;;
        -i|--install)
            checkargsvalid "${1}" "${2-}"
            [[ -z "${MODE}" ]] || invalidargument "${1}" 'choose one mode'
            MODE=install
            ARCHIVE="${2}"
            shift 2
            ;;
        *) invalidargument 'command line' "${1}" ;;
    esac
done

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ "${MODE:-build}" == install ]]; then
    install_package
else
    build_package
fi
