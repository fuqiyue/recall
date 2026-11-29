"""Prove that a reachable commit contains the current record at the same path."""

from __future__ import annotations

import hashlib
import io
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from recall_common import read_local_git
from workspace_paths import linked, project_path


OBJECT_ID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")
REGULAR_MODES = {b"100644", b"100755"}


class RecordContent(NamedTuple):
    digest: bytes
    min_size: int  # All line endings represented as LF.
    max_size: int  # All line endings represented as CRLF.


def _head_entries(directory, commit):
    # :./ selects precisely this directory, also in a nested Recall project.
    tree = read_local_git(directory, "ls-tree", "--full-tree", "-z", commit.decode() + ":./") or b""
    for entry in tree.split(b"\0"):
        metadata, _, name = entry.partition(b"\t")
        fields = metadata.split()
        if len(fields) == 3 and fields[0] in REGULAR_MODES and fields[1] == b"blob":
            yield name, fields[2], commit


def _history_entries(directory, head):
    refs = ["--branches", "--remotes", "--tags"]
    if head:
        refs.append(head.decode())
    history = read_local_git(
        directory, "log", *refs, "--full-history", "-m", "--root", "--no-renames",
        "--no-abbrev", "--no-color", "--no-ext-diff", "--no-textconv", "--no-show-signature",
        "--no-notes", "--format=%H", "--raw", "-z", "--diff-filter=AMT", "--relative", "--", ".",
    ) or b""
    fields = iter(history.split(b"\0"))
    commit = None
    for field in fields:
        field = field.lstrip(b"\n")
        if OBJECT_ID.fullmatch(field):
            commit = field
        elif field.startswith(b":"):
            name = next(fields, b"")
            change = field[1:].split()
            if commit and len(change) == 5 and change[1] in REGULAR_MODES:
                yield name, change[3], commit


def _local_blobs(directory, sizes):
    # Bound the aggregate batch output. A single large record is read on its own.
    batch, budget = [], 0
    for oid, size in sizes.items():
        if batch and budget + size > 2 * 1024 * 1024:
            yield from _read_batch(directory, batch, sizes)
            batch, budget = [], 0
        batch.append(oid)
        budget += size + 128
    if batch:
        yield from _read_batch(directory, batch, sizes)


def _read_batch(directory, batch, sizes):
    output = read_local_git(directory, "cat-file", "--batch", data=b"\n".join(batch) + b"\n")
    stream = io.BytesIO(output or b"")
    for oid in batch:
        header = stream.readline().split()
        if header != [oid, b"blob", str(sizes[oid]).encode()]:
            return
        body = stream.read(sizes[oid])
        if len(body) != sizes[oid] or stream.read(1) != b"\n":
            return
        yield oid, hashlib.sha256(body.replace(b"\r\n", b"\n")).digest()


def _match_versions(directory, entries, working):
    versions = defaultdict(dict)
    for name, oid, commit in entries:
        if name in working and OBJECT_ID.fullmatch(oid):
            versions[oid].setdefault(name, commit)
    if not versions:
        return {}
    info = read_local_git(directory, "cat-file", "--batch-check", data=b"\n".join(versions) + b"\n") or b""
    sizes = {}
    for line in info.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[0] in versions and fields[1] == b"blob" and fields[2].isdigit():
            oid, size = fields[0], int(fields[2])
            if any(working[name].min_size <= size <= working[name].max_size for name in versions[oid]):
                sizes[oid] = size
    matches = {}
    for oid, digest in _local_blobs(directory, sizes):
        for name, commit in versions[oid].items():
            if digest == working[name].digest:
                matches.setdefault(name, commit.decode())
    return matches


def find_recoverable_records(root: Path, records: dict[str, Path]) -> dict[str, str]:
    """Match raw Git blobs by path and content; only CRLF/LF may differ.

    Prefer HEAD. Check other committed versions in one history walk for the
    remaining names. A staged blob, a similarly named file elsewhere, or a
    successful clean filter provides no proof. Failures leave the records out.
    """
    if not records:
        return {}
    try:
        if linked(root):
            return {}
        root = root.resolve(strict=True)
        directory = project_path(root, "logic_version/records")
    except (OSError, ValueError, RuntimeError):
        return {}
    repo = read_local_git(root, "rev-parse", "--show-toplevel")
    if not repo or read_local_git(directory, "rev-parse", "--show-toplevel") != repo:
        return {}

    working = {}
    for name, path in records.items():
        try:
            expected = project_path(root, directory.relative_to(root) / name)
            if expected.parent != directory or expected.name != name or root / path != expected:
                continue
            if not expected.is_file():
                continue
            data = expected.read_bytes().replace(b"\r\n", b"\n")
            working[os.fsencode(name)] = RecordContent(
                hashlib.sha256(data).digest(), len(data), len(data) + data.count(b"\n"),
            )
        except (OSError, ValueError, RuntimeError):
            continue

    head = (read_local_git(directory, "rev-parse", "--verify", "HEAD^{commit}") or b"").strip()
    if not OBJECT_ID.fullmatch(head):
        head = b""
    matches = _match_versions(directory, _head_entries(directory, head), working) if head else {}
    remaining = {name: value for name, value in working.items() if name not in matches}
    if remaining:
        matches.update(_match_versions(directory, _history_entries(directory, head), remaining))
    return {os.fsdecode(name): commit for name, commit in matches.items()}
