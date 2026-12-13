#!/usr/bin/env bash
set -euo pipefail

function printhelp() {
    local exit_status="${1}"
    cat <<EOF
Usage: bash ${0} [-w | --write] {just | cargo} [ARGS...]

  -w, --write   Mount the checkout writable (for commands such as cargo fmt).
  -h, --help    Show this help.

Uses dev.Dockerfile and the existing Cargo and build caches. The checkout is
mounted read-only by default. Arguments after just or cargo go to that tool.
Run one validation at a time when using the shared caches.

Examples:
  bash ${0} just test --locked -p codex-core
  bash ${0} cargo fmt -- --config imports_granularity=Item --check
  bash ${0} --write cargo fmt -- --config imports_granularity=Item
  bash ${0} cargo clippy --locked -p codex-core --tests

See dev.Dockerfile for the runtime fixture build needed by app-server tests.
EOF
    exit "${exit_status}"
}

function invalidargument() {
    local argument="${1}"
    printf 'Error: Unexpected argument "%s".\n' "${argument}" >&2
    printhelp 1
}

SOURCE_MODE="readonly"
case "${1-}" in
    -h|--help)
        [[ "$#" == 1 ]] || invalidargument "${2}"
        printhelp 0
        ;;
    -w|--write)
        SOURCE_MODE=""
        shift
        ;;
esac

case "${1-}" in
    just|cargo) ENTRYPOINT="${1}"; shift ;;
    *) invalidargument "${1-}" ;;
esac

ROOT="$(cd -- "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")/.." && pwd -P)"
source "${ROOT}/scripts/dev-docker.sh"
check_dev_docker_paths "${ROOT}"
prepare_dev_docker "${ROOT}" "${SOURCE_MODE}"
exec "${DEV_DOCKER_RUN[@]}" --entrypoint "${ENTRYPOINT}" "${DEV_DOCKER_IMAGE}" "$@"
