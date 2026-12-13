#!/usr/bin/env bash
set -euo pipefail

DEV_DOCKER_IMAGE="codex-server-dev:local"

function check_dev_docker_paths() {
    local root="${1}" target_dir path
    target_dir="${root}/codex-rs/target"
    for path in "${root}/codex-rs" "${target_dir}" "${target_dir}/dev-cargo" "${target_dir}/dev-build"; do
        if [[ -L "${path}" ]]; then
            printf 'Error: Symlinked build path: %s\n' "${path}" >&2
            return 1
        fi
    done
}

function prepare_dev_docker() {
    local root="${1}" source_mode="${2}" target_dir
    target_dir="${root}/codex-rs/target"
    mkdir -p -- "${target_dir}/dev-cargo" "${target_dir}/dev-build"
    docker build -f "${root}/dev.Dockerfile" -t "${DEV_DOCKER_IMAGE}" \
        --build-arg "USER_UID=$(id -u)" --build-arg "USER_GID=$(id -g)" "${root}"

    DEV_DOCKER_RUN=(docker run --rm --init
        --mount "type=bind,src=${root},dst=/workspace${source_mode:+,${source_mode}}"
        --mount "type=bind,src=${target_dir},dst=/workspace/codex-rs/target"
        --mount "type=bind,src=${target_dir}/dev-cargo,dst=/opt/cargo"
        --mount "type=bind,src=${target_dir}/dev-build,dst=/opt/target"
        -e CARGO_PROFILE_DEV_DEBUG=0 -e CARGO_PROFILE_TEST_DEBUG=0
        -e CARGO_INCREMENTAL=0)
}
