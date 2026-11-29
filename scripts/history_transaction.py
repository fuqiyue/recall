"""Own and resume a history transaction without adopting another writer's staging directory."""

import json
import os
import re
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from workspace_paths import linked, project_path, scan_entries


STAGING = "logic_version/.compact-in-progress"
RECEIPT = re.compile(r"\.compact-cleanup-([0-9a-f]{32})\.state")


def _receipts(root):
    version = project_path(root, "logic_version")
    if not version.is_dir():
        return []
    return sorted(path for path in version.iterdir() if RECEIPT.fullmatch(path.name))


def inspect_transaction_paths(root, max_entries=2000):
    """List actual staging residuals without following links or removing anything."""
    root = Path(root).absolute()
    paths, issues = [], []
    try:
        version = project_path(root, "logic_version")
        if not version.is_dir():
            return {"paths": [], "issues": []}
        entries, truncated = scan_entries(version, max_entries)
    except (OSError, ValueError) as error:
        return {"paths": [], "issues": [("logic_version", str(error))]}
    if truncated:
        issues.append(("logic_version", "历史事务入口枚举达到预算，尚未核全"))
    budget = max_entries - len(entries)
    pending = [Path(e.path) for e in entries if e.name == ".compact-in-progress" or RECEIPT.fullmatch(e.name)]
    while pending:
        path = pending.pop()
        label = path.relative_to(root).as_posix()
        paths.append(label)
        try:
            if linked(path) or not path.is_dir():
                continue
            children, truncated = scan_entries(path, max(0, budget))
            pending.extend(Path(e.path) for e in children)
            budget -= len(children)
            if truncated:
                issues.append((label, "历史事务残留枚举达到预算，尚未核全"))
        except OSError as error:
            issues.append((label, str(error)))
    return {"paths": sorted(paths), "issues": sorted(issues)}


def transaction_paths(root):
    return inspect_transaction_paths(root)["paths"]


@contextmanager
def _exclusive(stream):
    """A process exit releases this per-receipt lock, including on Windows."""
    stream.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    # Closing the stream releases the lock after success or failure.
    yield


def _identity(directory):
    info = directory.stat()
    # Empty-directory mtime distinguishes a replacement with a reused inode,
    # without treating an ACL or chmod change as a different directory.
    return [info.st_dev, info.st_ino, info.st_mtime_ns]


def _write_proof(stream, phase, proof):
    stream.seek(0)
    stream.write(phase + json.dumps(proof, ensure_ascii=True).encode("ascii"))
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())


def _resume_rollback(root, directory, token, proof, phase, stream, restore):
    if not directory.is_dir() or _identity(directory)[:2] != proof["directory"][:2]:
        raise ValueError(f"回退目录的身份已变化，须核对：{STAGING}")
    marker = project_path(root, directory.relative_to(root) / (".owner-" + token))
    signature = ("recall-compact-1 " + token).encode("ascii")
    if phase == b"U" and not marker.exists():
        raise ValueError(f"缺少原事务的归属标记，须核实：{STAGING}")
    if marker.exists() and (not marker.is_file() or marker.read_bytes() != signature):
        raise ValueError(f"历史整理事务归属标记不符：{marker.relative_to(root).as_posix()}")
    if phase == b"U":
        if restore is None or not isinstance(proof.get("rollback"), dict):
            raise ValueError(f"尚需核实历史整理的回退依据：{STAGING}")
        restore(root, directory, marker.name, proof["rollback"])
        stream.seek(0)
        stream.write(b"F")
        stream.flush()
    if any(p != marker for p in directory.iterdir()):
        raise ValueError(f"回退目录仍含未核实的文件：{STAGING}")
    marker.unlink(missing_ok=True)
    proof.pop("rollback", None)
    proof["directory"] = _identity(directory)
    _write_proof(stream, b"R", proof)


