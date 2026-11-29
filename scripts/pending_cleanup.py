"""Read-only reconciliation of preserved task copies awaiting permitted cleanup."""

from collections import Counter, deque
import hashlib
from pathlib import Path
import re

from recall_common import CHANGE_ID_PATTERN, _table_rows_under_heading, registered_domains
from recall_audit.textutil import control_values
from task_context import classify, meaningful, read_changes, read_intake, unfenced
from workspace_paths import contract, field, project_path, linked, scan_entries, strict_task_candidates

PENDING_ROOT = "logic_version/pending_cleanup"
HEADING = "待清理文件"
COLUMNS = {"task_id", "original_path", "path", "archive", "sha256", "reason", "recorded_at", "exit_condition"}
ORDERED_COLUMNS = ("task_id", "original_path", "path", "archive", "sha256", "reason", "recorded_at", "exit_condition")
MAX_BODY = 2 * 1024 * 1024
SEAL = b"<!-- recall-cleanup-sha256:"
SEAL_LINE = re.compile(rb"\n<!-- recall-cleanup-sha256: ([0-9a-f]{64}) -->\n\Z")


def issue(findings, code, path, message, task="", severity="error"):
    findings.append(dict(code=code, path=path, message=message, task=task, severity=severity))


def read_body(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_BODY + 1)
    if len(data) > MAX_BODY:
        raise ValueError(f"{path} 超过 2 MiB 核验边界，须单独核对")
    return data


def sealed_line(label, body):
    digest = hashlib.sha256(label.encode("utf-8") + b"\0" + body).hexdigest().encode("ascii")
    return b"\n" + SEAL + b" " + digest + b" -->\n"


def unsealed(label, data):
    """A seal pins every original byte and the canonical relative path."""
    if SEAL not in data:
        return data, False
    match = SEAL_LINE.search(data)
    if not match or data.count(SEAL) != 1 or data[match.start():] != sealed_line(label, data[:match.start()]):
        raise ValueError("待清理标记与原正文内容或路径不符，恢复为活跃任务并重新核对")
    return data[:match.start()], True


def identity_counts(root, candidates):
    # Include physical ledgers, even those previously retired. Calling change_ledgers here
    # would hide the very duplicate we need to detect (and recurse through this module).
    paths = [("logic_change.md", root / "logic_change.md")]
    paths.extend((d.change.relative_to(root).as_posix(), d.change) for d in registered_domains(root) if d.change)
    counts = Counter()
    for label, path in paths + list(candidates):
        try:
            content = read_body(project_path(root, label)).decode("utf-8-sig")
        except FileNotFoundError:
            if (label, path) not in paths:
                raise ValueError(f"{label} 在核验中消失，请重试")
            continue
        for item in read_changes(content, label) + read_intake(content, label):
            counts[item["id"].upper()] += 1
    return counts


def delivery_reference(root, item, rows, cfg):
    value = item.get("cleanup_delivery", "").strip()
    if not meaningful(value) or any(c in value for c in "|\r\n"):
        raise ValueError("cleanup_delivery 须填写已交付文件的项目相对路径或 reply:已交付的具体答复")
    if value.startswith("reply:"):
        receipt = value[len("reply:"):].strip()
        if not meaningful(receipt) or receipt.lower() in {"todo", "...", "…", "待定"}:
            raise ValueError("reply: 后须填写已发送答复的具体结果")
        return value
    path = project_path(root, value)
    rel = path.relative_to(root).as_posix()
    excluded = ("logic_changes", "logic_version/working", PENDING_ROOT, cfg["scratch_root"], ".git", ".agents", ".codex")
    forbidden = [root / name for name in excluded]
    forbidden.extend(project_path(root, row["path"]) for row in rows if row.get("disposition") == "delete" and row.get("path"))
    if (rel == "logic_change.md" or rel.endswith("/logic_change.md") or
            any(path.is_relative_to(p) for p in forbidden)):
        raise ValueError(f"{rel} 是任务正文、临时或待删位置，请引用实际交付物")
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"未找到有内容的交付文件：{rel}")
    return value


