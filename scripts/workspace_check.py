"""Reconcile task artifact ledgers with real files, including Git-ignored files."""

from collections import Counter, defaultdict, deque
from pathlib import Path
import os
import re
import stat
from urllib.parse import unquote

from history_consumers import MAX_BYTES as MAX_DOCUMENT_BYTES, markdown_link_targets
from history_transaction import inspect_transaction_paths
from recall_common import CHANGE_ID_PATTERN, _table_rows_under_heading, change_ledgers, git_output
from task_context import meaningful, read_changes, unfenced
from workspace_paths import contract, field, linked, project_path, scan_entries, split_paths, task_locations
from pending_cleanup import check_pending_cleanup


RETAINABLE_KINDS = {"deliverable", "runtime-data", "evidence"}


def artifact_rows(text):
    return _table_rows_under_heading(unfenced(text), "工作区产物台账")


def table_with_columns(text, heading, required):
    section = re.search(rf"^#{{2,6}} {re.escape(heading)}[ \t]*\n(.*?)(?=^#{{1,6}} |\Z)",
                        unfenced(text), re.M | re.S)
    if not section:
        return ""
    header = next((line for line in section.group(1).splitlines() if line.strip().startswith("|")), "")
    columns = [c.strip() for c in header.strip().strip("|").split("|")]
    return section.group() if len(columns) == len(set(columns)) and required.issubset(columns) else ""


def has_artifact_table(text):
    return bool(table_with_columns(text, "工作区产物台账", {"path", "artifact_kind", "disposition", "reason", "cleaned_at"}))


def task_block(text, task):
    """Legacy ledgers can contain several CHGs; each owns only its own table."""
    headings = list(re.finditer(rf"^##\s+({CHANGE_ID_PATTERN})(?=\s|:|：|$)[^\n]*", unfenced(text), re.M | re.I))
    lines = unfenced(text)
    for index, heading in enumerate(headings):
        if heading.group(1).upper() == task:
            end = headings[index + 1].start() if index + 1 < len(headings) else len(lines)
            return lines[heading.end():end]
    return ""


def add(findings, code, path, message, severity="error", task=""):
    findings.append(dict(code=code, path=path, message=message, severity=severity, task=task))


def check_retirement(root, label, text, task, findings):
    # Only a name on this CHG's metadata line opts it in. An empty optional
    # field must not consume the next field or heading as its value.
    metadata = re.split(r"^##\s", text, maxsplit=1, flags=re.M)[0]
    declaration = re.search(r"^[ \t]*- retired_feature:[ \t]*([^\n]*)", metadata, re.M)
    if not declaration or not meaningful(declaration.group(1)):
        return
    section = table_with_columns(text, "退役核对", {"kind", "path", "disposition", "evidence"})
    if not section:
        add(findings, "missing-retirement-table", label,
            "任务已声明退役功能，请在正文的「退役核对」表中填写 kind、path、disposition 和 evidence", task=task)
        return

    kinds = {"code", "test"}
    covered = set()
    for row in _table_rows_under_heading(section, "退役核对"):
        kind = row.get("kind", "").strip("`")
        rel = row.get("path", "").strip("`")
        disposition = row.get("disposition", "").strip("`")
        evidence = row.get("evidence", "").strip("`")
        location = label if rel.lower() in {"", "none"} else rel
        if kind in kinds:
            covered.add(kind)
        else:
            add(findings, "invalid-retirement-kind", location, "退役核对的 kind 须为 code 或 test", task=task)
        if not meaningful(evidence) or evidence.lower() in {"...", "…", "todo", "tbd", "not-applicable", "无", "不适用"}:
            add(findings, "missing-retirement-evidence", location,
                f"请填写 {kind} 行的调用、用途、检查范围或验证结果", task=task)
        if disposition not in {"remove", "keep", "update", "not-applicable"}:
            add(findings, "invalid-retirement-disposition", rel or label,
                "退役处置须为 remove、keep、update 或 not-applicable", task=task)
            continue
        if disposition == "not-applicable" and rel.lower() == "none":
            continue
        try:
            if not meaningful(rel) or "*" in rel or "?" in rel:
                raise ValueError("请填具体的项目相对路径，无对应文件的 not-applicable 行可填 none")
            project_path(root, rel).stat()
            exists = True
        except FileNotFoundError:
            exists = False
        except (ValueError, OSError) as error:
            add(findings, "invalid-retirement-path", rel or label, str(error), task=task)
            continue
        if disposition == "remove" and exists:
            add(findings, "retirement-path-still-exists", rel, "登记移除的文件或目录仍存在", task=task)
        elif disposition in {"keep", "update"} and not exists:
            add(findings, "missing-retirement-path", rel, "登记保留或更新的路径未找到", task=task)
    for kind in sorted(kinds - covered):
        add(findings, "missing-retirement-kind", label,
            f"退役核对缺少 {kind} 行；确无对应文件时用 not-applicable 记录核对过的入口", task=task)


