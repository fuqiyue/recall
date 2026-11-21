"""Reconcile task artifact ledgers with real files, including Git-ignored files."""

from collections import Counter, deque
from pathlib import Path
import re

from recall_common import CHANGE_ID_PATTERN, _table_rows_under_heading, change_ledgers, git_output
from task_context import meaningful, read_changes, unfenced
from workspace_paths import contract, field, linked, project_path, scan_entries, split_paths
from pending_cleanup import check_pending_cleanup


RETAINABLE_KINDS = {"deliverable", "runtime-data", "evidence"}


def artifact_rows(text):
    return _table_rows_under_heading(unfenced(text), "工作区产物台账")


def has_artifact_table(text):
    section = re.search(r"^#{2,6} 工作区产物台账\s*\n(.*?)(?=^#{1,6} |\Z)", unfenced(text), re.M | re.S)
    if not section:
        return False
    header = next((line for line in section.group(1).splitlines() if line.strip().startswith("|")), "")
    columns = [c.strip() for c in header.strip().strip("|").split("|")]
    return len(columns) == len(set(columns)) and set([
        "path", "artifact_kind", "disposition", "reason", "cleaned_at"]).issubset(columns)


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


def check_task(root, label, text, item, cfg, findings, closing, budget):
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
    for label, path in change_ledgers(root):
        text = path.read_text(encoding="utf-8")
        items = read_changes(text, label)
        if label.startswith("logic_changes/") and len(items) != 1:
            add(findings, "task-body-count", label, "每个任务文件必须只有一个活跃CHG")
        for item in items:
            records.append((label, text, item))
    # Check the requested task first; an unrelated large task cannot consume its scan budget.
    records.sort(key=lambda row: row[2]["id"] != selected)
    for label, text, item in records:
        ids.append(item["id"])
        is_closing = (closing and selected == item["id"]) or item.get("status") == "promoting"
        folders, task_owned, budget = check_task(
            root, label, task_block(text, item["id"]), item, cfg, findings, is_closing, budget
        )
        owned.update(task_owned)
        for folder in folders:
            declared.setdefault(folder, []).append(item["id"])
    for folder, owners in declared.items():
        if len(owners) > 1:
            for owner in set(owners):
                add(findings, "shared-temp-directory", folder, "多个任务共享临时目录，无法唯一收尾", task=owner)
    if selected and ids.count(selected) != 1:
        add(findings, "closing-task-not-unique" if closing else "selected-task-not-unique", selected,
            "核对需要唯一存在的活跃任务", task=selected)
    duplicate = root / root.parent.name / root.name
    if duplicate.exists():
        add(findings, "suspected-duplicate-project-root", duplicate.relative_to(root).as_posix(),
            "存在重复根路径；核查来源/引用，不能凭名称自动删除", "warning")
    scratch = project_path(root, cfg["scratch_root"])
    if scratch.is_dir():
        owned.update(registered_worktrees(root, scratch))
        check_scratch(root, scratch, owned, findings, max_entries)
    pending = check_pending_cleanup(root, ids, max_entries)
    findings.extend(pending["findings"])
    labels = {label for label, _, item in records if item["id"] == selected}
    task_findings = [f for f in findings if f["task"] == selected or (not f["task"] and f["path"] in labels)] if selected else []
    task_result = dict(result_view(task_findings), task=selected) if selected else None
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
            "scope": "任务声明路径与临时根；不依赖Git忽略规则，不自动删除，不扫描全量数据"}
