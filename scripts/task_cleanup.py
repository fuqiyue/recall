"""Preview or retry the removal of one independently identified, completed task."""

import argparse
import hashlib
import json
import os
import re
from datetime import date
from pathlib import Path

from pending_cleanup import (
    COLUMNS, HEADING, ORDERED_COLUMNS, PENDING_ROOT, check_copy, check_ordinary, delivery_reference,
    identity_counts, ordinary_row, ordinary_task, pending_rows,
    read_body, sealed_line, unsealed, verified_archive,
)
from recall_audit.textutil import cell_link_target
from recall_common import CHANGE_ID_RE, _table_rows_under_heading, find_project_root
from task_context import meaningful, unfenced
from workspace_paths import contract, project_path, strict_task_candidates


def target_body(root, target):
    path = project_path(root, target)
    parts = path.relative_to(root).parts
    if len(parts) == 2 and parts[0] == "logic_changes":
        path = project_path(root, path.relative_to(root).as_posix() + "/logic_change.md")
    elif len(parts) != 3 or parts[0] != "logic_changes" or parts[2] != "logic_change.md":
        raise ValueError("目标须为 logic_changes 下独立任务的精确目录或 logic_change.md")
    if any(c in path.relative_to(root).as_posix() for c in "*?|\r\n"):
        raise ValueError("任务路径须为可登记的精确名称")
    return path


def register_match(root, original):
    rows = pending_rows(root)
    matches = [r for r in rows if r.get("original_path") == original]
    if len(matches) > 1:
        raise ValueError("同一原路径有多条待清理登记，须核实")
    if not matches:
        return None
    row = matches[0]
    if not COLUMNS.issubset(row) or not all(meaningful(row[k]) for k in COLUMNS):
        raise ValueError("待清理登记字段不完整")
    if any(sum(r.get(k) == row[k] for r in rows) != 1 for k in ("task_id", "path")):
        raise ValueError("待清理登记身份或路径重复")
    if not CHANGE_ID_RE.fullmatch(row["task_id"]) or not re.fullmatch(r"[a-fA-F0-9]{64}", row["sha256"]):
        raise ValueError("待清理登记的任务身份或原指纹无效")
    return row


def edit_table(text, old, new):
    """Change one row of the existing index without normalizing surrounding prose or CRLF."""
    lines = text.splitlines(keepends=True)
    clean = unfenced(text).splitlines()
    headings = [i for i, line in enumerate(clean) if re.fullmatch(r"##[ \t]+" + HEADING + r"[ \t]*", line)]
    nl = "\r\n" if "\r\n" in text else "\n"
    if not headings and new is not None:
        addition = "## " + HEADING + nl * 2 + "| " + " | ".join(ORDERED_COLUMNS) + " |" + nl
        addition += "|" + "|".join("---" for _ in ORDERED_COLUMNS) + "|" + nl
        addition += "| " + " | ".join(new[c] for c in ORDERED_COLUMNS) + " |" + nl
        updated = text + nl * 2 + addition
        if _table_rows_under_heading(unfenced(updated), HEADING) != [new]:
            raise ValueError("旧索引的标题或代码围栏使待清理表无法唯一定位")
        return updated
    if len(headings) != 1:
        raise ValueError("无法唯一定位历史索引的待清理表")
    start = headings[0] + 1
    end = next((i for i in range(start, len(clean)) if re.match(r"^#{1,6}\s", clean[i])), len(clean))
    header = next((i for i in range(start, end) if clean[i].lstrip().startswith("|")), -1)
    if header < 0 or header + 1 >= end:
        raise ValueError("现有待清理表缺少表头，保留原索引")
    columns = [c.strip() for c in clean[header].strip().strip("|").split("|")]
    if set(columns) != COLUMNS or len(columns) != len(COLUMNS) or not re.fullmatch(r"[|\s:-]+", clean[header + 1]):
        raise ValueError("待清理表的列不明确，保留原索引")
    stop = header + 2
    match = None
    while stop < end and clean[stop].strip().startswith("|"):
        cells = [c.strip() for c in clean[stop].strip().strip("|").split("|")]
        if len(cells) != len(columns):
            raise ValueError("待清理表行列不齐，保留原索引")
        row = dict(zip(columns, cells))
        if old and row == old:
            if match is not None:
                raise ValueError("待清理登记重复")
            match = stop
        if new and any(row[k] == new[k] for k in ("task_id", "original_path", "path")):
            raise ValueError("待清理登记已变化，请重新核对")
        stop += 1
    if old:
        if match is None:
            raise ValueError("待清理登记已变化，请重新核对")
        del lines[match]
    if new:
        if not lines[stop - 1].endswith(("\r", "\n")):
            lines[stop - 1] += nl
        lines.insert(stop, "| " + " | ".join(new[c] for c in columns) + " |" + nl)
    return "".join(lines)