def _finish_locked(root, receipt, stream, restore):
    token = RECEIPT.fullmatch(receipt.name)[1]
    opened = os.fstat(stream.fileno())
    if opened.st_nlink != 1 or not os.path.samestat(opened, receipt.stat()):
        raise ValueError(f"整理收据的文件身份已变化：{receipt.relative_to(root).as_posix()}")
    stream.seek(0)
    phase = stream.read(1)
    try:
        proof = json.load(stream)
    except (UnicodeError, ValueError):
        proof = None
    if (phase not in {b"U", b"F", b"R", b"D"} or not isinstance(proof, dict)
            or proof.get("format") != "recall-compact-1" or proof.get("token") != token
            or not isinstance(proof.get("directory"), list) or len(proof["directory"]) != 3):
        raise ValueError(f"整理尚在运行、中断或收据无法核实：{receipt.relative_to(root).as_posix()}")
    directory = project_path(root, STAGING) if phase != b"D" else None
    if phase in {b"U", b"F"}:
        _resume_rollback(root, directory, token, proof, phase, stream, restore)
        phase = b"R"
    if phase == b"R":
        if directory.exists():
            if not directory.is_dir() or any(directory.iterdir()) or _identity(directory) != proof["directory"]:
                raise ValueError(f"整理目录与已完成事务不符，需核实：{STAGING}")
            directory.rmdir()
        # A denied receipt unlink must never cause a later transaction's
        # directory to be removed by a retry.
        stream.seek(0)
        stream.write(b"D")
        stream.flush()


def _remove_receipt(root, receipt, opened):
    try:
        if not os.path.samestat(opened, receipt.lstat()):
            raise ValueError(f"整理收据已被替换：{receipt.relative_to(root).as_posix()}")
        receipt.unlink()
    except FileNotFoundError:
        pass  # Another retry finished this same, uniquely named receipt.


def resume_finished(root, restore=None):
    """Only a verified interrupted operation can recover its own files and directory."""
    for receipt in _receipts(root):
        receipt = project_path(root, receipt.relative_to(root))
        try:
            with receipt.open("r+b") as stream, _exclusive(stream):
                opened = os.fstat(stream.fileno())
                _finish_locked(root, receipt, stream, restore)
            _remove_receipt(root, receipt, opened)
        except FileNotFoundError:
            if receipt.exists():
                raise
    if project_path(root, STAGING).exists():
        raise ValueError(f"另一次整理正在运行或中断，无法核实目录已完成：{STAGING}")


@dataclass
class Staging:
    root: Path
    directory: Path
    receipt: Path
    stream: BinaryIO
    token: str

    def finish(self, rollback=None, restore=None):
        proof = {"format": "recall-compact-1", "token": self.token, "directory": _identity(self.directory)}
        if rollback is not None:
            proof["rollback"] = rollback
        _write_proof(self.stream, b"U" if rollback is not None else b"F", proof)
        _finish_locked(self.root, self.receipt, self.stream, restore)


@contextmanager
def staged_transaction(root):
    """Reserve and hold the recovery receipt before the first document or record mutation."""
    directory = project_path(root, STAGING)
    token = uuid.uuid4().hex
    receipt = directory.parent / f".compact-cleanup-{token}.state"
    opened, disposable = None, False
    try:
        with receipt.open("x+b") as stream:
            opened = os.fstat(stream.fileno())
            disposable = True
            with _exclusive(stream):
                _write_proof(stream, b"A", {"format": "recall-compact-1", "token": token, "directory": []})
                directory.mkdir()
                disposable = False
                transaction = Staging(root, directory, receipt, stream, token)
                try:
                    marker = directory / (".owner-" + token)
                    with marker.open("xb") as owner:
                        owner.write(("recall-compact-1 " + token).encode("ascii"))
                except OSError:
                    # No user data was touched. An empty directory can already
                    # be retried through the held receipt if its rmdir is denied.
                    if not any(directory.iterdir()):
                        _write_proof(stream, b"R", {"format": "recall-compact-1", "token": token,
                                                    "directory": _identity(directory)})
                        _finish_locked(root, receipt, stream, None)
                        disposable = True
                    raise
                try:
                    yield transaction
                finally:
                    stream.seek(0)
                    disposable = stream.read(1) == b"D"
    finally:
        if disposable and opened is not None:
            _remove_receipt(root, receipt, opened)