def ordinary_task(root, label, data, counts):
    """Establish an ordinary personal closure independently of a VER or pending marker."""
    from workspace_check import artifact_rows, check_retirement, check_task, task_block

    text = data.decode("utf-8-sig")
    tasks = read_changes(text, label)
    if len(tasks) != 1 or read_intake(text, label) or counts[tasks[0]["id"]] != 1:
        raise ValueError("只处理全项目身份唯一且没有混合待办的独立 CHG 正文")
    item = tasks[0]
    metadata = re.split(r"^#{2,6}\s", task_block(text, item["id"]), maxsplit=1, flags=re.M)[0]
    controls = re.findall(r"^[ \t]*- ([\w-]+):[ \t]*([^\n]*)", metadata, re.M)
    if any(key in item and item[key] != value.strip().strip("`") for key, value in controls):
        raise ValueError("任务顶部有相互矛盾的字段，请先核实当前决定")
    mode = field((root / "logic_readme.md").read_text(encoding="utf-8"), "governance_mode")
    if mode != "personal" or item.get("governance_mode", mode) != "personal":
        raise ValueError("普通无 VER 退出只适用于个人任务")
    if (item.get("status") != "promoting" or item.get("effective") != "false"
            or item.get("cleanup_disposition") != "delete" or item.get("next_action") != "none"):
        raise ValueError("正文须声明 promoting、effective: false、cleanup_disposition: delete 和 next_action: none")
    if not all(meaningful(item.get(k, "")) for k in ("current_result", "decision_confirmed_by", "decision_confirmed_at")):
        raise ValueError("正文须有已交付结果和原任务的确认来源")
    group, reason = classify(item, counts)
    if group != "收尾":
        raise ValueError(reason)
    if (meaningful(item.get("questions_for_user", "")) or item.get("conflict_resolution") == "unresolved"
            or item.get("decision_gate") == "required" and item.get("decision_state") != "confirmed"
            or item.get("semantic_review_state") in {"pending", "failed"}):
        raise ValueError("仍有未决问题、冲突或未通过的审查，保留原正文")
    if (any(meaningful(item.get(k, "")) for k in ("reserved_version_id", "version_slug"))
            or item.get("history_retention", "none") != "none" or item.get("decision_record") == "required"):
        raise ValueError("任务已声明归档义务，应核实正式 VER")
    cfg = contract(root)
    delivery = delivery_reference(root, item, artifact_rows(text), cfg)
    records = project_path(root, "logic_version/records")
    if records.is_dir():
        for record in sorted(p for p in records.iterdir() if p.name.startswith("logic_version-") and p.suffix == ".md"):
            record = project_path(root, record.relative_to(root).as_posix())
            record_text = unfenced(read_body(record).decode("utf-8-sig"))
            if item["id"] in {field(record_text, k).upper() for k in ("change_id", "proposal_id")}:
                raise ValueError(f"{record.relative_to(root).as_posix()} 已绑定此任务，请核实草稿或定稿")
    findings = []
    block = task_block(text, item["id"])
    check_retirement(root, label, block, item["id"], findings)
    check_task(root, label, block, item, cfg, findings, True, 2000, check_entries=True)
    errors = [f'{f["path"]}：{f["message"]}' for f in findings if f["severity"] == "error"]
    if errors:
        raise ValueError("；".join(errors))
    extras = [p for p in project_path(root, label).parent.iterdir() if p.name != "logic_change.md"]
    if extras:
        raise ValueError(f"原目录仍含其他材料：{', '.join(p.relative_to(root).as_posix() for p in extras)}")
    return item["id"], delivery


def ordinary_row(label, task, delivery, digest, reason):
    return dict(task_id=task, original_path=label, path=label, archive="delivery:" + delivery,
                sha256=digest, reason=reason, recorded_at="原正文", exit_condition="允许删除后按原路径重试")


