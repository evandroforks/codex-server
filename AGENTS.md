# Fork workflow

This checkout maintains the `evandroforks/codex-server` fork of `openai/codex`.
`origin` is the downstream fork (`https://github.com/evandroforks/codex-server.git`);
`upstream` is the source repository (`https://github.com/openai/codex.git`).
References to downstream main mean `origin/main` in this checkout.

## Local development and validation

From the repository root, run [validate-codex.sh](scripts/validate-codex.sh) with the affected
package and test filters.

```bash
bash scripts/validate-codex.sh just test --locked -p codex-core
bash scripts/validate-codex.sh cargo fmt -- --config imports_granularity=Item --check
bash scripts/validate-codex.sh --write cargo fmt -- --config imports_granularity=Item
bash scripts/validate-codex.sh cargo clippy --locked -p codex-core --tests
bash scripts/validate-codex.sh --help
```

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
