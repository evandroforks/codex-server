#!/usr/bin/env python3
"""Exercise the maintenance scripts; Docker and the daemon are external boundaries."""

import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
SCRIPT_NAMES = ("update-codex.sh", "clean-codex-builds.sh", "validate-codex.sh")
CODEX = b'''#!/usr/bin/env python3
import json, os, pathlib, stat, sys
if sys.argv[1:] == ["--version"]:
    print("codex-cli 1.2.3")
else:
    package = pathlib.Path(__file__).resolve().parents[1]
    with open(os.environ["DAEMON_EVENTS"], "a") as log:
        log.write(json.dumps({"args": sys.argv[1:], "home": os.environ.get("CODEX_HOME"),
            "package": str(package), "mode": stat.S_IMODE(pathlib.Path(__file__).stat().st_mode),
            "resource": (package / "codex-resources/bwrap").read_text()}) + "\\n")
    print('{"status":"updated"}')
    sys.exit(int(os.environ.get("DAEMON_EXIT", "0")))
'''

# Only replace the Docker boundary. Run the actual script's smoke command with
# ordinary Bash/sha256sum and observe its published files independently.
DOCKER = r'''#!/usr/bin/env python3
import hashlib, json, os, pathlib, subprocess, sys, tarfile
args = sys.argv[1:]
with open(os.environ["DOCKER_EVENTS"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args[0] == "build":
    sys.exit(0)
image = args.index("codex-server-dev:local")
command = args[image + 1:]
mounts = {}
for i, arg in enumerate(args):
    if arg == "--mount":
        fields = dict(field.split("=", 1) for field in args[i + 1].split(",") if "=" in field)
        mounts[fields["dst"]] = pathlib.Path(fields["src"])
def host(path):
    prefix = "/opt/target"
    assert path.startswith(prefix + "/")
    return mounts[prefix] / path[len(prefix) + 1:]
if command[0] == "-":
    sys.stdin.read()
    print(os.environ.get("FAKE_TARGET", "x86_64-unknown-linux-gnu"))
    print("1.2.3-fork.r" + command[1])
elif command[0] == "build":
    assert not list(mounts["/opt/target"].glob("package-*"))
    assert not list(mounts["/opt/target"].glob("codex-*.tar.gz*"))
    if os.environ.get("DOCKER_FAIL") == "cargo":
        sys.exit(17)
elif command[0] == "/workspace/scripts/build_codex_package.py":
    assert not list(mounts["/opt/target"].glob("package-*"))
    assert not list(mounts["/opt/target"].glob("codex-*.tar.gz*"))
    package = host(command[command.index("--package-dir") + 1])
    package.mkdir(parents=True)
    (package / "partial").write_text("created before assembly finished")
    if os.environ.get("DOCKER_FAIL") == "assembly":
        sys.exit(23)
    (package / "bin").mkdir()
    codex = package / "bin/codex"
    codex.write_text('#!/bin/sh\nprintf "codex-cli 1.2.3\\n"\n')
    codex.chmod(0o755)
    archive = host(command[command.index("--archive-output") + 1])
    with tarfile.open(archive, "w:gz") as output:
        output.add(package / "bin", arcname="bin")
elif command[0] == "-c":
    assert not list(mounts["/opt/target"].glob("package-*"))
    assert not list(mounts["/opt/target"].glob("codex-*.tar.gz*"))
    if os.environ.get("DOCKER_FAIL") == "smoke":
        sys.exit(29)
    directory = host(args[args.index("--workdir") + 1])
    if os.environ.get("CHANGE_CHECKOUT"):
        (mounts["/workspace"] / "codex-rs/Cargo.toml").write_text("changed during build")
    subprocess.run(["bash", *command], cwd=directory, check=True)
elif command[0] in ("test", "fmt"):
    sys.exit(int(os.environ.get("VALIDATION_EXIT", "0")))
else:
    raise RuntimeError(command)
'''


class ForkMaintenanceTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "checkout with spaces"
        (self.root / "scripts").mkdir(parents=True)
        for name in SCRIPT_NAMES:
            shutil.copyfile(REPO / "scripts" / name, self.root / "scripts" / name)
        self.build = self.root / "codex-rs/target/dev-build"
        self.runtime = self.base / "runtime"
        self.runtime.mkdir()
        self.daemon_events = self.base / "daemon.jsonl"
        self.docker_events = self.base / "docker.jsonl"
        self.environment = {
            **os.environ,
            "TMPDIR": str(self.runtime),
            "CODEX_HOME": str(self.base / "existing codex home"),
            "DAEMON_EVENTS": str(self.daemon_events),
            "DOCKER_EVENTS": str(self.docker_events),
        }

    def run_script(self, name, *args, **environment):
        return subprocess.run(
            ["bash", str(self.root / "scripts" / name), *args],
            cwd=self.base,
            env={**self.environment, **environment},
            text=True,
            capture_output=True,
        )

    def snapshot(self):
        return {
            str(path.relative_to(self.root)): (
                path.lstat().st_mtime_ns,
                os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else None,
            )
            for path in self.root.rglob("*")
        }

    def make_archive(self, extra=None, missing=None, target=None):
        archive = self.base / "trusted package.tar.gz"
        manifest = {
            "layoutVersion": 1,
            "version": "1.2.3-fork.rabcdef123456",
            "variant": "codex",
            "entrypoint": "bin/codex",
            "execServer": "bin/codex-exec-server",
            "resourcesDir": "codex-resources",
            "pathDir": "codex-path",
            "target": target or f"{platform.machine()}-unknown-linux-gnu",
        }
        files = {"bin/codex": CODEX, "bin/codex-code-mode-host": b"host",
                 "bin/codex-exec-server": b"exec", "codex-path/rg": b"rg",
                 "codex-resources/bwrap": b"resource",
                 "codex-package.json": json.dumps(manifest).encode()}
        with tarfile.open(archive, "w:gz") as output:
            for name, data in files.items():
                if name == missing:
                    continue
                member = tarfile.TarInfo(name)
                member.size = len(data)
                member.mode = 0o6755  # Special bits must never reach execution.
                output.addfile(member, io.BytesIO(data))
            if extra is not None:
                output.addfile(extra, io.BytesIO(b""))
        self.checksum(archive)
        return archive

    def checksum(self, archive):
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        Path(str(archive) + ".sha256").write_text(f"{digest}  {archive.name}\n")

    def make_revision(self, letter, age):
        revision = letter * 12
        package = self.build / f"package-{revision}"
        package.mkdir(parents=True)
        (package / "codex-package.json").write_text(json.dumps({
            "variant": "codex", "version": f"1.2.3-fork.r{revision}"}))
        (package / "binary").write_text(letter)
        archive = self.build / f"codex-1.2.3-fork.r{revision}-x86_64-unknown-linux-gnu.tar.gz"
        archive.write_text(letter)
        checksum = Path(str(archive) + ".sha256")
        checksum.write_text(letter)
        for path in (package, archive, checksum):
            os.utime(path, ns=(age, age))
        return package, archive, checksum

    def prepare_docker(self):
        shutil.copyfile(REPO / "scripts/dev-docker.sh", self.root / "scripts/dev-docker.sh")
        for name in ("dev.Dockerfile", "dev.Dockerfile.dockerignore"):
            shutil.copyfile(REPO / name, self.root / name)
        fake_bin = self.base / "fake-bin"
        fake_bin.mkdir()
        docker = fake_bin / "docker"
        docker.write_text(DOCKER)
        docker.chmod(0o755)
        self.environment["PATH"] = str(fake_bin) + os.pathsep + os.environ["PATH"]

    def prepare_build(self):
        self.prepare_docker()
        (self.root / "codex-rs").mkdir(exist_ok=True)
        (self.root / "codex-rs/Cargo.toml").write_text('[workspace.package]\nversion = "1.2.3"\n')
        (self.root / ".gitignore").write_text("codex-rs/target/\n")
        subprocess.run(["git", "init", "--quiet", str(self.root)], check=True, capture_output=True)
        for key, value in (("user.name", "Fixture"), ("user.email", "fixture@example.invalid"),
                           ("commit.gpgsign", "false"), ("core.hooksPath", "/dev/null")):
            subprocess.run(["git", "-C", str(self.root), "config", key, value], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "--quiet", "-m", "Fixture"], check=True)
        return subprocess.check_output(["git", "-C", str(self.root), "rev-parse", "--short=12", "HEAD"], text=True).strip()

    def events(self, path):
        return [json.loads(line) for line in path.read_text().splitlines()]

    def intercept_publication(self):
        move = self.base / "fake-bin/mv"
        real_move = shutil.which("mv")
        move.write_text('#!/usr/bin/env python3\nimport os, pathlib, signal, sys\n'
                        'destination = pathlib.Path(sys.argv[-1])\n'
                        'suffix = os.environ.get("MV_SUFFIX", "not-a-published-file")\n'
                        'if str(destination).endswith(suffix):\n'
                        '    if os.environ.get("MV_COLLISION"):\n'
                        '        if suffix.startswith("package-"):\n'
                        '            destination.mkdir()\n'
                        '            (destination / "external").write_text("foreign content")\n'
                        '        else:\n'
                        '            destination.write_text("foreign content")\n'
                        '    elif os.environ.get("MV_SIGNAL"):\n'
                        f'        import subprocess\n        subprocess.run([{real_move!r}, *sys.argv[1:]], check=True)\n'
                        '        os.kill(os.getppid(), signal.SIGTERM)\n'
                        '        sys.exit(0)\n'
                        '    else:\n        sys.exit(47)\n'
                        f'os.execv({real_move!r}, [{real_move!r}, *sys.argv[1:]])\n')
        move.chmod(0o755)

    def test_help_and_invalid_arguments_leave_files_unchanged(self):
        before = self.snapshot()
        for name in SCRIPT_NAMES:
            with self.subTest(script=name):
                self.assertEqual(self.run_script(name, "--help").returncode, 0)
                self.assertNotEqual(self.run_script(name, "--unknown").returncode, 0)
        for args in (("--keep", "0"), ("--keep", "-1"), ("--keep", "bad"),
                     ("--keep",), ("--apply", "unexpected"),
                     ("--debug", "unexpected"), ("-d", "unexpected")):
            self.assertNotEqual(self.run_script("clean-codex-builds.sh", *args).returncode, 0)
        for args in (("--install",), ("--build", "unexpected"), ("--build", "--install", "file")):
            self.assertNotEqual(self.run_script("update-codex.sh", *args).returncode, 0)
        for args in ((), ("--write",), ("--help", "unexpected")):
            self.assertNotEqual(self.run_script("validate-codex.sh", *args).returncode, 0)
        self.assertEqual(self.snapshot(), before)

    def test_install_is_standalone_preserves_home_and_strips_special_bits(self):
        archive = self.make_archive()
        result = self.run_script("update-codex.sh", "--install", str(archive))
        self.assertEqual(result.returncode, 0, result.stderr)
        event, = self.events(self.daemon_events)
        self.assertEqual(event["args"], ["app-server", "daemon", "update", "--from-cli", "--yes"])
        self.assertEqual(event["home"], self.environment["CODEX_HOME"])
        self.assertEqual(event["mode"], 0o755)
        self.assertEqual(event["resource"], "resource")
        self.assertFalse(Path(event["package"]).exists())
        self.assertEqual(list(self.runtime.iterdir()), [])
        self.assertIn('"status":"updated"', result.stdout)

    def test_corrupted_archive_never_calls_daemon(self):
        archive = self.make_archive()
        with archive.open("ab") as output:
            output.write(b"corruption")
        result = self.run_script("update-codex.sh", "--install", str(archive))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256 mismatch", result.stderr)
        self.assertFalse(self.daemon_events.exists())
        self.assertEqual(list(self.runtime.iterdir()), [])

    def test_invalid_checksum_entries_never_call_daemon(self):
        archive = self.make_archive()
        checksum = Path(str(archive) + ".sha256")
        for content in ("broken", "0" * 64 + "  other-file\n", checksum.read_text() * 2):
            with self.subTest(content=content):
                checksum.write_text(content)
                self.assertNotEqual(self.run_script("update-codex.sh", "--install", str(archive)).returncode, 0)
                self.assertFalse(self.daemon_events.exists())
                self.assertEqual(list(self.runtime.iterdir()), [])

    def test_archive_links_traversal_and_duplicate_paths_are_rejected(self):
        outside = self.base / "escaped"
        for kind in ("parent", "absolute", "symlink", "hardlink", "fifo", "duplicate"):
            with self.subTest(kind=kind):
                member = tarfile.TarInfo({"parent": "../escaped", "absolute": str(outside),
                                         "duplicate": "bin/codex"}.get(kind, "extra"))
                if kind in ("symlink", "hardlink", "fifo"):
                    member.type = {"symlink": tarfile.SYMTYPE, "hardlink": tarfile.LNKTYPE,
                                   "fifo": tarfile.FIFOTYPE}[kind]
                    member.linkname = str(outside)
                archive = self.make_archive(extra=member)
                result = self.run_script("update-codex.sh", "--install", str(archive))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Unsafe or duplicate", result.stderr)
                self.assertFalse(self.daemon_events.exists())
                self.assertFalse(outside.exists())
                self.assertEqual(list(self.runtime.iterdir()), [])

    def test_wrong_target_and_incomplete_package_never_call_daemon(self):
        for options in ({"target": "unsupported-unknown-linux-gnu"}, {"missing": "codex-resources/bwrap"}):
            archive = self.make_archive(**options)
            result = self.run_script("update-codex.sh", "--install", str(archive))
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.daemon_events.exists())
            self.assertEqual(list(self.runtime.iterdir()), [])

    def test_daemon_failure_is_propagated_and_stage_removed(self):
        archive = self.make_archive()
        result = self.run_script("update-codex.sh", "--install", str(archive), DAEMON_EXIT="37")
        self.assertEqual(result.returncode, 37, result.stderr)
        self.assertEqual(len(self.events(self.daemon_events)), 1)
        self.assertEqual(list(self.runtime.iterdir()), [])

    def test_cleanup_without_build_directory_is_a_read_only_noop(self):
        before = self.snapshot()
        for args in ((), ("--debug",), ("--debug", "--apply")):
            with self.subTest(args=args):
                result = self.run_script("clean-codex-builds.sh", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_cleanup_preview_and_apply_preserve_two_revisions_and_caches(self):
        old = self.make_revision("a", 10)
        retained = self.make_revision("b", 20) + self.make_revision("c", 30)
        for directory in ("debug", "release", "x86_64-unknown-linux-gnu", "tmp"):
            (self.build / directory).mkdir()
            (self.build / directory / "cached").write_text("cache")
        unknown = self.build / "keep-me.txt"
        unknown.write_text("user file")
        cargo = self.build.parent / "dev-cargo"
        cargo.mkdir()
        (cargo / "cached").write_text("registry")
        before = self.snapshot()
        preview = self.run_script("clean-codex-builds.sh")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Previewed 3 artifact(s)", preview.stdout)
        result = self.run_script("clean-codex-builds.sh", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in old:
            self.assertFalse(path.exists(), path)
        after = self.snapshot()
        removed = {str(path.relative_to(self.root)) for path in old}
        for name, state in before.items():
            if any(name == prefix or name.startswith(prefix + "/") for prefix in removed):
                continue
            # Parent directory mtime changes when its children are removed.
            if name == "codex-rs/target/dev-build":
                continue
            self.assertEqual(after[name], state, name)
        for path in retained:
            self.assertTrue(path.exists(), path)

    def test_debug_cleanup_preview_and_apply_preserve_release_and_latest_package(self):
        old = self.make_revision("a", 10)
        retained = self.make_revision("b", 20)
        debug = self.build / "debug"
        (debug / "incremental").mkdir(parents=True)
        (debug / "incremental/cached").write_text("incremental cache")
        for directory in ("release", "x86_64-unknown-linux-gnu/release", "tmp"):
            path = self.build / directory
            path.mkdir(parents=True)
            (path / "cached").write_text("release cache")
        cargo = self.build.parent / "dev-cargo"
        cargo.mkdir()
        (cargo / "cached").write_text("registry cache")
        (self.build / "keep-me.txt").write_text("user file")
        before = self.snapshot()

        preview = self.run_script("clean-codex-builds.sh", "--debug", "--keep", "1")

        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertIn(f"Would remove: {debug}", preview.stdout)
        self.assertIn("Previewed 4 artifact(s)", preview.stdout)
        self.assertEqual(self.snapshot(), before)

        result = self.run_script("clean-codex-builds.sh", "--debug", "--apply", "--keep", "1")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Removed 4 artifact(s)", result.stdout)
        for path in (*old, debug):
            self.assertFalse(path.exists(), path)
        after = self.snapshot()
        removed = {str(path.relative_to(self.root)) for path in (*old, debug)}
        for name, state in before.items():
            if any(name == prefix or name.startswith(prefix + "/") for prefix in removed):
                continue
            if name == "codex-rs/target/dev-build":
                continue
            self.assertEqual(after[name], state, name)
        for path in retained:
            self.assertTrue(path.exists(), path)

    def test_debug_cleanup_without_debug_directory_is_a_read_only_noop(self):
        self.make_revision("a", 10)
        before = self.snapshot()

        result = self.run_script("clean-codex-builds.sh", "--debug", "--apply")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Removed 0 artifact(s)", result.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_debug_path_is_rejected_before_any_deletion(self):
        self.make_revision("a", 10)
        self.make_revision("b", 20)
        external = self.base / "external"
        external.mkdir()
        (external / "keep").write_text("outside")
        debug = self.build / "debug"
        for kind in ("file", "symlink", "dangling-symlink"):
            with self.subTest(kind=kind):
                if kind == "file":
                    debug.write_text("user file")
                else:
                    destination = external if kind == "symlink" else external / "missing"
                    debug.symlink_to(destination, target_is_directory=True)
                before = self.snapshot()
                try:
                    for options in (("--debug", "--apply"), ("--debug",)):
                        result = self.run_script("clean-codex-builds.sh", *options, "--keep", "1")
                        self.assertEqual(self.snapshot(), before)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(f"debug directory: {debug}", result.stderr)
                        self.assertEqual((external / "keep").read_text(), "outside")
                finally:
                    debug.unlink(missing_ok=True)

    def test_debug_cleanup_does_not_follow_interior_symlinks(self):
        self.make_revision("a", 10)
        debug = self.build / "debug"
        debug.mkdir()
        external = self.base / "external"
        external.mkdir()
        (external / "keep").write_text("outside")
        (debug / "link").symlink_to(external, target_is_directory=True)

        result = self.run_script("clean-codex-builds.sh", "-d", "-a")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(debug.exists())
        self.assertEqual((external / "keep").read_text(), "outside")

    def test_retention_ties_are_deterministic_and_keep_is_configurable(self):
        first = self.make_revision("a", 10)
        second = self.make_revision("b", 10)
        result = self.run_script("clean-codex-builds.sh", "-a", "-k", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(all(path.exists() for path in first))
        self.assertTrue(all(not path.exists() for path in second))

    def test_unrecognized_package_directory_is_preserved(self):
        self.make_revision("a", 10)
        self.make_revision("b", 20)
        unknown = self.build / ("package-" + "c" * 12)
        unknown.mkdir()
        (unknown / "codex-package.json").write_text('{"variant":"other"}')
        result = self.run_script("clean-codex-builds.sh", "--apply", "--keep", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(unknown.is_dir())
        self.assertEqual((unknown / "codex-package.json").read_text(), '{"variant":"other"}')

    def test_symlinked_artifact_or_build_root_is_rejected_without_deletion(self):
        self.make_revision("a", 10)
        self.make_revision("b", 20)
        external = self.base / "external"
        external.mkdir()
        (external / "keep").write_text("outside")
        link = self.build / ("package-" + "c" * 12)
        link.symlink_to(external, target_is_directory=True)
        before = self.snapshot()
        result = self.run_script("clean-codex-builds.sh", "--apply", "--keep", "1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlinked artifact", result.stderr)
        self.assertEqual(self.snapshot(), before)
        link.unlink()
        shutil.rmtree(self.build)
        self.build.symlink_to(external, target_is_directory=True)
        result = self.run_script("clean-codex-builds.sh", "--apply")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Symlinked build path", result.stderr)
        self.assertEqual((external / "keep").read_text(), "outside")

    def test_removing_package_does_not_follow_interior_symlinks(self):
        old = self.make_revision("a", 10)
        self.make_revision("b", 20)
        self.make_revision("c", 30)
        external = self.base / "external"
        external.mkdir()
        (external / "keep").write_text("outside")
        (old[0] / "link").symlink_to(external, target_is_directory=True)
        os.utime(old[0], ns=(10, 10))
        result = self.run_script("clean-codex-builds.sh", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(old[0].exists())
        self.assertEqual((external / "keep").read_text(), "outside")

    def test_shared_lock_blocks_build_and_cleanup_before_external_effects(self):
        self.prepare_build()
        self.make_revision("a", 10)
        self.make_revision("b", 20)
        (self.build / "debug").mkdir()
        (self.build / "debug/cached").write_text("debug cache")
        descriptor = os.open(self.build.parent, os.O_RDONLY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            before = self.snapshot()
            for name, args in (("clean-codex-builds.sh", ("--apply", "--keep", "1")),
                               ("clean-codex-builds.sh", ("--debug", "--apply", "--keep", "1")),
                               ("update-codex.sh", ("--build",))):
                result = self.run_script(name, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("holds the build lock", result.stderr)
            self.assertEqual(self.snapshot(), before)
            self.assertFalse(self.docker_events.exists())
        finally:
            os.close(descriptor)

    def test_build_uses_existing_docker_contract_and_publishes_verified_package(self):
        revision = self.prepare_build()
        result = self.run_script("update-codex.sh", "--build")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.events(self.docker_events)
        self.assertEqual(len(calls), 5)
        self.assertEqual(calls[0][0], "build")
        commands = [call[call.index("codex-server-dev:local") + 1:] for call in calls[1:]]
        self.assertEqual(commands[0], ["-", revision])
        self.assertEqual(commands[1], ["build", "--locked", "--release", "--target", "x86_64-unknown-linux-gnu",
                                      "--bin", "codex", "--bin", "codex-code-mode-host",
                                      "--bin", "codex-exec-server", "--bin", "bwrap"])
        self.assertEqual(commands[2][0], "/workspace/scripts/build_codex_package.py")
        self.assertIn("--strip", commands[2])
        self.assertEqual(commands[3][0], "-c")
        for call in calls[1:]:
            self.assertIn(f"type=bind,src={self.root},dst=/workspace,readonly", call)
            self.assertIn(f"type=bind,src={self.build},dst=/opt/target", call)
            self.assertIn("CARGO_PROFILE_DEV_DEBUG=0", call)
            self.assertIn("CARGO_PROFILE_TEST_DEBUG=0", call)
            self.assertIn("CARGO_INCREMENTAL=0", call)
        archive = self.build / f"codex-1.2.3-fork.r{revision}-x86_64-unknown-linux-gnu.tar.gz"
        self.assertTrue((self.build / f"package-{revision}/bin/codex").is_file())
        self.assertEqual(Path(str(archive) + ".sha256").read_text(),
                         f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
        self.assertEqual(list(self.build.glob(".codex-package.*")), [])
        before = self.snapshot()
        again = self.run_script("update-codex.sh", "--build")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("Output already exists", again.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_validation_forwards_arguments_and_controls_source_mount(self):
        self.prepare_docker()
        cases = (
            ((), "just", ("test", "--locked", "-E", "test(=test name)"), ",readonly", 0),
            (("--write",), "cargo", ("fmt", "--", "--config", "imports_granularity=Item"), "", 37),
        )
        for options, tool, args, source_mode, exit_code in cases:
            with self.subTest(tool=tool):
                result = self.run_script("validate-codex.sh", *options, tool, *args,
                                         VALIDATION_EXIT=str(exit_code))
                self.assertEqual(result.returncode, exit_code, result.stderr)
                build, run = self.events(self.docker_events)
                self.docker_events.unlink()
                self.assertEqual(build, ["build", "-f", str(self.root / "dev.Dockerfile"),
                                         "-t", "codex-server-dev:local", "--build-arg",
                                         f"USER_UID={os.getuid()}", "--build-arg",
                                         f"USER_GID={os.getgid()}", str(self.root)])
                self.assertEqual(run, ["run", "--rm", "--init",
                                       "--mount", f"type=bind,src={self.root},dst=/workspace{source_mode}",
                                       "--mount", f"type=bind,src={self.build.parent},dst=/workspace/codex-rs/target",
                                       "--mount", f"type=bind,src={self.build.parent / 'dev-cargo'},dst=/opt/cargo",
                                       "--mount", f"type=bind,src={self.build},dst=/opt/target",
                                       "-e", "CARGO_PROFILE_DEV_DEBUG=0", "-e", "CARGO_PROFILE_TEST_DEBUG=0",
                                       "-e", "CARGO_INCREMENTAL=0",
                                       "--entrypoint", tool, "codex-server-dev:local", *args])

    def test_validation_rejects_symlinked_cache_before_calling_docker(self):
        self.prepare_docker()
        self.build.parent.mkdir(parents=True)
        self.build.symlink_to(self.root, target_is_directory=True)

        result = self.run_script("validate-codex.sh", "cargo", "fmt", "--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn(f"Symlinked build path: {self.build}", result.stderr)
        self.assertFalse(self.docker_events.exists())
        self.assertFalse((self.build.parent / "dev-cargo").exists())

    def test_failed_build_never_publishes_and_same_revision_can_be_retried(self):
        revision = self.prepare_build()
        for stage, status in (("cargo", 17), ("assembly", 23), ("smoke", 29)):
            with self.subTest(stage=stage):
                result = self.run_script("update-codex.sh", "--build", DOCKER_FAIL=stage)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual(list(self.build.iterdir()), [])
        retry = self.run_script("update-codex.sh", "--build")
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertTrue((self.build / f"package-{revision}").is_dir())

    def test_checkout_changes_prevent_publication(self):
        self.prepare_build()
        result = self.run_script("update-codex.sh", "--build", CHANGE_CHECKOUT="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Checkout changed during", result.stderr)
        self.assertEqual(list(self.build.iterdir()), [])
        self.docker_events.unlink()
        result = self.run_script("update-codex.sh", "--build")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("preserve local changes", result.stderr)
        self.assertFalse(self.docker_events.exists())

    def test_git_status_failure_prevents_docker_operations(self):
        self.prepare_build()
        git = self.base / "fake-bin/git"
        real_git = shutil.which("git")
        git.write_text('#!/usr/bin/env python3\nimport os, sys\n'
                       'if "status" in sys.argv:\n    sys.exit(55)\n'
                       f'os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n')
        git.chmod(0o755)
        result = self.run_script("update-codex.sh", "--build")
        self.assertEqual(result.returncode, 55)
        self.assertFalse(self.docker_events.exists())

    def test_failed_publication_rolls_back_and_same_revision_can_be_retried(self):
        revision = self.prepare_build()
        self.intercept_publication()
        for suffix in (".tar.gz", ".sha256"):
            with self.subTest(suffix=suffix):
                result = self.run_script("update-codex.sh", "--build", MV_SUFFIX=suffix)
                self.assertEqual(result.returncode, 47, result.stderr)
                self.assertEqual(list(self.build.iterdir()), [])
        retry = self.run_script("update-codex.sh", "--build")
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertTrue((self.build / f"package-{revision}").is_dir())

    def test_publication_collision_does_not_overwrite_or_nest_in_foreign_output(self):
        revision = self.prepare_build()
        self.intercept_publication()
        result = self.run_script("update-codex.sh", "--build", MV_SUFFIX=f"package-{revision}", MV_COLLISION="1")
        self.assertNotEqual(result.returncode, 0)
        foreign = self.build / f"package-{revision}"
        self.assertEqual(list(foreign.iterdir()), [foreign / "external"])
        self.assertEqual((foreign / "external").read_text(), "foreign content")
        shutil.rmtree(foreign)
        result = self.run_script("update-codex.sh", "--build", MV_SUFFIX=".tar.gz", MV_COLLISION="1")
        self.assertNotEqual(result.returncode, 0)
        files = list(self.build.iterdir())
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].name.endswith(".tar.gz"))
        self.assertEqual(files[0].read_text(), "foreign content")

    def test_interrupt_after_rename_rolls_back_except_for_committed_group(self):
        revision = self.prepare_build()
        self.intercept_publication()
        result = self.run_script("update-codex.sh", "--build", MV_SUFFIX=".tar.gz", MV_SIGNAL="1")
        self.assertEqual(result.returncode, 143, result.stderr)
        self.assertEqual(list(self.build.iterdir()), [])
        result = self.run_script("update-codex.sh", "--build", MV_SUFFIX=".sha256", MV_SIGNAL="1")
        self.assertEqual(result.returncode, 143, result.stderr)
        self.assertTrue((self.build / f"package-{revision}/bin/codex").is_file())
        archive = self.build / f"codex-1.2.3-fork.r{revision}-x86_64-unknown-linux-gnu.tar.gz"
        self.assertEqual(Path(str(archive) + ".sha256").read_text(),
                         f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
        self.assertEqual(list(self.build.glob(".codex-package.*")), [])


if __name__ == "__main__":
    unittest.main()
