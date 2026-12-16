#!/usr/bin/env python3
"""Exercise the installed ICN executable as a real child process.

The test deliberately uses only the Python standard library so it can run on a clean
GitHub Actions Linux runner without adding another test framework.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import select
import socket
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

MANAGEMENT = "g03-management-capability"
INFERENCE = "g03-inference-capability"
LEGACY = "g03-legacy-capability"
WRONG = "g03-not-a-capability"
READY_PREFIX = "MAGNITUDE_ICN_READY "


def http(origin: str, path: str, token: str | None = None,
         method: str = "GET", body: Any = None) -> tuple[int, bytes]:
    headers = {}
    data = None
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        origin + path, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def filesystem_snapshot(paths: list[Path]) -> dict[str, Any]:
    # Recursive enumeration and lstat/hash are not an atomic filesystem operation.
    # Cache writers may rename/unlink a temporary file between rglob() and lstat().
    # Retry the complete traversal on that narrow ENOENT race; do not ignore entries,
    # filter temporary files, or weaken the before/after equality assertion.
    for attempt in range(8):
        snapshot: dict[str, Any] = {}
        try:
            for root in paths:
                if not root.exists() and not root.is_symlink():
                    snapshot[str(root)] = {"missing": True}
                    continue
                candidates = [root]
                if root.is_dir() and not root.is_symlink():
                    candidates.extend(sorted(root.rglob("*")))
                for path in candidates:
                    relative = "." if path == root else str(path.relative_to(root))
                    key = f"{root}:{relative}"
                    info = path.lstat()
                    entry: dict[str, Any] = {"mode": info.st_mode, "size": info.st_size}
                    if path.is_symlink():
                        entry.update(type="symlink", target=os.readlink(path))
                    elif path.is_dir():
                        entry["type"] = "directory"
                    elif path.is_file():
                        entry.update(type="file", sha256=sha256_file(path))
                    else:
                        entry["type"] = "other"
                    snapshot[key] = entry
            return snapshot
        except FileNotFoundError:
            if attempt == 7:
                raise
            time.sleep(0.025 * (attempt + 1))
    raise AssertionError("unreachable filesystem snapshot retry state")


def filesystem_diff(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    changes = []
    for key in sorted(set(before) | set(after)):
        old = before.get(key)
        new = after.get(key)
        if old != new:
            changes.append({"path": key, "before": old, "after": new})
    return changes


def wait_for_stable_filesystem(
    paths: list[Path], timeout: float = 60.0, interval: float = 0.5,
    stable_samples: int = 6,
) -> tuple[dict[str, Any], float, int]:
    """Wait for startup-owned cache/index writers to quiesce before side-effect checks."""
    started = time.monotonic()
    previous: dict[str, Any] | None = None
    stable = 0
    samples = 0
    while time.monotonic() - started <= timeout:
        current = filesystem_snapshot(paths)
        samples += 1
        if current == previous:
            stable += 1
            if stable >= stable_samples:
                return current, time.monotonic() - started, samples
        else:
            stable = 0
        previous = current
        time.sleep(interval)
    raise AssertionError(
        "startup-owned filesystem activity did not quiesce before rejected-write check "
        f"within {timeout:.1f}s after {samples} snapshots"
    )


def database_files(paths: list[Path]) -> list[dict[str, str]]:
    found = []
    for root in paths:
        if root.is_dir():
            for path in sorted(root.rglob("*")):
                if path.is_file() and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                    found.append({"path": str(path), "sha256": sha256_file(path)})
    return found


def port_is_closed(origin: str) -> bool:
    from urllib.parse import urlparse
    parsed = urlparse(origin)
    require(parsed.hostname is not None and parsed.port is not None,
            f"invalid readiness origin: {origin!r}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        return probe.connect_ex((parsed.hostname, parsed.port)) != 0


def process_group_is_gone(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def build_installation(binary: Path, bundle: Path, root: Path,
                       native_build: str) -> Path:
    bin_dir = root / "bin"
    catalog_dir = root / "catalog"
    bin_dir.mkdir(parents=True)
    catalog_dir.mkdir(parents=True)
    installed_binary = bin_dir / (binary.name)
    installed_bundle = catalog_dir / "model-planner-inputs.bundle"
    shutil.copy2(binary, installed_binary)
    shutil.copy2(bundle, installed_bundle)
    (root / "runtime").mkdir()
    declaration = root / "installation.json"
    declaration.write_text(
        json.dumps({"schemaVersion": 1, "nativeBuild": native_build}) + "\n",
        encoding="utf-8",
    )
    for path in (installed_binary, installed_bundle, declaration):
        require(path.is_file() and not path.is_symlink() and path.stat().st_size > 0,
                f"invalid installation file: {path}")
    require((root / "runtime").is_dir() and not (root / "runtime").is_symlink(),
            "runtime must be a real directory")
    return declaration


def wait_for_ready(process: subprocess.Popen[str], stderr_path: Path,
                   timeout: float = 90) -> dict[str, Any]:
    require(process.stdout is not None, "child stdout is not captured")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        readable, _, _ = select.select([process.stdout], [], [], 0.25)
        if not readable:
            continue
        line = process.stdout.readline()
        if not line:
            break
        if line.startswith(READY_PREFIX):
            return json.loads(line[len(READY_PREFIX):])
    details = stderr_path.read_text(encoding="utf-8", errors="replace")[-12000:]
    raise AssertionError(
        f"ICN did not emit readiness within {timeout}s; exit={process.poll()}; "
        f"stderr tail:\n{details}"
    )


def expect_startup_rejection(binary: Path, declaration: Path,
                             env: dict[str, str], expected: str) -> str:
    process = subprocess.Popen(
        [str(binary), "serve", "--bind", "127.0.0.1:0",
         "--instance-id", "g03-negative-startup",
         "--exit-on-stdin-eof", "--installation", str(declaration)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=env, start_new_session=True,
    )
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)
        raise AssertionError("invalid startup did not terminate within 30s")
    # Keep stdin open until the startup failure exits. EOF is a parent-loss signal and
    # intentionally kills a managed ICN process; it is not a graceful-shutdown command.
    if process.stdin is not None:
        process.stdin.close()
    stdout = process.stdout.read() if process.stdout is not None else ""
    stderr = process.stderr.read() if process.stderr is not None else ""
    require(process.returncode != 0, "invalid startup credentials/installation unexpectedly succeeded")
    require(READY_PREFIX not in stdout, "invalid startup emitted a readiness record")
    require(expected in stderr, f"startup rejection did not explain {expected!r}: {stderr[-4000:]}")
    return stderr[-4000:]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--planner-bundle", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()

    temporary_root: Path | None = None
    report: dict[str, Any] = {
        "schemaVersion": 1,
        "test": "G-03 real ICN process acceptance",
        "binary": str(args.binary.resolve()),
        "plannerBundle": str(args.planner_bundle.resolve()),
        "checks": [],
        "passed": False,
    }
    child: subprocess.Popen[str] | None = None
    try:
        binary = args.binary.resolve(strict=True)
        bundle = args.planner_bundle.resolve(strict=True)
        require(binary.is_file() and os.access(binary, os.X_OK),
                f"formal ICN binary is not executable: {binary}")
        require(bundle.is_file() and bundle.stat().st_size > 0,
                f"planner bundle is missing or empty: {bundle}")

        version = subprocess.run(
            [str(binary), "version", "--json"], check=True, capture_output=True,
            text=True, timeout=30,
        )
        identity = json.loads(version.stdout)
        native_build = identity.get("native_build") or identity.get("nativeBuild")
        require(isinstance(native_build, str) and native_build.strip(),
                "binary version identity has no native_build")
        report["nativeBuild"] = native_build
        report["binaryIntegrity"] = {
            "sourcePath": str(binary), "sourceSha256": sha256_file(binary),
            "sourceSize": binary.stat().st_size,
            "plannerBundleSha256": sha256_file(bundle),
            "plannerBundleSize": bundle.stat().st_size,
        }
        report["checks"].append("formal binary identity and planner bundle verified")

        with tempfile.TemporaryDirectory(prefix="magnitude-g03-icn-", ignore_cleanup_errors=True) as temporary:
            temporary_root = Path(temporary)
            root = temporary_root / "installation"
            declaration = build_installation(binary, bundle, root, native_build)
            installed_binary = root / "bin" / binary.name
            installed_sha = sha256_file(installed_binary)
            require(installed_sha == report["binaryIntegrity"]["sourceSha256"],
                    "installed binary SHA-256 differs from source binary")
            report["binaryIntegrity"].update(installedSha256=installed_sha,
                installedSize=installed_binary.stat().st_size,
                installationDeclarationSha256=sha256_file(declaration))
            report["checks"].append("source and installed binary SHA-256 match")

            base_env = os.environ.copy()
            for name in (
                "MAGNITUDE_ICN_MANAGEMENT_AUTH_TOKEN",
                "MAGNITUDE_ICN_INFERENCE_AUTH_TOKEN",
                "MAGNITUDE_ICN_AUTH_TOKEN",
            ):
                base_env.pop(name, None)

            # The old single-token environment variable is deliberately present. It must not
            # satisfy either of the two required startup capabilities.
            legacy_env = base_env.copy()
            legacy_env["MAGNITUDE_ICN_AUTH_TOKEN"] = LEGACY
            report["legacyEnvironmentRejection"] = expect_startup_rejection(
                installed_binary, declaration, legacy_env,
                "missing MAGNITUDE_ICN_MANAGEMENT_AUTH_TOKEN",
            )
            report["checks"].append("legacy single-token environment rejected")

            management_only = base_env.copy()
            management_only["MAGNITUDE_ICN_MANAGEMENT_AUTH_TOKEN"] = MANAGEMENT
            report["missingInferenceEnvironmentRejection"] = expect_startup_rejection(
                installed_binary, declaration, management_only,
                "missing MAGNITUDE_ICN_INFERENCE_AUTH_TOKEN",
            )
            report["checks"].append("missing inference environment credential rejected")

            invalid_root = Path(temporary) / "invalid-installation"
            invalid_declaration = build_installation(
                binary, bundle, invalid_root, "deliberately-wrong-native-build"
            )
            invalid_env = base_env.copy()
            invalid_env["MAGNITUDE_ICN_MANAGEMENT_AUTH_TOKEN"] = MANAGEMENT
            invalid_env["MAGNITUDE_ICN_INFERENCE_AUTH_TOKEN"] = INFERENCE
            expect_startup_rejection(
                invalid_root / "bin" / binary.name, invalid_declaration,
                invalid_env, "native build does not match",
            )
            report["checks"].append("native-build installation integrity mismatch rejected")

            env = base_env.copy()
            env["MAGNITUDE_ICN_MANAGEMENT_AUTH_TOKEN"] = MANAGEMENT
            env["MAGNITUDE_ICN_INFERENCE_AUTH_TOKEN"] = INFERENCE
            env["MAGNITUDE_ICN_AUTH_TOKEN"] = LEGACY
            env["RUST_LOG"] = "error"
            stderr_path = Path(temporary) / "icn.stderr.log"
            model_store = Path(temporary) / "model-store"
            cache_root = Path(temporary) / "cache"
            model_store.mkdir()
            cache_root.mkdir()
            report["modelStore"] = str(model_store)
            report["cacheRoot"] = str(cache_root)
            with stderr_path.open("w", encoding="utf-8") as stderr_file:
                child = subprocess.Popen(
                    [str(installed_binary), "serve", "--bind", "127.0.0.1:0",
                     "--instance-id", "g03-real-process",
                     "--model-store", str(model_store),
                     "--cache-root", str(cache_root),
                     "--exit-on-stdin-eof", "--installation", str(declaration)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr_file,
                    text=True, bufsize=1, env=env, start_new_session=True,
                )
                startup = wait_for_ready(child, stderr_path)
                require(startup.get("type") == "icn_ready", "unexpected readiness record type")
                require(startup.get("pid") == child.pid,
                        f"readiness PID {startup.get('pid')} != child PID {child.pid}")
                require(startup.get("instanceId") == "g03-real-process",
                        "readiness instance id mismatch")
                require(startup.get("protocolVersion") == 1,
                        "readiness protocol version mismatch")
                require(startup.get("nativeBuild") == native_build,
                        "readiness native build does not match the verified binary identity")
                origin = startup.get("origin")
                require(isinstance(origin, str) and origin.startswith("http://127.0.0.1:"),
                        f"readiness origin is not loopback: {origin!r}")
                report["startup"] = startup
                report["checks"].append("real process readiness, origin, instance ID and PID verified")

                status, body = http(origin, "/health")
                health = json.loads(body)
                require(status == 200 and health.get("ready") is True,
                        f"health readiness failed: {status} {body!r}")
                require(health.get("nativeBuild") == native_build,
                        "health native build does not match the verified binary identity")
                require(health.get("instanceId") == "g03-real-process",
                        "health instance id mismatch")
                management_status, management_body = http(origin, "/api/v1/hardware", MANAGEMENT)
                require(management_status == 200, f"management capability rejected: {management_status} {management_body!r}")
                inference_status, inference_body = http(origin, "/v1/models", INFERENCE)
                require(inference_status == 200, f"inference capability rejected: {inference_status} {inference_body!r}")
                # Preserve the actual status and response digest for each accepted capability.
                report["successfulHttpCredentialMatrix"] = [
                    {
                        "case": "valid-management",
                        "role": "management",
                        "method": "GET",
                        "path": "/api/v1/hardware",
                        "status": management_status,
                        "responseBytes": len(management_body),
                        "responseSha256": hashlib.sha256(management_body).hexdigest(),
                    },
                    {
                        "case": "valid-inference",
                        "role": "inference",
                        "method": "GET",
                        "path": "/v1/models",
                        "status": inference_status,
                        "responseBytes": len(inference_body),
                        "responseSha256": hashlib.sha256(inference_body).hexdigest(),
                    },
                ]
                report["checks"].append("management and inference capabilities accepted on their own routes with per-request response evidence")

                management_route = "/api/v1/model-store"
                inference_route = "/v1/models"
                rejected = [
                    ("missing-management", management_route, None, "GET"),
                    ("legacy-management", management_route, LEGACY, "GET"),
                    ("wrong-management", management_route, WRONG, "GET"),
                    ("inference-on-management", management_route, INFERENCE, "GET"),
                    ("missing-inference", inference_route, None, "GET"),
                    ("legacy-inference", inference_route, LEGACY, "GET"),
                    ("wrong-inference", inference_route, WRONG, "GET"),
                    ("management-on-inference", inference_route, MANAGEMENT, "GET"),
                ]
                http_evidence = []
                for label, path, token, method in rejected:
                    status, response_body = http(origin, path, token, method)
                    credential_class = ("missing" if token is None else
                        "legacy" if token == LEGACY else "wrong" if token == WRONG else "cross-role")
                    http_evidence.append({"case": label, "method": method, "path": path,
                        "credentialClass": credential_class, "status": status,
                        "responseBytes": len(response_body),
                        "responseSha256": hashlib.sha256(response_body).hexdigest()})
                    require(status == 401,
                            f"{label} should be 401, got {status}: {response_body!r}")
                report["httpCredentialMatrix"] = http_evidence
                report["checks"].append(
                    "missing, legacy, wrong and cross-role HTTP credentials rejected"
                )

                mutable_roots = [root, model_store, cache_root, Path("/tmp/unauthorized")]
                before_status, before_body = http(origin, management_route, MANAGEMENT)
                require(before_status == 200, "cannot read management state before negative writes")
                before = json.loads(before_body)
                # Bracket only the rejected writes. Keep management GETs outside the
                # filesystem window because the read-side controller may refresh its
                # own observation/cache state independently of the rejected PUTs.
                before_filesystem, quiescence_seconds, quiescence_samples = (
                    wait_for_stable_filesystem(mutable_roots)
                )
                before_databases = database_files(mutable_roots)
                report["sideEffectEvidence"] = {
                    "startupFilesystemQuiesced": True,
                    "quiescenceSeconds": round(quiescence_seconds, 3),
                    "quiescenceSamples": quiescence_samples,
                }
                for label, token in (
                    ("missing", None), ("legacy", LEGACY), ("wrong", WRONG),
                    ("inference-cross-role", INFERENCE),
                ):
                    status, response_body = http(
                        origin, management_route, token, "PUT", {"path": "/tmp/unauthorized"}
                    )
                    http_evidence.append({"case": f"mutation-{label}", "method": "PUT",
                        "path": management_route, "credentialClass": label, "status": status,
                        "responseBytes": len(response_body),
                        "responseSha256": hashlib.sha256(response_body).hexdigest()})
                    require(status == 401,
                            f"unauthorized management mutation {label} returned {status}: {response_body!r}")
                after_filesystem = filesystem_snapshot(mutable_roots)
                after_databases = database_files(mutable_roots)
                after_status, after_body = http(origin, management_route, MANAGEMENT)
                require(after_status == 200, "cannot read management state after negative writes")
                after = json.loads(after_body)
                filesystem_changes = filesystem_diff(before_filesystem, after_filesystem)
                database_changed = before_databases != after_databases
                report["sideEffectEvidence"] = {
                    "apiBeforeSha256": hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest(),
                    "apiAfterSha256": hashlib.sha256(json.dumps(after, sort_keys=True).encode()).hexdigest(),
                    "filesystemBeforeSha256": hashlib.sha256(json.dumps(before_filesystem, sort_keys=True).encode()).hexdigest(),
                    "filesystemAfterSha256": hashlib.sha256(json.dumps(after_filesystem, sort_keys=True).encode()).hexdigest(),
                    "databaseFilesBefore": before_databases, "databaseFilesAfter": after_databases,
                    "databaseFilesPresent": len(before_databases),
                    "filesystemEntries": len(before_filesystem),
                    "filesystemChanges": filesystem_changes[:100],
                    "filesystemChangeCount": len(filesystem_changes),
                    "databaseFilesUnchanged": not database_changed,
                    "unchanged": before == after and not filesystem_changes and not database_changed}
                require(before == after, "rejected writes changed management API state")
                require(not filesystem_changes,
                        "rejected writes changed installation/model-store/cache filesystem state: "
                        + json.dumps(filesystem_changes[:20], sort_keys=True))
                require(not database_changed, "rejected writes changed database files")
                report["sideEffectEvidence"] = {
                    "startupFilesystemQuiesced": True,
                    "quiescenceSeconds": round(quiescence_seconds, 3),
                    "quiescenceSamples": quiescence_samples,
                    "apiBeforeSha256": hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest(),
                    "apiAfterSha256": hashlib.sha256(json.dumps(after, sort_keys=True).encode()).hexdigest(),
                    "filesystemBeforeSha256": hashlib.sha256(json.dumps(before_filesystem, sort_keys=True).encode()).hexdigest(),
                    "filesystemAfterSha256": hashlib.sha256(json.dumps(after_filesystem, sort_keys=True).encode()).hexdigest(),
                    "databaseFilesBefore": before_databases, "databaseFilesAfter": after_databases,
                    "databaseFilesPresent": len(before_databases),
                    "filesystemEntries": len(before_filesystem),
                    "filesystemChanges": filesystem_changes[:100],
                    "filesystemChangeCount": len(filesystem_changes),
                    "databaseFilesUnchanged": not database_changed,
                    "unchanged": before == after and not filesystem_changes and not database_changed}
                report["checks"].append(
                    "rejected writes left API, database, installation, model-store and cache state unchanged"
                )
                require(child.poll() is None, "ICN exited unexpectedly during HTTP checks")
                report["checks"].append("service remained alive throughout HTTP checks")

                require(child.stdin is not None, "child stdin is unavailable")
                # A clean shutdown is an explicit parent protocol command. Closing stdin
                # means parent loss and must terminate the process group with exit 91.
                child.stdin.write(json.dumps({"type": "shutdown"}) + "\n")
                child.stdin.flush()
                process_pid = child.pid
                exit_code = child.wait(timeout=45)
                require(exit_code == 0, f"ICN graceful shutdown command returned {exit_code}")
                child.stdin.close()
                child.stdin = None
                group_gone = process_group_is_gone(process_pid)
                try:
                    os.kill(process_pid, 0)
                    pid_gone = False
                except ProcessLookupError:
                    pid_gone = True
                except PermissionError:
                    pid_gone = False
                listener_closed = port_is_closed(origin)
                require(group_gone, f"process group {process_pid} remains after shutdown")
                require(pid_gone, f"PID {process_pid} remains after shutdown")
                require(listener_closed, f"listener {origin} remains open after shutdown")
                report["normalExitCode"] = exit_code
                report["cleanupEvidence"] = {"pid": process_pid, "exitCode": exit_code,
                    "pidGone": pid_gone, "processGroupGone": group_gone,
                    "listenerClosed": listener_closed}
                report["checks"].append("shutdown returned zero and PID, process group and listener were gone")
                child = None

        require(temporary_root is not None, "temporary root was not created")
        cleanup_attempts = 0
        while temporary_root.exists():
            cleanup_attempts += 1
            try:
                shutil.rmtree(temporary_root)
            except OSError as error:
                if cleanup_attempts >= 10:
                    remaining = sorted(
                        str(path.relative_to(temporary_root))
                        for path in temporary_root.rglob("*")
                    ) if temporary_root.exists() else []
                    raise AssertionError(
                        f"temporary resource cleanup failed after {cleanup_attempts} attempts: "
                        f"{error}; remaining={remaining[:50]}"
                    ) from error
                time.sleep(0.2)
        require(not temporary_root.exists(),
                f"temporary resources were not removed: {temporary_root}")
        report["cleanupEvidence"]["temporaryRootRemoved"] = True
        report["cleanupEvidence"]["temporaryCleanupAttempts"] = cleanup_attempts
        report["checks"].append("temporary installation, model-store and cache resources removed")
        report["passed"] = True
        return_code = 0
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
        return_code = 1
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
    return return_code


if __name__ == "__main__":
    sys.exit(main())