def check_ordinary(root, row, counts):
    label = row["original_path"]
    parts = label.split("/")
    if len(parts) != 3 or parts[0] != "logic_changes" or parts[-1] != "logic_change.md" or row["path"] != label:
        raise ValueError("普通任务须保留在独立正文原路径")
    data = read_body(project_path(root, label))
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError("正文 SHA256 已变，须重新核实，不能隐藏或删除更新后的任务")
    body, sealed = unsealed(label, data)
    task, delivery = ordinary_task(root, label, body, counts)
    if task != row["task_id"] or row["archive"] != "delivery:" + delivery:
        raise ValueError("待清理登记与任务身份或交付依据不符")
    return sealed


def verified_archive(root, row):
    archive = project_path(root, row["archive"])
    if archive.parent != root / "logic_version/records" or not re.fullmatch(r"logic_version-\d{8}-\d{3}-.+\.md", archive.name):
        raise ValueError("archive 须指向正式 records 决策文件")
    values = control_values(unfenced(archive.read_text(encoding="utf-8-sig")))
    immutable = [v.strip("`") for v in values.get("immutable", [])]
    status = [v.strip("`") for v in values.get("status", [])]
    if immutable != ["true"] or len(status) != 1 or status[0] not in {"effective", "rejected", "cancelled", "rolled-back"}:
        raise ValueError("归档须有唯一、有效的定稿及状态字段")
    links = {v.strip("`") for k in ("change_id", "proposal_id") for v in values.get(k, []) if meaningful(v)}
    if links != {row["task_id"].casefold()}:
        raise ValueError("归档须明确回链该 CHG，不能混用其他任务身份")
    return archive, status[0]


def check_copy(root, row, active_ids, findings):
    task, rel = row.get("task_id", ""), row.get("path", "")
    try:
        if not COLUMNS.issubset(row) or not all(meaningful(row.get(key, "")) for key in COLUMNS):
            raise ValueError("待清理行须完整登记来源、归档、指纹、原因、登记日期和退出条件")
        if not re.fullmatch(CHANGE_ID_PATTERN, task):
            raise ValueError("task_id 必须是有效 CHG-ID")
        expected = f"{PENDING_ROOT}/{task}/logic_change.md.txt"
        in_place = rel == row["original_path"]
        if not in_place and rel != expected:
            raise ValueError(f"待清理路径须为原正文或 {expected}")
        original = project_path(root, row["original_path"])
        parts = original.relative_to(root).parts
        if len(parts) != 3 or parts[0] != "logic_changes" or parts[-1] != "logic_change.md":
            raise ValueError("仅接受已结束任务的独立正文，不能移入规则、业务数据或整个目录")
        parked = project_path(root, rel)
        verified_archive(root, row)
        if (not in_place and original.exists()) or task.upper() in {t.upper() for t in active_ids}:
            raise ValueError("原正文或同 ID 活跃任务仍在；复制不算移动完成")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", row["sha256"]):
            raise ValueError("sha256 必须为登记时原文件的完整指纹")
        if not parked.is_file():
            raise ValueError("登记的待清理副本不存在；核实实际处置后更新清单")
        if parked.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("任务副本超过2MiB核验边界，需人工复核，未宣称保全通过")
        data = parked.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"].lower():
            raise ValueError("待清理副本与移动前指纹不符")
        body = data.decode("utf-8-sig")
        identities = [item["id"] for item in read_changes(body, rel)]
        if identities != [task.upper()] or read_intake(body, rel):
            raise ValueError("副本任务身份不符")
    except (ValueError, OSError, UnicodeError) as error:
        issue(findings, "invalid-pending-cleanup", rel, str(error), task)
        return
    message = "已归档正文原位待清理，已退出活跃队列；执行策略允许后可删除" if in_place else "已保全移动并退出活跃队列；仍待实际删除，移动不等于清理完成"
    issue(findings, "pending-cleanup", rel, message, task, "warning")