def summarize_incomplete_temp_scan_paths(paths, sample_limit=3):
    """Return a compact, human-readable summary for budget-boundary paths.

    The full paths remain available to JSON callers.  This helper only reduces
    repeated text output; it never changes finding counts or severity.
    """
    normalized = [str(path) for path in paths if str(path).strip()]
    if not normalized:
        return None
    unique_paths = sorted(set(normalized))
    roots = set()
    for path in unique_paths:
        clean = path.removeprefix("link:")
        parts = clean.split("/")
        roots.add("/".join(parts[:2]) if len(parts) >= 2 else clean)
    samples = unique_paths[: max(1, int(sample_limit))]
    return {
        "count": len(normalized),
        "root_count": len(roots),
        "roots": sorted(roots),
        "samples": samples,
    }


def format_incomplete_temp_scan_summary(paths, *, prefix="工作区"):
    """Format repeated incomplete-temp-scan paths without dropping evidence."""
    summary = summarize_incomplete_temp_scan_paths(paths)
    if not summary:
        return ""
    roots = "、".join(summary["roots"])
    samples = "；".join(summary["samples"])
    return (
        f"{prefix} incomplete-temp-scan：{summary['count']} 项，"
        f"涉及 {summary['root_count']} 个临时目录（{roots}）；"
        f"示例：{samples}；完整路径仍保留在 JSON 明细中"
    )


def scan_temp(root, folder, budget):
    queue, paths, issues = deque([folder]), [], []
    while queue and budget > 0:
        current = queue.popleft()
        entries, truncated = scan_entries(current, budget)
        budget -= len(entries)
        if truncated:
            issues.append(current.relative_to(root).as_posix())
        for entry in entries:
            path = Path(entry.path)
            rel = path.relative_to(root).as_posix()
            paths.append(rel)
            if linked(path):
                issues.append("link:" + rel)
            elif entry.is_dir(follow_symlinks=False):
                queue.append(path)
    if queue:
        issues.extend(p.relative_to(root).as_posix() for p in queue)
    return paths, issues, budget


def check_retention_scope(root, path, rel, item, findings):
    """Flag a whole temporary workspace kept as one unit, without scanning it."""
    if not path.is_dir():
        return
    for folder in split_paths(item.get("task_temp_dirs", "")):
        try:
            target = project_path(root, folder)
        except (ValueError, OSError):
            continue  # The ordinary task path check reports invalid declarations.
        if target == path or target.is_relative_to(path):
            add(findings, "broad-temp-retention", rel,
                "keep覆盖整项临时目录；按消费者和退出条件区分未完依赖与已完成产物，"
                "复核可独立清理的部分。此提示不证明内容无用，也不授权删除。",
                "warning", item["id"])
            return