def update_register(root, *, old=None, new=None):
    from recall_common import update_locked_file
    index = project_path(root, "logic_version/index.md")
    def edit(data):
        encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
        return edit_table(data.decode(encoding), old, new).encode(encoding)
    update_locked_file(index, edit)


def seal_body(root, label, data):
    path = project_path(root, label)
    if path.stat().st_nlink > 1:
        raise ValueError("正文有其他硬链接，不能在原文追加标记")
    with path.open("r+b") as stream:
        if stream.read(len(data) + 1) != data:
            raise ValueError("正文已变化，取消登记")
        stream.write(sealed_line(label, data))
        stream.flush()
        os.fsync(stream.fileno())


def indexed_archive(root, row):
    """An irreversible removal needs the VER's own index entry as well as the pending receipt."""
    from compact_history import lines_with_context
    from validate import VER_ROW_RE
    archive, status = verified_archive(root, row)
    id_part = "-".join(archive.name.split("-")[1:3])
    identity = "VER-" + id_part
    if sum(p.name.startswith("logic_version-" + id_part + "-") and p.suffix == ".md" for p in archive.parent.iterdir()) != 1:
        raise ValueError(f"正式记录 {identity} 的文件身份不唯一")
    text = project_path(root, "logic_version/index.md").read_text(encoding="utf-8-sig")
    matches = []
    for _, _, line, _, columns, cells in lines_with_context(text):
        if not columns or columns[0] != "version_id" or len(cells) != len(columns):
            continue
        match = VER_ROW_RE.match(line.strip())
        if not match or match[1] != identity:
            continue
        path_key = next((key for key in ("path", "record") if key in columns), None)
        if path_key is None:
            continue
        raw = cells[columns.index(path_key)].strip("` ")
        target = (cell_link_target(raw) or raw).replace("\\", "/")
        if not target.startswith("logic_version/"):
            target = "logic_version/" + target
        correct_path = project_path(root, target) == archive
        correct_status = "status" not in columns or cells[columns.index("status")].strip("` ").casefold() == status
        matches.append(correct_path and correct_status)
    if matches != [True]:
        raise ValueError(f"须在 logic_version/index.md 的版本表核实 {identity} 的唯一记录路径及状态")


def verified_missing_copy(root, row, counts):
    """A previous write can remove the file and stop at its directory or the index."""
    task, label = row["task_id"], row["original_path"]
    if counts[task.upper()]:
        raise ValueError("现有同 ID 正文/待办，须核实身份后再处理登记")
    if row["archive"].startswith("delivery:"):
        if row["path"] != label:
            raise ValueError("普通待清理登记须在原路径")
        delivery = row["archive"][len("delivery:"):]
        delivery_reference(root, {"cleanup_delivery": delivery}, [], contract(root))
        return


def problem(result, label, message):
    item = dict(path=label, reason=str(message))
    if item not in result["remaining"]:
        result["remaining"].append(item)


def remove_directory(root, path, result, write, *, shared=False):
    label = path.relative_to(root).as_posix()
    try:
        path = project_path(root, label)
        entries = list(path.iterdir())
        if entries:
            if not shared:
                for child in sorted(entries):
                    problem(result, child.relative_to(root).as_posix(), "仍在原目录，须核实其归属")
                problem(result, label, "目录仍含文件或子目录")
            return shared
        if write:
            path.rmdir()
            result["deleted"].append(label)
        else:
            problem(result, label, "待删除的空目录")
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        problem(result, label, error)
        return False
    return True


def plan_body(root, original, row, result):
    task, delivery = "", ""
    label = row["path"] if row else original
    if row and label not in {original, f"{PENDING_ROOT}/{row['task_id']}/logic_change.md.txt"}:
        raise ValueError("待清理副本未位于登记的原路径或专属暂存目录")
    if row and not row["archive"].startswith("delivery:"):
        indexed_archive(root, row)
    path = project_path(root, label)
    try:
        data = read_body(path)
    except FileNotFoundError:
        if row:
            verified_missing_copy(root, row, identity_counts(root, strict_task_candidates(root)))
        return label, None, ""
    counts = identity_counts(root, strict_task_candidates(root))
    if row:
        task = row["task_id"]
        if counts[task.upper()] > (1 if label == original else 0):
            raise ValueError("有其他同 ID 的正文或待办，不能删除")
        if row["archive"].startswith("delivery:"):
            if check_ordinary(root, row, counts):
                raise ValueError("正文和历史索引重复登记待清理，须先核实")
        else:
            findings = []
            check_copy(root, row, (), findings)
            if any(f["severity"] == "error" for f in findings):
                raise ValueError("；".join(f["message"] for f in findings))
        result["retired"] = True
    else:
        body, sealed = unsealed(label, data)
        task, delivery = ordinary_task(root, label, body, counts)
        result["retired"] = sealed
    result["task_id"] = task
    return label, data, delivery


