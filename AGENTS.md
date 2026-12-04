# Fork workflow

This checkout maintains the `evandroforks/codex-server` fork of `openai/codex`.
`origin` is the downstream fork (`https://github.com/evandroforks/codex-server.git`);
`upstream` is the source repository (`https://github.com/openai/codex.git`).
References to downstream main mean `origin/main` in this checkout.

## Local development and validation

Use the existing [dev.Dockerfile](dev.Dockerfile) for Rust builds, tests, formatting,
and Clippy. Missing host Rust, Cargo, just, or nextest is expected; inspect and reuse
this container workflow before proposing host installation. The image includes the
project toolchain, just, nextest, and checksum-verified V8 artifacts. Keep toolchain
and artifact details authoritative in the Dockerfile and repository manifests.

Run from the repository root. Reuse the existing writable Cargo and build caches;
mount source read-only for builds and tests, with a separate writable target mount
for nextest reports. Build the image with the host user's UID/GID when needed for
cache ownership. Keep the zero-debug profile overrides below to reuse the existing
build cache. Do not run concurrent disk-intensive builds or test commands.

```bash
#!/usr/bin/env bash
set -euo pipefail
mkdir -p codex-rs/target/dev-cargo codex-rs/target/dev-build
docker build -f dev.Dockerfile -t codex-server-dev:local \
  --build-arg USER_UID="$(id -u)" --build-arg USER_GID="$(id -g)" .
docker run --rm --init \
  --mount "type=bind,src=$PWD,dst=/workspace,readonly" \
  --mount "type=bind,src=$PWD/codex-rs/target,dst=/workspace/codex-rs/target" \
  --mount "type=bind,src=$PWD/codex-rs/target/dev-cargo,dst=/opt/cargo" \
  --mount "type=bind,src=$PWD/codex-rs/target/dev-build,dst=/opt/target" \
  -e CARGO_PROFILE_DEV_DEBUG=0 -e CARGO_PROFILE_TEST_DEBUG=0 \
  --entrypoint just codex-server-dev:local test --locked -p codex-core
```

Select the affected package and test filters rather than using the image's default
app-server test command for every change. The [justfile](justfile) defines local
test entry points. Build runtime fixture binaries as described in `dev.Dockerfile`
when the selected integration tests require them. For formatting checks, override
with `--entrypoint cargo` and arguments `fmt -- --config imports_granularity=Item --check`.
Formatting that writes source needs a writable source mount for that invocation.
Clippy runs with `--entrypoint cargo` and `clippy --locked -p <package> --tests`.
Report actual test results and any unavailable checks; a build alone does not prove tests passed.

## Building, installing, and cleaning fork packages

- From a clean checkout with Git, Docker, and `flock`, run
  `bash scripts/update-codex.sh --build`. This is the default mode of
  [update-codex.sh](scripts/update-codex.sh). It uses `dev.Dockerfile` and the existing caches to
  build for the native Linux GNU target. Look in `codex-rs/target/dev-build` for the package
  directory, revision-labelled `.tar.gz` archive, and adjacent `.tar.gz.sha256` checksum.
- To update an existing daemon, copy `update-codex.sh`, the trusted archive, and its checksum to
  the Linux server. Keep the archive and checksum together under their original names. With
  Bash and Python 3 available, run `bash update-codex.sh --install "$archive"` as the daemon's
  user with its `CODEX_HOME`, where `archive` is the path to the copied `.tar.gz`. The script
  verifies the checksum and package target, pins the package, and restarts a running daemon.
- On Linux with Python 3 and `flock`, run `bash scripts/clean-codex-builds.sh` to preview cleanup.
  By default, [clean-codex-builds.sh](scripts/clean-codex-builds.sh) keeps the two most recent
  revisions by artifact modification time. Use `--keep COUNT` to change retention. Review the
  preview and stop other build tools before repeating the command with `--apply`. Cleanup removes
  only recognized package directories, archives, and checksums under `codex-rs/target/dev-build`
  and preserves Cargo caches, compiled targets, and daemon installations.

## Delivering fork changes

Preserve existing work. When a commit and push are explicitly requested for this
fork, use local `main` and publish to `origin/main` as requested. Check the current
branch, index, working tree, remote URLs, authenticated account, and destination
before delivery. Do not use `codex/` branch names. Repository instructions do not
supply standing authorization for commits, pushes, merges, or server deployment.

## Updating from upstream

When an upstream update is requested, preserve this integration direction:

1. Inspect local changes and remote branch state. Start only with preserved work
   and a suitable clean checkout; do not stash, reset, or discard changes implicitly.
2. Fetch `upstream/main` and the downstream `origin/main`. Reconcile any downstream
   divergence before choosing the local fork tip to integrate.
3. Start the integration checkout at the fetched `upstream/main` commit, then merge
   the fork's local `main` into that checkout. The upstream commit is the starting
   point; do not reverse the merge direction or rebase the fork's history.
4. Resolve conflicts while retaining intended fork behavior, then validate using
   the Docker environment above. Preserve any failed integration for diagnosis.
5. Publish the validated integration commit to downstream `origin/main` with an
   ordinary push. Never push fork integration changes to `upstream` or force-push.
6. Return local `main` to the validated integration commit using a fast-forward
   where possible, and verify its tracking relationship with `origin/main`.

Adding the upstream remote or documenting this procedure does not itself request
an upstream merge. Keep upstream synchronization separate from a scoped bug fix
unless the user explicitly requests both.