def pending_rows(root):
    index = project_path(root, "logic_version/index.md")
    return _table_rows_under_heading(unfenced(index.read_text(encoding="utf-8-sig")), HEADING) if index.is_file() else []


def inspect_receipts(root, candidates, active_ids=(), discovery_complete=True):
    rows = []
    findings, retired = [], set()
    complete = discovery_complete
    try:
        rows.extend(pending_rows(root))
    except (OSError, ValueError) as error:
        issue(findings, "incomplete-pending-cleanup-scan", "logic_version/index.md", str(error))
        complete = False
    indexed_sources = {row.get("original_path") for row in rows}
    for label, path in candidates:
        try:
            data = read_body(path)
        except (OSError, ValueError) as error:
            issue(findings, "incomplete-pending-cleanup-scan", label, str(error))
            complete = False
            continue
        if SEAL not in data:
            if label not in indexed_sources and b"cleanup_disposition" in data:
                try:
                    changes = read_changes(data.decode("utf-8-sig"), label)
                    for item in changes:
                        if item.get("cleanup_disposition") == "delete":
                            issue(findings, "declared-pending-cleanup", label,
                                  "正文已声明待删、尚未核验登记；任务保持活跃", item["id"], "warning")
                except UnicodeError as error:
                    issue(findings, "incomplete-pending-cleanup-scan", label, str(error))
                    complete = False
            continue
        try:
            body, _ = unsealed(label, data)
            tasks = read_changes(body.decode("utf-8-sig"), label)
            if len(tasks) != 1:
                raise ValueError("带待清理标记的正文不是单一 CHG")
            item = tasks[0]
            rows.append(ordinary_row(label, item["id"], item.get("cleanup_delivery", ""),
                                     hashlib.sha256(data).hexdigest(), "正文原位待删"))
        except (ValueError, OSError) as error:
            issue(findings, "invalid-pending-cleanup", label, str(error))
    if not rows:
        return rows, findings, retired
    if complete:
        try:
            counts = identity_counts(root, candidates)
        except (OSError, ValueError) as error:
            issue(findings, "incomplete-pending-cleanup-scan", "logic_changes", str(error))
            complete = False
    if not complete:
        for row in rows:
            issue(findings, "incomplete-pending-cleanup-scan", row.get("path", ""),
                  "任务目录或登记未完整核实，不能认定该正文退出", row.get("task_id", ""))
        return rows, findings, retired
    duplicates = {key: Counter(row.get(key, "") for row in rows) for key in ("task_id", "path", "original_path")}
    for key, values in duplicates.items():
        for value, count in values.items():
            if count > 1:
                issue(findings, "duplicate-pending-cleanup", value, f"待清理清单重复 {key}")
    for row in rows:
        task, path = row.get("task_id", ""), row.get("path", "")
        try:
            project_path(root, path).stat()
        except FileNotFoundError:
            issue(findings, "pending-cleanup-index", "logic_version/index.md",
                  f"{path} 已移除，核实正式依据及原目录后核销该行", task, "warning")
        except (ValueError, OSError):
            pass  # The receipt validation below names the invalid or unreadable path.
        if any(duplicates[k][row.get(k, "")] > 1 for k in duplicates):
            continue
        in_place = path == row.get("original_path")
        if counts[task.upper()] > (1 if in_place else 0):
            issue(findings, "invalid-pending-cleanup", path, "另有同 ID 正文或待办，不能退出任务", task)
            continue
        if row.get("archive", "").startswith("delivery:"):
            try:
                if not COLUMNS.issubset(row) or not all(meaningful(row.get(key, "")) for key in COLUMNS):
                    raise ValueError("普通任务待清理登记不完整")
                check_ordinary(root, row, counts)
            except (ValueError, OSError) as error:
                issue(findings, "invalid-pending-cleanup", path, str(error), task)
            else:
                retired.add(path)
                issue(findings, "pending-cleanup", path, "已交付正文原位待删；允许删除后按原路径重试", task, "warning")
        else:
            verification = []
            check_copy(root, row, active_ids, verification)
            findings.extend(verification)
            if in_place and verification and all(f["severity"] != "error" for f in verification):
                retired.add(path)
    return rows, findings, retired