def check_rows(root, rows, item, findings, closing):
    known, unresolved = [], []
    owned = set()
    for row in rows:
        rel = row.get("path", "").strip().strip("`").rstrip("/")
        try:
            path = project_path(root, rel)
        except (ValueError, OSError) as error:
            add(findings, "invalid-artifact-path", rel, str(error), task=item["id"])
            continue
        known.append(rel)
        disposition = row.get("disposition", "")
        kind = row.get("artifact_kind", "")
        exists = path.exists()
        retained = disposition == "keep" and kind in RETAINABLE_KINDS
        if exists and (retained or disposition == "delete"):
            owned.add(path)
        if disposition == "keep":
            if not retained:
                add(findings, "non-deliverable-kept", rel, "非交付物必须删除；不能用keep/gitignore替代清理", task=item["id"])
            elif exists:
                check_retention_scope(root, path, rel, item, findings)
            extended = "retention_basis" in row or "exit_condition" in row
            if extended or kind in {"runtime-data", "evidence"}:
                for key in ("retention_basis", "exit_condition"):
                    if not meaningful(row.get(key, "")):
                        add(findings, "missing-" + key.replace("_", "-"), rel,
                            "保留产物须说明必要依据与退出/复核条件；不能只按数量判断",
                            "error" if extended else "warning", item["id"])
            if not exists:
                add(findings, "missing-deliverable", rel, "登记保留的交付物不存在", task=item["id"])
        elif disposition == "delete":
            if exists:
                unresolved.append(rel)
                severity = "error" if closing or row.get("cleaned_at", "-") not in {"", "-", "none"} else "info"
                add(findings, "delete-still-exists", rel, "待删除产物仍存在（包含空目录）", severity, item["id"])
        else:
            unresolved.append(rel)
            add(findings, "unresolved-disposition", rel, "处置须为keep或delete；gitignore不是清理",
                "error" if closing or disposition == "gitignore" else "warning", item["id"])
    for path, count in Counter(known).items():
        if count > 1:
            add(findings, "duplicate-artifact", path, "产物在台账中重复登记", task=item["id"])
    return known, unresolved, owned


def linked_artifacts(root, entry, removed):
    """Match clickable destinations, without opening any linked files."""
    info = entry.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("入口须为普通 Markdown 文件")
    if info.st_size > MAX_DOCUMENT_BYTES:
        raise ValueError("入口超过文档读取预算，未能完整核对")
    with entry.open("rb") as stream:
        data = stream.read(info.st_size + 1)
    if len(data) != info.st_size:
        raise ValueError("入口大小在核对期间变化，请复核当前内容")
    found = set()
    for destination in markdown_link_targets(data.decode("utf-8-sig"), include_trace=True):
        raw = unquote(re.split(r"[?#]", destination, maxsplit=1)[0])
        raw = re.sub(r"\\([() ])", r"\1", raw).replace("\\", "/")
        if not raw or raw.startswith("//"):
            continue
        literal = Path(raw)
        if literal.is_absolute() and literal.is_relative_to(root):
            target = Path(os.path.normpath(literal))
        else:
            if re.match(r"^[a-zA-Z][\w.+-]*:", raw):
                continue
            base = root if raw.startswith("/") else entry.parent
            target = Path(os.path.normpath(base / raw.lstrip("/")))
        if target.is_relative_to(root):
            found.update(removed.intersection((target, *target.parents)))
    return found


def check_artifact_entries(root, rows, task, findings):
    """Check only this closing task's explicitly named navigation documents."""
    deletions = [(row.get("path", "").strip("`"), split_paths(row.get("entry_paths", "")))
                 for row in rows if row.get("disposition") == "delete"]
    if not any(entries for _, entries in deletions):
        return
    removed = set()
    references = defaultdict(set)
    for rel, entries in deletions:
        if not meaningful(rel) or "*" in rel or "?" in rel:
            if entries:
                add(findings, "invalid-artifact-path", rel, "核对报告入口须填写具体的项目相对路径", task=task)
            continue
        try:
            artifact = project_path(root, rel)
        except (ValueError, OSError):
            continue  # check_rows already reports the invalid artifact path.
        removed.add(artifact)
        for source in entries:
            try:
                entry = project_path(root, source)
                if entry.suffix.lower() != ".md" or "*" in source or "?" in source:
                    raise ValueError("entry_paths 须列出具体的 Markdown 入口")
                references[entry].add(artifact)
            except (ValueError, OSError) as error:
                add(findings, "unverified-artifact-entry", source, str(error), task=task)
    for entry, artifacts in references.items():
        name = entry.relative_to(root).as_posix()
        try:
            for target in sorted(linked_artifacts(root, entry, artifacts)):
                add(findings, "artifact-entry-still-links", name,
                    f"入口仍链接待清理路径 {target.relative_to(root).as_posix()}", task=task)
        except FileNotFoundError:
            if not removed.intersection((entry, *entry.parents)):
                add(findings, "unverified-artifact-entry", name,
                    "未找到所列入口，也无本任务一并清理该入口的台账记录", task=task)
        except (ValueError, OSError) as error:
            add(findings, "unverified-artifact-entry", name, str(error), task=task)