def remember_denial(root, label, data, delivery, denial, result):
    if result["retired"]:
        return
    try:
        seal_body(root, label, data)
        if read_body(project_path(root, label)) != data + sealed_line(label, data):
            raise ValueError("写后复核正文和标记失败")
        result["retired"] = True
        return
    except (OSError, ValueError) as error:
        seal_error = error
    try:
        if read_body(project_path(root, label)) != data:
            raise ValueError("正文已变化，不能登记先前的指纹")
        reason = str(denial).replace("|", "&#124;").replace("\r", " ").replace("\n", " ")
        row = ordinary_row(label, result["task_id"], delivery, hashlib.sha256(data).hexdigest(), reason)
        row["recorded_at"] = date.today().isoformat()
        update_register(root, new=row)
        if register_match(root, label) != row:
            raise ValueError("登记写后复核失败")
        check_ordinary(root, row, identity_counts(root, strict_task_candidates(root)))
        result["retired"] = True
    except (OSError, ValueError) as error:
        problem(result, label, f"原文未能标记：{seal_error}")
        problem(result, "logic_version/index.md", f"未能完成待清理登记：{error}")


def cleanup(root, target, write=False):
    root = Path(root).resolve()
    result = dict(target=str(target), task_id="", state="blocked", cleanup_complete=False, retired=False,
                  deleted=[], remaining=[])
    directory_ready = True
    try:
        if not (root / "logic_readme.md").is_file():
            raise ValueError("项目缺少 logic_readme.md")
        source = target_body(root, target)
        original = source.relative_to(root).as_posix()
        result["target"] = original
        try:
            row = register_match(root, original)
        except (ValueError, OSError) as error:
            problem(result, "logic_version/index.md", error)
            if source.exists():
                problem(result, original, "待清理登记尚未核实，保留原正文")
            return result
        if row:
            result["task_id"] = row["task_id"]
        label, data, delivery = plan_body(root, original, row, result)
        if data is not None:
            if not write:
                problem(result, label, "已核实待删除的任务正文")
                result["state"] = "ready"
                return result
            path = project_path(root, label)
            if read_body(path) != data:
                raise ValueError("正文已变化，取消删除")
            try:
                path.unlink()
                result["deleted"].append(label)
            except FileNotFoundError:
                pass
            except OSError as error:
                problem(result, label, error)
                problem(result, path.parent.relative_to(root).as_posix(), "目录仍含待删除正文")
                if not row:
                    remember_denial(root, label, data, delivery, error, result)
        if not result["remaining"]:
            result["retired"] = True
            if label != original:
                directory_ready = remove_directory(root, project_path(root, label).parent, result, write)
            if not remove_directory(root, source.parent, result, write):
                directory_ready = False
            if label != original:
                if not remove_directory(root, project_path(root, PENDING_ROOT), result, write, shared=True):
                    directory_ready = False
            if row and not result["remaining"] and write:
                try:
                    update_register(root, old=row)
                except (OSError, ValueError) as error:
                    problem(result, "logic_version/index.md", error)
        if result["retired"]:
            try:
                from task_context import refresh_cleanup_bulletin
                if refresh_cleanup_bulletin(root, original, write=write) and not write:
                    problem(result, "logic_change.md", "待更新根公报中的原任务行")
            except (OSError, ValueError) as error:
                problem(result, "logic_change.md", error)
        if row and not write and data is None:
            problem(result, "logic_version/index.md", "正文已移除，待核销登记")
        result["cleanup_complete"] = not result["remaining"]
        if result["cleanup_complete"]:
            result["state"] = "complete"
        elif write:
            result["state"] = "pending" if result["retired"] else "blocked"
        elif directory_ready:
            result["state"] = "ready"
    except (OSError, ValueError) as error:
        problem(result, result["target"], error)
    return result


def main(args=None):
    parser = argparse.ArgumentParser(description="核验并重试一项已交付任务的正文或空目录清理")
    parser.add_argument("target", help="原独立任务目录或正文的项目相对路径")
    parser.add_argument("--project", help="项目根（须含 logic_readme.md）")
    parser.add_argument("--write", action="store_true", help="实际删除已核实正文及空目录，并更新相应登记")
    parser.add_argument("--json", action="store_true")
    options = parser.parse_args(args)
    result = cleanup(Path(options.project) if options.project else find_project_root(), options.target, options.write)
    if options.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("清理完成" if result["cleanup_complete"] else "清理未完成" if options.write else "只读清理预览")
        for label in result["deleted"]:
            print(f"  已删除 {label}")
        for item in result["remaining"]:
            print(f'  {item["path"]}：{item["reason"]}')
    return 0 if result["state"] in {"ready", "complete"} else 1