def retired_task_paths(root, candidates=None):
    """Suppress only uniquely identified bodies with a still-valid closure receipt."""
    root = Path(root).resolve()
    try:
        candidates = list(strict_task_candidates(root) if candidates is None else candidates)
        return inspect_receipts(root, candidates)[2]
    except (ValueError, OSError):
        return set()


def scan_pending(root, base, budget, findings):
    queue, files = deque([base]), set()
    empty, inspected, occupied = set(), set(), set()
    while queue and budget > 0:
        folder = queue.popleft()
        rel_folder = folder.relative_to(root).as_posix()
        try:
            entries, truncated = scan_entries(folder, budget)
        except OSError as error:
            issue(findings, "incomplete-pending-cleanup-scan", rel_folder, str(error))
            occupied.update((folder, folder.parent))
            continue
        inspected.add(folder)
        budget -= len(entries)
        if truncated:
            issue(findings, "incomplete-pending-cleanup-scan", rel_folder, "待清理扫描预算截断")
            occupied.add(folder)
        if not entries and not truncated:
            empty.add(folder)
        for entry in entries:
            path = Path(entry.path)
            rel = path.relative_to(root).as_posix()
            try:
                if linked(path):
                    issue(findings, "invalid-pending-cleanup", rel, "待清理区不能通过链接指向其他位置")
                    occupied.add(folder)
                elif entry.is_dir(follow_symlinks=False):
                    queue.append(path)
                else:
                    files.add(rel)
                    occupied.add(folder)
            except OSError as error:
                issue(findings, "incomplete-pending-cleanup-scan", rel, str(error))
                occupied.add(folder)
    for folder in queue:
        issue(findings, "incomplete-pending-cleanup-scan", folder.relative_to(root).as_posix(), "待清理扫描预算用尽")
        occupied.update((folder, folder.parent))
    for folder in sorted(inspected, key=lambda p: (-len(p.parts), p.as_posix())):
        if folder in occupied:
            occupied.add(folder.parent)
            continue
        detail = "待清理空目录" if folder in empty else "仅余空子目录，清理后复核本目录"
        issue(findings, "empty-pending-cleanup", folder.relative_to(root).as_posix(), detail, severity="warning")
    return files


def check_pending_cleanup(root, active_ids=(), max_entries=2000, *, candidates=None, discovery_complete=True):
    root, findings = Path(root).resolve(), []
    rows, retired = [], set()
    try:
        candidates = list(strict_task_candidates(root) if candidates is None else candidates)
        rows, findings, retired = inspect_receipts(root, candidates, active_ids, discovery_complete)
    except (ValueError, OSError) as error:
        name = Path(error.filename) if isinstance(error, OSError) and error.filename else None
        label = name.relative_to(root).as_posix() if name and name.is_relative_to(root) else "logic_changes"
        issue(findings, "incomplete-pending-cleanup-scan", label, str(error))
    base_exists = False
    try:
        base = project_path(root, PENDING_ROOT)
        base_exists = base.exists()
        if base_exists and not base.is_dir():
            raise ValueError("待清理根必须是目录")
        actual = scan_pending(root, base, max_entries, findings) if base_exists else set()
        for rel in sorted(actual - {row.get("path") for row in rows}):
            issue(findings, "unlisted-pending-cleanup", rel, "待清理区有未登记文件，不能静默隐藏")
    except (ValueError, OSError) as error:
        issue(findings, "invalid-pending-cleanup", PENDING_ROOT, str(error))
    return {"items": rows, "findings": findings, "count": len(rows), "retired_paths": sorted(retired),
            "cleanup_complete": discovery_complete and not rows and not findings and not base_exists}