def check_task(root, label, text, item, cfg, findings, closing, budget, *, check_entries=False):
    new = label.startswith("logic_changes/")
    ledger_text = text
    if not new and item.get("temp_path") not in {None, "", "none"}:
        try:
            ledger = project_path(root, item["temp_path"])
            ledger_text = ledger.read_text(encoding="utf-8")
        except (ValueError, OSError) as error:
            add(findings, "missing-artifact-ledger", label, str(error), task=item["id"])
    rows = artifact_rows(ledger_text)
    if new and item.get("recall_route") in {"medium", "high"}:
        if not has_artifact_table(text):
            add(findings, "missing-artifact-ledger", label, "任务正文缺少产物台账表头（无产物也保留空表）", task=item["id"])
    known, unresolved, owned = check_rows(root, rows, item, findings, closing)
    if check_entries:
        check_artifact_entries(root, rows, item["id"], findings)
    folders = split_paths(item.get("task_temp_dirs", ""))
    for rel in folders:
        try:
            folder = project_path(root, rel)
            relative = folder.relative_to(project_path(root, cfg["scratch_root"]))
            if len(relative.parts) != 1 or not relative.name.startswith("临时-") or len(relative.name) <= 3:
                raise ValueError("临时代码目录须为 scratch_root/临时-具体功能")
            if folder.exists() and not folder.is_dir():
                raise ValueError("临时目录路径实际是文件")
            if folder.is_dir():
                owned.add(folder)
                actual, boundaries, budget = scan_temp(root, folder, budget)
                for path in actual:
                    if not any(path == k or path.startswith(k + "/") for k in known):
                        add(findings, "unlisted-temp-artifact", path, "实际临时产物未登记", task=item["id"])
                for path in boundaries:
                    add(findings, "incomplete-temp-scan", path, "预算或链接边界：不能宣称核对完成", task=item["id"])
                if closing:
                    add(findings, "temp-folder-still-exists", rel, "关案前删除整个临时目录；交付物先晋升到正式路径", task=item["id"])
        except (ValueError, OSError) as error:
            add(findings, "invalid-temp-directory", rel, str(error), task=item["id"])
    if field(ledger_text, "ledger_cleared") == "yes" and unresolved:
        add(findings, "false-cleanup-claim", label, "台账称已清零，但实际产物/处置尚未清零", task=item["id"])
    return folders, owned, budget


def registered_worktrees(root, scratch):
    """Find existing linked worktrees registered in this project's Git repository."""
    listing = git_output(["worktree", "list", "--porcelain", "-z"], cwd=root, timeout=10)
    registered = set()
    for record in (listing or "").split("\0\0"):
        first, *fields = record.split("\0")
        if not first.startswith("worktree ") or any(
            field == "bare" or field.split(" ", 1)[0] == "prunable" for field in fields
        ):
            continue
        raw = first.removeprefix("worktree ")
        # Git output is decoded as UTF-8 with normalized line endings.
        if "\ufffd" in raw or "\n" in raw:
            continue
        path = Path(raw)
        if path.is_absolute():
            registered.add(path)
    if root not in registered:
        return set()
    owned = set()
    for path in registered:
        if path == scratch or not path.is_relative_to(scratch):
            continue
        try:
            worktree = project_path(root, path.relative_to(root).as_posix())
            marker = worktree / ".git"
            if not linked(marker) and marker.is_file():
                owned.add(worktree)
        except (ValueError, OSError):
            continue
    return owned


