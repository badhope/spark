"""Git-workdir snapshot checkpointer with incremental tar.gz archives."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tarfile
import tempfile
import time
import uuid
from contextlib import ExitStack
from pathlib import Path, PurePosixPath, PureWindowsPath
from stat import S_ISREG

from spark.config import default_home

logger = logging.getLogger(__name__)

# ``None`` 表示按 default_home() 动态解析（SPARK_HOME 在进程内变化时须生效）；
# 测试可 monkeypatch 为本 Path 覆盖。
SNAPSHOT_DIR: Path | None = None
MAX_SNAPSHOT_BYTES = 50 * 1024 * 1024
MANIFEST_VERSION = 1
MANIFEST_SUFFIX = ".manifest.json"
# extract(filter="data") 依赖 tarfile 安全过滤器（Python 3.12 / 3.11.4+ 安全回移）。
# 更老的解释器（3.11.0-3.11.3）无 data_filter——降级为无 filter 提取，路径安全
# 由 _validated_tar_members 的逐成员校验（穿越/超长/绝对路径）保证。
_HAS_EXTRACT_FILTER = hasattr(tarfile, "data_filter")
SKIP_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    ".next",
    "target",
}

# SQLite 的 WAL/SHM 是运行时临时文件：活跃时快照内容不一致，且恢复写回会与
# 正在使用的 db 抢锁（Windows 上表现为 Errno 22）——按后缀排除（可重建）。
_SKIP_FILE_SUFFIXES = ("-shm", "-wal")


def _snapshot_dir() -> Path:
    if SNAPSHOT_DIR is not None:
        return SNAPSHOT_DIR
    return default_home() / "checkpoints"


def _root_key(root: Path) -> str:
    return os.path.normcase(str(root.resolve()))


def _valid_snapshot_id(snapshot_id: str) -> bool:
    return bool(snapshot_id) and snapshot_id.replace("-", "").replace("_", "").isalnum()


def _manifest_path(snapshot_id: str) -> Path:
    return _snapshot_dir() / f"{snapshot_id}{MANIFEST_SUFFIX}"


def _manifest_name_parts(name: str) -> tuple[str, ...]:
    if (
        not isinstance(name, str)
        or not name
        or "\x00" in name
        or "\\" in name
        or PurePosixPath(name).is_absolute()
        or bool(PureWindowsPath(name).drive)
    ):
        raise ValueError(f"unsafe snapshot entry: {name}")
    parts = tuple(name.split("/"))
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"unsafe snapshot entry: {name}")
    return parts


def _load_manifest(snapshot_id: str) -> dict | None:
    path = _manifest_path(snapshot_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid snapshot manifest: {snapshot_id}") from exc
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"invalid snapshot manifest: {snapshot_id}")
    if not isinstance(data.get("root"), str) or not isinstance(data.get("files"), dict):
        raise ValueError(f"invalid snapshot manifest: {snapshot_id}")
    baseline = data.get("baseline_snapshot_id")
    if baseline is not None and (
        not isinstance(baseline, str)
        or not _valid_snapshot_id(baseline)
        or baseline == snapshot_id
    ):
        raise ValueError(f"invalid snapshot manifest: {snapshot_id}")
    for name, metadata in data["files"].items():
        _manifest_name_parts(name)
        if (
            not isinstance(metadata, list)
            or len(metadata) != 2
            or any(type(value) is not int for value in metadata)
        ):
            raise ValueError(f"invalid snapshot manifest: {snapshot_id}")
    unarchived = data.get("unarchived", [])
    if not isinstance(unarchived, list) or any(not isinstance(n, str) for n in unarchived):
        raise ValueError(f"invalid snapshot manifest: {snapshot_id}")
    data["unarchived"] = unarchived
    return data


def _write_manifest(snapshot_id: str, data: dict) -> None:
    snap_dir = _snapshot_dir()
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{snapshot_id}.", suffix=".manifest.partial", dir=str(snap_dir)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(
                data, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
        os.replace(tmp_path, _manifest_path(snapshot_id))
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _iter_workdir_files(root: Path, excluded_root: Path | None = None):
    excluded = excluded_root.resolve() if excluded_root is not None else None
    if excluded is not None and root == excluded:
        return
    for directory, dirnames, filenames in os.walk(
        root, topdown=True, followlinks=False
    ):
        current = Path(directory)
        kept_dirs: list[str] = []
        for name in dirnames:
            if name in SKIP_DIRS:
                continue
            candidate = current / name
            # Tool-output spills are large, regenerable runtime artifacts.
            # They must never bloat every incremental workdir snapshot.
            if candidate == root / ".spark" / "tool-outputs":
                continue
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if excluded is not None and resolved == excluded:
                continue
            kept_dirs.append(name)
        dirnames[:] = sorted(kept_dirs)
        for name in sorted(filenames):
            if name.endswith(_SKIP_FILE_SUFFIXES):
                continue
            path = current / name
            try:
                stat_result = path.lstat()
            except OSError:
                continue
            if (
                not S_ISREG(stat_result.st_mode)
                or stat_result.st_size > MAX_SNAPSHOT_BYTES
            ):
                continue
            rel = path.relative_to(root)
            yield path, rel, [stat_result.st_size, stat_result.st_mtime_ns]


def _manifest_mtime_ns(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return -1


def _find_baseline(workdir: Path) -> str | None:
    root_key = _root_key(workdir)
    manifests = sorted(
        _snapshot_dir().glob(f"*{MANIFEST_SUFFIX}"),
        key=_manifest_mtime_ns,
        reverse=True,
    )
    for manifest_path in manifests:
        snapshot_id = manifest_path.name[: -len(MANIFEST_SUFFIX)]
        if not _valid_snapshot_id(snapshot_id):
            continue
        try:
            manifest = _load_manifest(snapshot_id)
        except ValueError:
            continue
        if (
            manifest is not None
            and manifest.get("root") == root_key
            and manifest.get("baseline_snapshot_id") is None
            and (_snapshot_dir() / f"{snapshot_id}.tar.gz").is_file()
        ):
            return snapshot_id
    return None


def snapshot_workdir(workdir: Path) -> str:
    """Create a tar.gz snapshot of the workdir; returns its opaque snapshot id."""
    workdir = workdir.resolve()
    snap_dir = _snapshot_dir()
    snap_dir.mkdir(parents=True, exist_ok=True)
    entries = list(_iter_workdir_files(workdir, snap_dir))
    current_files = {rel.as_posix(): metadata for _path, rel, metadata in entries}
    baseline_id = _find_baseline(workdir)
    baseline_files: dict = {}
    if baseline_id is not None:
        try:
            baseline = _load_manifest(baseline_id)
        except ValueError:
            baseline = None
        if baseline is not None and baseline.get("root") == _root_key(workdir):
            baseline_files = baseline["files"]
        else:
            baseline_id = None
    archive_names = {
        name
        for name, metadata in current_files.items()
        if baseline_id is None or baseline_files.get(name) != metadata
    }
    stamp = time.strftime("%Y%m%d-%H%M%S")
    # Uniqueness must not depend on wall-clock seconds: two snapshots in the same
    # second must not overwrite each other.
    unique = uuid.uuid4().hex[:12]
    sid = f"{stamp}-{unique}"
    out = snap_dir / f"{sid}.tar.gz"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{sid}.", suffix=".tar.gz.partial", dir=str(snap_dir)
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    unarchived: set[str] = set()
    try:
        with tarfile.open(tmp_path, "w:gz") as tar:
            for path, rel, _metadata in entries:
                name = rel.as_posix()
                if name not in archive_names:
                    continue
                try:
                    tar.add(path, arcname=name)
                except (OSError, PermissionError):
                    # A file we could not read (locked by another process on
                    # Windows is the common case) is *not* in the archive, so it
                    # must never be treated as removable at restore time.
                    current_files.pop(name, None)
                    unarchived.add(name)
        os.replace(tmp_path, out)
        try:
            _write_manifest(
                sid,
                {
                    "version": MANIFEST_VERSION,
                    "root": _root_key(workdir),
                    "baseline_snapshot_id": baseline_id,
                    "files": current_files,
                    "unarchived": sorted(unarchived),
                },
            )
        except (OSError, TypeError, ValueError):
            out.unlink(missing_ok=True)
            raise
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return sid


def _validated_tar_members(
    workdir: Path, tar: tarfile.TarFile
) -> list[tarfile.TarInfo]:
    members = tar.getmembers()
    for member in members:
        if "\x00" in member.name:
            raise ValueError(f"unsafe snapshot entry: {member.name}")
        if member.isfile() and member.size > MAX_SNAPSHOT_BYTES:
            raise ValueError(f"snapshot entry too large: {member.name}")
        try:
            destination = (workdir / member.name).resolve()
        except OSError as exc:
            raise ValueError(f"unsafe snapshot entry: {member.name}") from exc
        if not destination.is_relative_to(workdir):
            raise ValueError(f"unsafe snapshot entry: {member.name}")
    return members


def _manifest_archived_paths(workdir: Path, manifest: dict) -> set[str]:
    archived: set[str] = set()
    for name in manifest["files"]:
        parts = _manifest_name_parts(name)
        try:
            destination = workdir.joinpath(*parts).resolve()
        except OSError as exc:
            raise ValueError(f"unsafe snapshot entry: {name}") from exc
        if not destination.is_relative_to(workdir):
            raise ValueError(f"unsafe snapshot entry: {name}")
        archived.add(name)
    return archived


def _expected_archive_names(manifest: dict | None, baseline: dict | None) -> set[str]:
    if manifest is None:
        raise ValueError("snapshot manifest is required")
    if baseline is None:
        return set(manifest["files"])
    return {
        name
        for name, metadata in manifest["files"].items()
        if baseline["files"].get(name) != metadata
    }


def _extract_member(
    archive: tarfile.TarFile, member: tarfile.TarInfo, workdir: Path
) -> None:
    """按解释器能力选择 extract 形态（filter 参数需 3.11.4+ 的安全回移）。"""
    if _HAS_EXTRACT_FILTER:
        archive.extract(member, workdir, filter="data")  # type: ignore[call-arg]
    else:
        archive.extract(member, workdir)


def _restore_plan(
    workdir: Path, snapshot_id: str
) -> tuple[list[str], dict | None, dict | None, str | None, set[str]]:
    """校验快照 id / manifest / 基线，返回 (archive_ids, manifest, baseline, baseline_id, archived)。

    archive_ids 已按恢复顺序排好（基线在前）；archived 仅在带 manifest 时有值，
    无 manifest 路径由调用方从实际成员计算。
    """
    if not _valid_snapshot_id(snapshot_id):
        raise ValueError("invalid snapshot id")
    src = _snapshot_dir() / f"{snapshot_id}.tar.gz"
    if not src.is_file():
        raise FileNotFoundError(f"snapshot not found: {snapshot_id}")
    manifest = _load_manifest(snapshot_id)
    archive_ids = [snapshot_id]
    baseline_id: str | None = None
    baseline: dict | None = None
    archived: set[str] = set()
    if manifest is not None:
        if manifest["root"] != _root_key(workdir):
            raise ValueError("snapshot belongs to a different workdir")
        baseline_id = manifest["baseline_snapshot_id"]
        archived = _manifest_archived_paths(workdir, manifest)
        if baseline_id is not None:
            baseline = _load_manifest(baseline_id)
            if (
                baseline is None
                or baseline["root"] != manifest["root"]
                or baseline["baseline_snapshot_id"] is not None
            ):
                raise FileNotFoundError(f"snapshot baseline not found: {baseline_id}")
            _manifest_archived_paths(workdir, baseline)
            archive_ids.insert(0, baseline_id)
    return archive_ids, manifest, baseline, baseline_id, archived


def _open_archives(
    workdir: Path,
    archive_ids: list[str],
    stack: ExitStack,
) -> list[tuple[str, tarfile.TarFile, list[tarfile.TarInfo]]]:
    """按顺序打开归档并校验 tar 成员安全；句柄注册到 *stack*（调用方持有生命周期）。"""
    opened: list[tuple[str, tarfile.TarFile, list[tarfile.TarInfo]]] = []
    for archive_id in archive_ids:
        archive_path = _snapshot_dir() / f"{archive_id}.tar.gz"
        if not archive_path.is_file():
            raise FileNotFoundError(f"snapshot baseline not found: {archive_id}")
        archive = stack.enter_context(tarfile.open(archive_path, "r:gz"))
        opened.append((archive_id, archive, _validated_tar_members(workdir, archive)))
    return opened


def _verify_archive_contents(
    opened: list[tuple[str, tarfile.TarFile, list[tarfile.TarInfo]]],
    manifest: dict | None,
    baseline: dict | None,
    baseline_id: str | None,
) -> None:
    if manifest is None:
        return
    for archive_id, _archive, members in opened:
        archive_manifest = baseline if archive_id == baseline_id else manifest
        comparison = None if archive_id == baseline_id else baseline
        actual = {member.name for member in members if member.isfile()}
        if actual != _expected_archive_names(archive_manifest, comparison):
            raise ValueError(f"snapshot archive does not match manifest: {archive_id}")


def _extract_members(
    opened: list[tuple[str, tarfile.TarFile, list[tarfile.TarInfo]]], workdir: Path
) -> tuple[int, list[str]]:
    """逐成员恢复；单文件失败只记录不中断，返回 (restored, errors)。"""
    restored = 0
    restore_errors: list[str] = []
    for _archive_id, archive, members in opened:
        for member in members:
            if not member.isfile():
                continue
            try:
                _extract_member(archive, member, workdir)
            except (OSError, tarfile.TarError) as exc:
                # 单文件恢复失败（被占用/权限）不应让整次回滚崩溃；
                # 收集进 errors 由调用方呈现（其余文件继续恢复）。
                logger.warning("checkpoint restore skipped %s: %s", member.name, exc)
                restore_errors.append(f"{member.name}: {exc}")
                continue
            restored += 1
    return restored, restore_errors


def _remove_unarchived(workdir: Path, archived: set[str], manifest: dict | None) -> int:
    """删除快照中不存在的现存文件，返回删除数。

    Files the snapshot could not read are deliberately left out of the archive;
    deleting them here would turn a capture failure into user data loss.
    """
    keep_unarchived = set(manifest["unarchived"]) if manifest else set()
    removed = 0
    for path, rel, _metadata in _iter_workdir_files(workdir, _snapshot_dir()):
        name = rel.as_posix()
        if name in archived or name in keep_unarchived:
            continue
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def restore_workdir(workdir: Path, snapshot_id: str) -> dict:
    """Restore a snapshot over the workdir. Returns counts; refuses unknown/unsafe ids."""
    workdir = workdir.resolve()
    archive_ids, manifest, baseline, baseline_id, archived = _restore_plan(
        workdir, snapshot_id
    )
    restored = 0
    restore_errors: list[str] = []
    with ExitStack() as stack:
        opened = _open_archives(workdir, archive_ids, stack)
        _verify_archive_contents(opened, manifest, baseline, baseline_id)
        restored, restore_errors = _extract_members(opened, workdir)
        if manifest is None:
            archived = {
                member.name
                for _archive_id, _archive, members in opened
                for member in members
                if member.isfile()
            }
    removed = _remove_unarchived(workdir, archived, manifest)
    return {
        "snapshot_id": snapshot_id,
        "restored_files": restored,
        "removed_new_files": removed,
        "errors": restore_errors,
    }


def latest_snapshot_id() -> str | None:
    snap_dir = _snapshot_dir()
    files = sorted(snap_dir.glob("*.tar.gz"), key=lambda p: p.stat().st_mtime)
    if not files:
        return None
    name = files[-1].name
    if name.endswith(".tar.gz"):
        return name[: -len(".tar.gz")]
    return files[-1].stem


def make_checkpoint_record(workdir: Path) -> tuple[str, str]:
    """Return (snapshot_id, files_hash) for checkpoint storage."""
    sid = snapshot_workdir(workdir)
    manifest = _load_manifest(sid)
    if manifest is None:
        raise FileNotFoundError(f"snapshot manifest not found: {sid}")
    h = hashlib.sha256()
    h.update(manifest["root"].encode("utf-8"))
    for name in sorted(manifest["files"]):
        h.update(name.encode("utf-8"))
        h.update(json.dumps(manifest["files"][name], separators=(",", ":")).encode())
    return sid, h.hexdigest()
