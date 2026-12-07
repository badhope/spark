#!/usr/bin/env python3
"""Host-side Spark ops gateway.

Runs beside Spark, not inside it. Caddy exposes this service at
https://spark.badhope.top/_ops/*. It deliberately has no arbitrary shell
endpoint: the only mutating action is a validated source deploy, so a dead
Spark container can still be inspected and recovered without the cloud
console.

Environment:
    SPARK_OPS_TOKEN      required token for /status, /recover and /deploy
    SPARK_ROOT           default /opt/spark
    SPARK_OPS_TAR_HOSTS  comma-separated allowed download hosts
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import tarfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("SPARK_ROOT", "/opt/spark"))
TOKEN = os.environ.get("SPARK_OPS_TOKEN", "")
TAR_HOSTS = {
    item.strip()
    for item in os.environ.get("SPARK_OPS_TAR_HOSTS", "aka.doubaocdn.com").split(",")
    if item.strip()
}
MAX_TAR_BYTES = 60_000_000
TAG = "1.5.11-accounts"
_JOB_LOCK = threading.Lock()
_JOB: dict[str, Any] = {
    "id": "",
    "status": "idle",
    "started_at": 0.0,
    "finished_at": 0.0,
    "log": "",
    "error": "",
}


def _now() -> float:
    return time.time()


def _log(message: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {message}"
    _JOB["log"] = (_JOB["log"] + line + "\n")[-120_000:]
    print(line, flush=True)


def _run(
    command: list[str], *, cwd: Path | None = None, timeout: int = 600, log: bool = True
) -> tuple[int, str]:
    if log:
        _log("$ " + " ".join(command))
    try:
        proc = subprocess.run(
            command,
            cwd=str(cwd) if cwd else None,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout or ""
    except subprocess.TimeoutExpired as exc:
        return 124, f"timeout after {timeout}s\n{exc.stdout or ''}"
    except OSError as exc:
        return 127, str(exc)


def _inspect() -> dict[str, Any]:
    code, ps = _run(
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}\t{{.Image}}"],
        timeout=15,
        log=False,
    )
    info: dict[str, Any] = {"ok": code == 0, "docker_ps": ps}
    code, state = _run(["docker", "inspect", "-f", "{{json .State}}", "spark"], timeout=15, log=False)
    info["spark_state"] = state.strip() if code == 0 else ""
    code, logs = _run(["docker", "logs", "--tail", "80", "spark"], timeout=15, log=False)
    info["spark_logs"] = logs[-8000:] if code == 0 else ""
    index = ROOT / "src" / "spark" / "web" / "dist" / "index.html"
    info["source_mtime"] = index.stat().st_mtime if index.exists() else 0
    return info


def _backup_source(stamp: str) -> Path | None:
    src = ROOT / "src"
    if not src.exists():
        return None
    backup_dir = ROOT / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    path = backup_dir / f"src-{stamp}.tar.gz"
    code, out = _run(
        ["tar", "-czf", str(path), "-C", str(ROOT), "src"],
        timeout=60,
    )
    if code != 0:
        raise RuntimeError(f"source backup failed: {out}")
    return path


def _validate_tar(archive: Path) -> Path:
    if archive.stat().st_size > MAX_TAR_BYTES:
        raise ValueError("source archive too large")
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            if not members:
                raise ValueError("empty source archive")
            for member in members:
                name = member.name
                if name.startswith("/") or ".." in Path(name).parts:
                    raise ValueError(f"unsafe archive member: {name}")
                if member.issym() or member.islnk():
                    raise ValueError(f"unsafe archive link: {name}")
            if not any(m.name == "src" or m.name.startswith("src/") for m in members):
                raise ValueError("archive does not contain src/")
            target = archive.parent / "source"
            if target.exists():
                shutil.rmtree(target)
            tar.extractall(target, filter="data")
    except tarfile.TarError as exc:
        raise ValueError(f"invalid gzip archive: {exc}") from exc
    return archive.parent / "source"


def _validate_source_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in TAR_HOSTS:
        raise ValueError("source URL is not an allowed HTTPS host")
    return url


def _download(url: str, dest: Path, expected_sha: str) -> None:
    _validate_source_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "spark-ops/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        if response.status != 200:
            raise ValueError(f"download returned HTTP {response.status}")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = response.read(1_000_000)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_TAR_BYTES:
                raise ValueError("source archive too large")
            chunks.append(chunk)
    payload = b"".join(chunks)
    if expected_sha and not hmac.compare_digest(hashlib.sha256(payload).hexdigest(), expected_sha.lower()):
        raise ValueError("sha256 mismatch")
    dest.write_bytes(payload)


def _wait_healthy(seconds: int = 90) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        code, out = _run(
            ["docker", "inspect", "-f", "{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}", "spark"],
            timeout=10,
            log=False,
        )
        state = out.strip()
        if code == 0 and state == "healthy":
            return True
        time.sleep(3)
    return False


def _compose_up() -> tuple[int, str]:
    return _run(
        ["docker", "compose", "up", "-d", "--no-deps", "spark"],
        cwd=ROOT / "deploy" / "spark",
        timeout=120,
    )


def _start_job(target, *args) -> dict[str, Any] | None:
    with _JOB_LOCK:
        if _JOB["status"] == "running":
            return None
        _JOB.clear()
        _JOB.update(
            id=str(int(_now() * 1000)),
            status="running",
            started_at=_now(),
            finished_at=0.0,
            log="",
            error="",
        )
        job = dict(_JOB)
    threading.Thread(target=target, args=args, name="spark-ops-deploy", daemon=True).start()
    return job


def _deploy_archive(archive: Path) -> None:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup: Path | None = None
    old_image = ""
    try:
        _log("deploy: start")
        source = _validate_tar(archive)
        backup = _backup_source(stamp)
        if backup:
            _log(f"backup: {backup}")

        code, out = _run(["docker", "inspect", "-f", "{{.Image}}", "spark"], timeout=15)
        if code == 0:
            old_image = out.strip()
            if old_image:
                _run(["docker", "tag", old_image, f"spark:{TAG}.bak-{stamp}"], timeout=30)

        src_target = ROOT / "src"
        if src_target.exists():
            shutil.rmtree(src_target)
        shutil.copytree(source / "src", src_target)
        _log("source: replaced")

        code, out = _run(
            ["docker", "build", "-f", str(ROOT / "deploy" / "spark" / "Dockerfile"), "-t", f"spark:{TAG}", str(ROOT)],
            cwd=ROOT,
            timeout=600,
        )
        _log(out[-12_000:])
        if code != 0:
            raise RuntimeError("docker build failed")

        code, out = _compose_up()
        _log(out[-6000:])
        if code != 0:
            raise RuntimeError("docker compose failed")
        if not _wait_healthy():
            raise RuntimeError("spark did not become healthy in 90s")
        _JOB["status"] = "done"
        _log("deploy: done, spark healthy")
    except Exception as exc:  # noqa: BLE001 - job boundary
        _JOB["status"] = "failed"
        _JOB["error"] = str(exc)[:1200]
        _log(f"deploy: failed: {exc}")
        if backup:
            try:
                if (ROOT / "src").exists():
                    shutil.rmtree(ROOT / "src")
                _run(["tar", "-xzf", str(backup), "-C", str(ROOT)], timeout=60)
                if old_image:
                    _run(["docker", "tag", old_image, f"spark:{TAG}"], timeout=30)
                    _run(["docker", "compose", "up", "-d", "--no-deps", "spark"], cwd=ROOT / "deploy" / "spark", timeout=120)
                _log("rollback: restored previous source/image")
            except Exception as rollback_exc:  # noqa: BLE001
                _log(f"rollback failed: {rollback_exc}")
    finally:
        _JOB["finished_at"] = _now()


def _deploy_url(tar_url: str, expected_sha: str) -> None:
    work = Path("/tmp/spark-ops-deploy")
    work.mkdir(parents=True, exist_ok=True)
    archive = work / "source.tgz"
    try:
        _download(tar_url, archive, expected_sha)
        _deploy_archive(archive)
    except Exception as exc:  # noqa: BLE001 - job boundary
        _JOB["status"] = "failed"
        _JOB["error"] = str(exc)[:1200]
        _log(f"deploy: failed: {exc}")
        _JOB["finished_at"] = _now()


class Handler(BaseHTTPRequestHandler):
    server_version = "spark-ops/1.0"
    protocol_version = "HTTP/1.1"

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth(self) -> bool:
        supplied = self.headers.get("X-Spark-Ops-Token", "")
        return bool(TOKEN) and hmac.compare_digest(supplied, TOKEN)

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path == "/health":
            self._json(200, {"ok": True, "service": "spark-ops", "job": _JOB["status"]})
            return
        if not self._auth():
            self._json(401, {"error": "unauthorized"})
            return
        if path == "/status":
            self._json(200, {"ok": True, **_inspect()})
            return
        if path == "/deploy/status":
            with _JOB_LOCK:
                job = dict(_JOB)
            self._json(200, {"ok": job["status"] != "failed", **job})
            return
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if not self._auth():
            self._json(401, {"error": "unauthorized"})
            return
        if path == "/recover":
            with _JOB_LOCK:
                if _JOB["status"] == "running":
                    self._json(409, {"error": "deploy already running", "job": dict(_JOB)})
                    return
            code, out = _compose_up()
            healthy = code == 0 and _wait_healthy()
            self._json(
                200 if healthy else 500,
                {"ok": healthy, "compose_exit": code, "healthy": healthy, "log": out[-6000:]},
            )
            return
        if path != "/deploy":
            self._json(404, {"error": "not found"})
            return
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if content_type == "application/gzip":
            with _JOB_LOCK:
                if _JOB["status"] == "running":
                    self._json(409, {"error": "deploy already running", "job": dict(_JOB)})
                    return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > MAX_TAR_BYTES:
                    raise ValueError("invalid upload size")
                expected_sha = self.headers.get("X-Spark-Ops-Sha256", "").strip().lower()
                if expected_sha and not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
                    raise ValueError("sha256 must be 64 hex characters")
                archive = Path("/tmp/spark-ops-deploy") / f"upload-{int(_now() * 1000)}.tgz"
                archive.parent.mkdir(parents=True, exist_ok=True)
                remaining = length
                with archive.open("wb") as handle:
                    while remaining:
                        chunk = self.rfile.read(min(1_000_000, remaining))
                        if not chunk:
                            raise ValueError("short upload")
                        handle.write(chunk)
                        remaining -= len(chunk)
                if expected_sha:
                    actual = hashlib.sha256(archive.read_bytes()).hexdigest()
                    if not hmac.compare_digest(actual, expected_sha):
                        archive.unlink(missing_ok=True)
                        raise ValueError("sha256 mismatch")
            except (ValueError, OSError) as exc:
                self._json(400, {"error": str(exc)})
                return
            job = _start_job(_deploy_archive, archive)
            if job is None:
                archive.unlink(missing_ok=True)
                with _JOB_LOCK:
                    running = dict(_JOB)
                self._json(409, {"error": "deploy already running", "job": running})
                return
            self._json(202, {"ok": True, "job": job})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 20_000:
                raise ValueError("request too large")
            payload = json.loads(self.rfile.read(length) or b"{}")
            tar_url = str(payload.get("tar_url") or "").strip()
            expected_sha = str(payload.get("sha256") or "").strip()
            if not tar_url:
                raise ValueError("tar_url is required")
            _validate_source_url(tar_url)
            if expected_sha and not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha):
                raise ValueError("sha256 must be 64 hex characters")
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})
            return
        job = _start_job(_deploy_url, tar_url, expected_sha)
        if job is None:
            with _JOB_LOCK:
                running = dict(_JOB)
            self._json(409, {"error": "deploy already running", "job": running})
            return
        self._json(202, {"ok": True, "job": job})

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"{self.address_string()} - {fmt % args}", flush=True)


def main() -> None:
    if not TOKEN:
        raise SystemExit("SPARK_OPS_TOKEN is required")
    port = int(os.environ.get("SPARK_OPS_PORT", "8012"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"spark-ops listening on 127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