def check_scratch(root, scratch, owned, findings, budget):
    # Inspect only ancestors of known paths. A mixed directory can still have
    # unknown siblings, while an entirely unknown subtree is one finding.
    parents = {
        parent for path in owned if path.is_relative_to(scratch)
        for parent in path.parents if parent.is_relative_to(scratch)
    }
    pending = deque([scratch])
    while pending:
        directory = pending.popleft()
        rel = directory.relative_to(root).as_posix()
        try:
            if linked(directory):
                add(findings, "orphan-temp-artifact", rel,
                    "临时路径是链接，需单独核实归属", "warning")
                continue
            entries, truncated = scan_entries(directory, budget)
        except OSError:
            add(findings, "incomplete-scratch-scan", rel, "无法读取临时目录，需核实")
            continue
        budget -= len(entries)
        if truncated:
            add(findings, "incomplete-scratch-scan", rel, "临时目录预算截断")
        for entry in entries:
            path = directory / entry.name
            if path in owned:
                continue
            if path in parents and entry.is_dir(follow_symlinks=False):
                pending.append(path)
            else:
                add(findings, "orphan-temp-artifact", path.relative_to(root).as_posix(),
                    "临时路径没有活跃任务或 Git 工作树登记；核实旧任务/用户文件后处置", "warning")


def result_view(findings):
    return {"findings": findings, "ok": not any(f["severity"] == "error" for f in findings)}


def remaining_task_directories(root, directories, reported_bodies, pending_rows, bulletin, budget):
    """Inspect folders whose task document is missing or reported for cleanup."""
    owners = defaultdict(set)
    for row in pending_rows:
        owners[row.get("original_path", "")].add(row.get("task_id", ""))
    for row in _table_rows_under_heading(unfenced(bulletin), "活跃议案索引"):
        target = re.search(r"\]\((logic_changes/[^/]+/logic_change\.md)#", row.get("proposal_path", ""))
        if target:
            owners[target[1]].add(row.get("change_id", ""))
    findings, queue = [], deque()
    for folder in directories:
        label = (folder / "logic_change.md").relative_to(root).as_posix()
        matches = owners[label]
        task = next(iter(matches)) if len(matches) == 1 else ""
        queue.append((folder, task))
    while queue:
        folder, task = queue.popleft()
        rel = folder.relative_to(root).as_posix()
        try:
            folder = project_path(root, rel)
            entries, truncated = scan_entries(folder, budget)
        except FileNotFoundError:
            continue  # Another cleanup completed between discovery and inspection.
        except (OSError, ValueError) as error:
            add(findings, "incomplete-task-directory-scan", rel, str(error), task=task)
            continue
        budget -= len(entries)
        if truncated:
            add(findings, "incomplete-task-directory-scan", rel, "目录扫描预算截断，仍有条目未核实", task=task)
        elif not entries:
            add(findings, "empty-task-directory", rel, "目录仍在，已核实为空", "warning", task)
        else:
            add(findings, "remaining-task-directory", rel, "目录仍有内容，须逐项核实去向", "warning", task)
        for entry in entries:
            path = folder / entry.name
            name = path.relative_to(root).as_posix()
            if name in reported_bodies:  # Its receipt or verification error is already reported.
                continue
            try:
                if linked(path):
                    add(findings, "unverified-task-entry", name, "链接或重解析点，未遍历，须核实归属", task=task)
                elif entry.is_dir(follow_symlinks=False):
                    queue.append((path, task))
                else:
                    add(findings, "unverified-task-entry", name, "文件仍在，须核实归属与保留用途", "warning", task)
            except OSError as error:
                add(findings, "incomplete-task-directory-scan", name, str(error), task=task)
    return findings


