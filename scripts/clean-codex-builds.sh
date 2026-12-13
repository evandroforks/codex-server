#!/usr/bin/env bash
set -euo pipefail

KEEP=2
APPLY=0
CLEAN_DEBUG=0

function printhelp() {
    local exit_status="${1}"
    cat <<EOF
Usage: bash ${0} [--keep COUNT] [--debug] [--apply]

  -k, --keep COUNT  Preserve this many most recent package revisions (default: 2).
  -d, --debug       Also select the development/test debug directory for cleanup.
  -a, --apply       Remove the listed artifacts. Default is preview only.
  -h, --help        Show this help.

Requires Linux, Bash, Python 3 and flock. By default, only recognized package
directories, archives and checksum files under codex-rs/target/dev-build are selected.
With --debug, also select codex-rs/target/dev-build/debug; package retention still applies.
Recency is the newest artifact modification time for each revision; ties use the
revision name. Cargo caches, release targets, unknown files and daemon installs
are preserved. Finish validation and all other builds using these caches before --apply.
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

while [[ $# -gt 0 ]]; do
    case "${1}" in
        -h|--help) checkexpectedargs "${1}" "${2--}"; printhelp 0 ;;
        -k|--keep)
            checkargsvalid "${1}" "${2-}"
            [[ "${2}" =~ ^[1-9][0-9]*$ ]] || invalidargument "${1}" "${2}"
            KEEP="${2}"
            shift 2
            ;;
        -a|--apply) checkexpectedargs "${1}" "${2--}"; APPLY=1; shift ;;
        -d|--debug) checkexpectedargs "${1}" "${2--}"; CLEAN_DEBUG=1; shift ;;
        *) invalidargument 'command line' "${1}" ;;
    esac
done

ROOT="$(cd -- "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")/.." && pwd -P)"
TARGET_DIR="${ROOT}/codex-rs/target"
for BUILD_PATH in "${ROOT}/codex-rs" "${TARGET_DIR}" "${TARGET_DIR}/dev-build"; do
    [[ ! -L "${BUILD_PATH}" ]] || { printf 'Error: Symlinked build path: %s\n' "${BUILD_PATH}" >&2; exit 1; }
done
if [[ ! -d "${TARGET_DIR}/dev-build" ]]; then
    printf 'No package build directory; nothing to clean.\n'
    exit 0
fi
exec {BUILD_LOCK}<"${TARGET_DIR}"
flock --nonblock "${BUILD_LOCK}" || { printf 'Error: Another build or cleanup holds the build lock.\n' >&2; exit 1; }

python3 - "${TARGET_DIR}/dev-build" "${KEEP}" "${APPLY}" "${CLEAN_DEBUG}" <<'PY'
import json
from pathlib import Path
import re
import shutil
import stat
import sys

root = Path(sys.argv[1])
keep, apply = int(sys.argv[2]), sys.argv[3] == "1"
clean_debug = sys.argv[4] == "1"
directory_pattern = re.compile(r"package-([0-9a-f]{12,40})")
archive_pattern = re.compile(r"codex-.+-fork\.r([0-9a-f]{12,40})(?:\+[^/]+)?-(?:x86_64|aarch64)-unknown-linux-gnu\.tar\.gz(?:\.sha256)?")
groups = {}
debug_candidates = []
for entry in sorted(root.iterdir()):
    if clean_debug and entry.name == "debug":
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise SystemExit(f"Refusing symlinked debug directory: {entry}")
        if not stat.S_ISDIR(info.st_mode):
            raise SystemExit(f"Expected a debug directory: {entry}")
        debug_candidates.append((entry, info))
        continue
    directory = directory_pattern.fullmatch(entry.name)
    archive = archive_pattern.fullmatch(entry.name)
    if directory is None and archive is None:
        continue
    info = entry.lstat()
    if stat.S_ISLNK(info.st_mode):
        raise SystemExit(f"Refusing symlinked artifact: {entry}")
    revision = (directory or archive)[1]
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise SystemExit(f"Expected a package directory: {entry}")
        manifest_path = entry / "codex-package.json"
        if manifest_path.is_symlink() or not manifest_path.is_file():
            print(f"Preserving unrecognized directory: {entry}")
            continue
        manifest = json.loads(manifest_path.read_text())
        version = manifest.get("version", "")
        match = re.search(r"\.r([0-9a-f]{12,40})(?:\+[^/]*)?$", version)
        if manifest.get("variant") != "codex" or match is None or match[1] != revision:
            print(f"Preserving unrecognized directory: {entry}")
            continue
    elif not stat.S_ISREG(info.st_mode):
        raise SystemExit(f"Expected a regular archive or checksum: {entry}")
    groups.setdefault(revision, []).append((entry, info))
ordered = sorted(groups, key=lambda revision: (-max(info.st_mtime_ns for _, info in groups[revision]), revision))
retained = set(ordered[:keep])
print("Retaining revisions: " + (", ".join(ordered[:keep]) or "(none)"))
candidates = [item for revision in ordered if revision not in retained for item in groups[revision]]
candidates.extend(debug_candidates)
# Revalidate the whole selected set before the first removal.
for entry, info in candidates:
    current = entry.lstat()
    if (current.st_dev, current.st_ino, current.st_mode, current.st_mtime_ns) != (info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns):
        raise SystemExit(f"Artifact changed during inspection: {entry}")
for entry, info in candidates:
    print(f"{'Removing' if apply else 'Would remove'}: {entry}", flush=True)
    if apply:
        if stat.S_ISDIR(info.st_mode):
            shutil.rmtree(entry)
        else:
            entry.unlink()
print(f"{'Removed' if apply else 'Previewed'} {len(candidates)} artifact(s).")
PY