def remaining_cleanup_paths(root, findings):
    """Retain observed entries and scan boundaries; a missing registered copy is not a remaining file."""
    paths = set()
    for finding in findings:
        rel = finding["path"]
        if rel in paths or not (rel in {"logic_changes", "logic_version"} or rel.startswith(("logic_changes/", "logic_version/"))):
            continue
        if finding["code"] not in {"invalid-pending-cleanup", "duplicate-pending-cleanup"}:
            paths.add(rel)
            continue
        if ".." in Path(rel).parts or ":" in rel or "\\" in rel:
            continue
        try:
            relative = Path(rel)
            parent = project_path(root, relative.parent.as_posix(), allow_root=True)
            (parent / relative.name).lstat()  # Report a link itself without inspecting its target.
        except (ValueError, FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            pass  # Keep the exact path that could not be checked.
        paths.add(rel)
    return sorted(paths)


def cleanup_overview(root, max_entries=2000, *, locations=None):
    """Reconcile task directories and receipts without scanning unrelated workspaces."""
    root = Path(root).resolve()
    candidates, directories, issues = task_locations(root, max_entries) if locations is None else locations
    pending = check_pending_cleanup(root, max_entries=max_entries, candidates=candidates,
                                    discovery_complete=not issues)
    for rel, reason in issues:
        add(pending["findings"], "incomplete-task-directory-scan", rel, reason)
    bulletin = ""
    if directories:
        try:
            bulletin = project_path(root, "logic_change.md").read_text(encoding="utf-8")
        except FileNotFoundError:
            pass
        except (OSError, UnicodeError, ValueError) as error:
            add(pending["findings"], "unverified-task-ownership", "logic_change.md", str(error))
    # A changed, once-registered body may be active again. Its siblings still need a disposition.
    registered = {row.get("path") for row in pending["items"]} | {f["path"] for f in pending["findings"]}
    reported_bodies = {rel for rel, _ in candidates if rel in registered}
    folders = directories + [path.parent for rel, path in candidates if rel in reported_bodies]
    pending["findings"].extend(remaining_task_directories(
        root, folders, reported_bodies, pending["items"], bulletin, max_entries))
    transaction = inspect_transaction_paths(root, max_entries=max_entries)
    pending["transaction_paths"] = transaction["paths"]
    for path in transaction["paths"]:
        add(pending["findings"], "pending-compact-transaction", path,
            "历史精简暂存路径仍在，需由 compact 核验事务归属和恢复依据", "warning")
    for path, reason in transaction["issues"]:
        add(pending["findings"], "incomplete-compact-transaction-scan", path, reason)
    pending["remaining_paths"] = remaining_cleanup_paths(root, pending["findings"])
    pending["cleanup_complete"] = pending["cleanup_complete"] and not pending["findings"]
    return pending


def selected_round(root, records, task, round_id):
    """A finished round must dispose of its own rows, not close the whole task."""
    findings, rows = [], []
    matches = [(text, item) for _, text, item in records if item["id"] == task]
    if len(matches) != 1:
        add(findings, "round-task-not-unique", task, "轮次核对需要唯一存在的活跃任务", task=task)
    else:
        text, item = matches[0]
        text = task_block(text, task)
        if item.get("temp_path") not in {None, "", "none"} and not item["path"].startswith("logic_changes/"):
            text = project_path(root, item["temp_path"]).read_text(encoding="utf-8")
        rows = [row for row in artifact_rows(text) if row.get("round", "").lstrip("0") == str(round_id).lstrip("0")]
        if not rows:
            add(findings, "round-not-recorded", str(round_id), "没有该轮台账行；不能据此宣称本轮已清理", task=task)
        check_rows(root, rows, item, findings, True)
    return dict(result_view(findings), round=str(round_id), rows_checked=len(rows))


def check_workspace(root, *, closing=None, task=None, round_id=None, max_entries=2000):
    root = Path(root).resolve()
    if closing and task and closing.upper() != task.upper():
        raise ValueError("--task 与 --closing 必须指向同一任务")
    selected = (task or closing or "").upper() or None
    if round_id is not None and (not selected or closing or not str(round_id).isdigit() or int(round_id) < 1):
        raise ValueError("--round 须为正整数并搭配 --task；整案关闭不按轮次过滤")
    cfg = contract(root)
    findings, declared, ids, records = [], {}, [], []
    owned = set()
    budget = max_entries
    locations = task_locations(root, max_entries)
    candidates, _, discovery_issues = locations
    pending = cleanup_overview(root, max_entries, locations=locations)
    retired = set(pending["retired_paths"])
    ledgers = [(rel, path) for rel, path in candidates if rel not in retired]
    for label, path in change_ledgers(root, task_files=ledgers):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            discovery_issues.append((label, str(error)))
            add(findings, "unreadable-task-ledger", label, str(error))
            continue
        items = read_changes(text, label)
        if label.startswith("logic_changes/") and len(items) != 1:
            add(findings, "task-body-count", label, "每个任务文件必须只有一个活跃CHG")
        for item in items:
            records.append((label, text, item))
    # Check the requested task first; an unrelated large task cannot consume its scan budget.
    records.sort(key=lambda row: row[2]["id"] != selected)
    for label, text, item in records:
        ids.append(item["id"])
        requested_closure = closing and selected == item["id"]
        block = task_block(text, item["id"])
        if requested_closure:
            check_retirement(root, label, block, item["id"], findings)
        folders, task_owned, budget = check_task(
            root, label, block, item, cfg, findings, requested_closure or item.get("status") == "promoting", budget,
            check_entries=requested_closure,
        )
        owned.update(task_owned)
        for folder in folders:
            declared.setdefault(folder, []).append(item["id"])
    for folder, owners in declared.items():
        if len(owners) > 1:
            for owner in set(owners):
                add(findings, "shared-temp-directory", folder, "多个任务共享临时目录，无法唯一收尾", task=owner)
    duplicate = root / root.parent.name / root.name
    if duplicate.exists():
        add(findings, "suspected-duplicate-project-root", duplicate.relative_to(root).as_posix(),
            "存在重复根路径；核查来源/引用，不能凭名称自动删除", "warning")
    scratch = project_path(root, cfg["scratch_root"])
    if scratch.is_dir():
        owned.update(registered_worktrees(root, scratch))
        check_scratch(root, scratch, owned, findings, max_entries)
    findings.extend(pending["findings"])
    selected_pending = [f for f in pending["findings"] if f["task"] == selected] if selected else []
    retired_selection = bool(selected_pending) and selected not in ids and not discovery_issues
    if selected and (discovery_issues or (ids.count(selected) != 1 and not retired_selection)):
        add(findings, "closing-task-not-unique" if closing else "selected-task-not-unique", selected,
            "未能核实唯一任务正文或其待清理归属", task=selected)
    if closing and retired_selection:
        add(findings, "closing-cleanup-incomplete", selected_pending[0]["path"], "任务目录或登记仍待处置", task=selected)
    labels = {label for label, _, item in records if item["id"] == selected}
    task_findings = [f for f in findings if f["task"] == selected or (not f["task"] and f["path"] in labels)] if selected else []
    task_result = dict(result_view(task_findings), task=selected) if selected else None
    if task_result:
        task_result["pending_cleanup"] = {
            "cleanup_complete": ids.count(selected) == 1 and not (selected_pending or discovery_issues),
            "remaining_paths": remaining_cleanup_paths(root, selected_pending),
        }
    round_result = selected_round(root, records, selected, round_id) if round_id is not None else None
    if round_result and any(f["code"] in {"shared-temp-directory", "task-body-count", "selected-task-not-unique"}
                            for f in task_findings):
        round_result["ok"] = False
    global_result = result_view(findings)
    return {"project_root": root.as_posix(), "closing": closing, **global_result,
            "task_result": task_result, "round_result": round_result,
            "pending_cleanup": pending,
            "global_result": {"ok": global_result["ok"],
                              "counts": dict(Counter(f["severity"] for f in findings))},
            "other_findings": [f for f in findings if f not in task_findings] if selected else [],
            "selection_ok": (round_result or task_result or global_result)["ok"],
            "scope": "任务声明路径、临时根、独立任务目录与待清理区；遇到链接和扫描边界报告具体路径"}
