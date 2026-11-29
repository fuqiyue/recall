#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Preview and retire recoverable Recall decision records in a governed project."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import sys
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history_consumers import current_document_evidence, markdown_link_targets, project_document_consumers
from history_recovery import find_recoverable_records
from history_transaction import STAGING, inspect_transaction_paths, resume_finished, staged_transaction
from pending_cleanup import inspect_receipts
from recall_common import (change_ledgers, find_project_root, force_utf8_output, read_local_git,
                           registered_domains, update_locked_file)
from recall_audit.constants import CODE_SPAN_RE
from recall_audit.textutil import change_blocks, control_values, strip_code_segments
from record_context import RECORD_NAME_RE, version_record_state
from task_context import read_changes, unfenced
from workspace_paths import linked, project_path, strict_task_candidates


LINK = re.compile(r"\[(?P<label>(?:\\.|[^\\\[\]\n]|\[[^]\n]*\])*)\]"
                  r"\((?P<target>(?:\\.|[^\\()\n]|\((?:\\.|[^\\()\n])*\))+)\)")
REFERENCE_LINK = re.compile(r"^\s{0,3}\[[^]\n]+\]:\s*(?P<target><[^>\n]+>|\S+)", re.M)
VERSION = re.compile(r"\b(?:VER-|logic_version-)(\d{8}-\d{3})\b", re.I)
RAW_FILE = re.compile(r"logic_version-(\d{8}-\d{3})-[^\s`|<>()\]]+?\.md\b", re.I)
GIT_OBJECT = re.compile(r"`[0-9a-f]{40,64}:[^`\n]+`", re.I)
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*$")
RULE_ID = re.compile(r"RULE-\d{3}")
TRACE_TITLE = re.compile(r"(?<![不非])仅(?:供|作|用于)?追溯|(?<![不非])仅供历史查阅|trace[- ]only|history[- ]only", re.I)
CURRENT_INDEX = re.compile(r"有效决策索引|现行决策索引|current decisions", re.I)
SCOPE = "compact 只整理规范决策记录及受管索引。核对报告的原件和入口在所属任务中处置。"


def record_id(name):
    match = RECORD_NAME_RE.fullmatch(name)
    return f"VER-{match[1]}-{match[2]}"


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass
class CompactPlan:
    root: Path
    keep_per_rule: int
    readmes: tuple[Path, ...]
    retained: tuple[str, ...]
    removed: tuple[str, ...]
    readme_updates: tuple[tuple[Path, str], ...]
    index_update: str
    reasons: dict[str, list[str]]
    blocked: dict[str, list[str]]
    process_reports: dict[str, dict]
    after_source_cleanup: dict[str, list[str]]
    recovery_commits: dict[str, str]
    fingerprints: dict[Path, str]
    exit_groups: tuple[tuple[str, ...], ...]
    trace_locators: dict[str, str]

    @property
    def exit_candidates(self):
        return set(self.removed).union(self.after_source_cleanup)


class References:
    """Identify local records without interpreting a remote URL as a project file."""

    def __init__(self, root, paths):
        self.root = root
        self.paths = paths
        self.by_path = {path: name for name, path in paths.items()}
        self.by_id = defaultdict(set)
        for name in paths:
            self.by_id[record_id(name)].add(name)

    def matches(self, text, pattern=VERSION):
        names = set()
        for match in pattern.finditer(GIT_OBJECT.sub("", text)):
            names.update(self.by_id.get("VER-" + match[1], ()))
        return names

    def local_link(self, link, doc):
        return self.local_target(link["target"], doc)

    def local_target(self, destination, doc):
        raw = destination.strip()
        if raw.startswith("<") and ">" in raw:
            raw = raw[1:raw.index(">")]
        else:
            raw = re.sub(r"""\s+(?:"[^"]*"|'[^']*'|\([^()]*\))$""", "", raw)
        target = unquote(re.split(r"[?#]", raw, maxsplit=1)[0])
        if not target or target.startswith(("//", "\\\\")):
            return None
        if re.match(r"^[\w.+-]+:", target) and not re.match(r"^[A-Za-z]:[/\\]", target):
            return None
        target = re.sub(r"\\([() ])", r"\1", target)
        path = Path(os.path.normpath(doc.parent / target.replace("\\", "/")))
        if target.startswith("/logic_version/records/"):
            path = self.root / target.lstrip("/")
        return self.by_path.get(path)

    def links(self, text, doc):
        return {name for pattern in (LINK, REFERENCE_LINK) for match in pattern.finditer(strip_code_segments(text))
                if (name := self.local_link(match, doc))}

    def clickable_records(self, text, doc):
        return {name for target in markdown_link_targets(text, include_trace=True)
                if (name := self.local_target(target, doc))}

    def scan(self, text, doc, *, ids=True):
        names = self.links(text, doc)
        # Link labels and destinations outside this project cannot own its records.
        names.update(self.matches(REFERENCE_LINK.sub("", LINK.sub("", text)), VERSION if ids else RAW_FILE))
        return names


def read_document(root, path, fingerprints):
    safe = project_path(root, path.relative_to(root).as_posix())
    if not safe.is_file():
        raise ValueError(f"缺少可核对的文档：{safe.relative_to(root)}")
    data = safe.read_bytes()
    fingerprints[path] = digest(data)
    return data.decode("utf-8")


def current_sources(root):
    readmes = [project_path(root, "logic_readme.md")]
    for domain in registered_domains(root):
        readmes.append(project_path(root, domain.readme.relative_to(root).as_posix()))
        if domain.change:
            project_path(root, domain.change.relative_to(root).as_posix())
    project_path(root, "logic_change.md")
    project_path(root, "logic_changes")
    project_path(root, "logic_version/index.md")
    ledgers = [project_path(root, label) for label, _ in change_ledgers(root)]
    # Conventional documents missing from the registry may have live links.
    # Leave their content alone and surface those dependencies for review.
    unknown = []
    directory = project_path(root, "logic_domains")
    if directory.is_dir():
        for entry in directory.iterdir():
            if linked(entry):
                raise ValueError(f"无法核对存在链接的领域目录：{entry.relative_to(root)}")
            path = entry / "logic_readme.md"
            if path.is_file() and path not in readmes:
                unknown.append(path)
    decisions = project_path(root, "logic_version/decisions")
    if decisions.is_dir():
        unknown.extend(decisions.glob("*.md"))
    return tuple(dict.fromkeys(readmes)), sorted(set(ledgers)), sorted(unknown)


def record_paths(root):
    folder = project_path(root, "logic_version/records")
    if not folder.is_dir():
        return {}
    return {p.name: p for p in sorted(folder.iterdir()) if RECORD_NAME_RE.fullmatch(p.name)}


def lines_with_context(text):
    """Yield original text, visible content, heading context and current table columns."""
    headings, columns = [], []
    visible = unfenced(text).split("\n")
    for number, original in enumerate(text.splitlines(keepends=True), 1):
        line = visible[number - 1]
        if number == 1:
            line = line.removeprefix("\ufeff")
        heading = HEADING.match(line)
        if heading:
            level, title = len(heading[1]), heading[2]
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, title))
        cells = [v.strip() for v in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if not cells:
            columns = []
        elif cells[0] in {"rule_id", "version_id", "task_id", "change_id"}:
            columns = cells
        context = " / ".join(title for _, title in headings)
        yield number, original, line, context, columns, cells


def rule_cell(refs, path, columns, cells, keep):
    if not (cells and RULE_ID.fullmatch(cells[0]) and "决策记录" in columns and len(columns) == len(cells)):
        return None
    column = columns.index("决策记录")
    cell = cells[column]
    links = list(LINK.finditer(cell))
    names = [refs.local_link(link, path) for link in links]
    if not links or not all(names) or not re.fullmatch(r"[\s；;，,、·]*", LINK.sub("", cell)):
        return None
    selected = set(sorted(set(names), reverse=True)[:keep])
    return column, links, names, selected


def standard_index_row(refs, path, columns, cells):
    if not (cells and len(cells) == len(columns) and columns[0] == "version_id"
            and {"date", "status", "summary"}.issubset(columns)):
        return None
    path_column = next((columns.index(key) for key in ("path", "record") if key in columns), None)
    if path_column is None:
        return None
    # Preserve a project's extra columns or hand-written links for individual review.
    standard = {"version_id", "version_slug", "date", "status", "affected_scopes", "linked_rule_ids",
                "confirmed_revision", "summary", "path", "record"}
    if not set(columns).issubset(standard):
        return None
    candidate = refs.scan(cells[0], path)
    record = refs.scan(cells[path_column], path)
    if len(candidate) != 1 or candidate != record:
        return None
    name = next(iter(record))
    return name if all(refs.local_link(m, path) == name for cell in cells for m in LINK.finditer(cell)) else None


class Retention:
    def __init__(self, refs):
        self.refs = refs
        self.reasons = defaultdict(set)
        self.blocked = defaultdict(set)
        self.edges = defaultdict(dict)

    def keep(self, names, reason, *, review=False):
        for name in names:
            self.reasons[name].add(reason)
            if review:
                self.blocked[name].add(reason)

    def propagate(self):
        queue = deque(self.reasons)
        seen = set()
        while queue:
            source = queue.popleft()
            if source in seen:
                continue
            seen.add(source)
            for target, reason in self.edges[source].items():
                self.reasons[target].add(f"{reason} {record_id(source)}")
                queue.append(target)


def inspect_records(root, refs, state, controls, fingerprints):
    for name, path in refs.paths.items():
        if linked(path) or not path.is_file():
            state.keep([name], "不是项目内的普通文件", review=True)
            continue
        try:
            text = unfenced(read_document(root, path, fingerprints))
        except UnicodeDecodeError:
            state.keep([name], "记录无法按 UTF-8 核对", review=True)
            continue
        fields = control_values(text)
        identity = record_id(name)
        if len(refs.by_id[identity]) != 1 or fields.get("version_id", [identity.lower()]) != [identity.lower()]:
            state.keep([name], "记录编号重复或与正文不符", review=True)
        lifecycle = version_record_state(text, path, controls)
        if lifecycle != "archived":
            state.keep([name], "在办任务草稿" if lifecycle == "draft" else "草稿归属待核", review=lifecycle != "draft")
        elif set(fields.get("status", [])) not in ({"effective"}, {"correction"}, {"rejected"}, {"cancelled"}, {"rolled-back"}):
            state.keep([name], "无法确定决策记录的归档状态", review=True)
        if fields.get("history_retention", ["compact"]) not in (["compact"], ["none"]):
            state.keep([name], "记录声明完整保留，或保留方式待复核")
        if any(v not in {"", "none", "-", "not-applicable"} for v in fields.get("retention_basis", [])):
            state.keep([name], "记录声明仍有保留依据")
        for target in refs.scan(text, path, ids=False) - {name}:
            state.edges[name][target] = "保留记录引用"
        corrections = [v for v in fields.get("corrects", []) if v.strip("`") not in {"", "none", "not-applicable"}]
        if fields.get("status") == ["correction"] and not corrections:
            state.keep([name], "勘误尚未指明原件", review=True)
        for value in corrections:
            targets = refs.matches(value)
            if len(targets) != 1:
                identity = value.strip("`").upper()
                state.keep([name], f"勘误原件缺失或编号不唯一：{identity}。"
                           "请按编号核对本项目 Git 中的原件路径和内容", review=True)
            for target in targets:
                state.edges[name][target] = "关联勘误或原件"
                state.edges[target][name] = "关联勘误或原件"


def inspect_policy(path, text, state, keep, trace):
    refs = state.refs
    for number, _, line, context, columns, cells in lines_with_context(text):
        if not line:
            continue
        location = f"{path.relative_to(refs.root).as_posix()}:{number}"
        if TRACE_TITLE.search(context):
            matches = list(LINK.finditer(strip_code_segments(line)))
            local = {name for link in matches if (name := refs.local_link(link, path))}
            if columns and columns[0] == "version_id" and cells:
                subject = refs.scan(cells[0], path)
                if subject:
                    state.keep(local - subject, f"追溯表还指向另一项决策 {location}", review=True)
                for column, value in zip(columns, cells):
                    if re.search(r"现行|当前入口|current|replacement", column, re.I):
                        state.keep(refs.links(value, path), f"追溯表列为现行去向 {location}")
            state.keep(refs.links(line, path) - local, f"追溯引用定义需复核 {location}", review=True)
            for link in matches:
                name = refs.local_link(link, path)
                if name:
                    trace[name].add(location)
                    if re.search(r"""[#?]|\s+["'(]""", link["target"]):
                        state.keep([name], f"追溯链接含锚点、查询或标题，需确认替代入口 {location}", review=True)
            remainder = LINK.sub("", line)
            unknown = refs.matches(remainder) - local
            if unknown:
                state.keep(unknown, f"仅追溯区含未定位的编号或路径 {location}", review=True)
            if refs.matches(remainder, RAW_FILE):
                state.keep(refs.matches(remainder, RAW_FILE), f"追溯原文还含本地文件路径 {location}", review=True)
            continue
        rule = rule_cell(refs, path, columns, cells, keep)
        if rule:
            column, _, _, selected = rule
            state.keep(selected, f"现行规则 {cells[0]} {location}")
            others = refs.scan("|".join(cells[:column] + cells[column + 1:]), path)
            state.keep(others, f"规则其他栏仍引用 {location}")
        elif cells and RULE_ID.fullmatch(cells[0]):
            state.keep(refs.scan(line, path), f"规则含自定义决策内容 {location}", review=True)
        elif CURRENT_INDEX.search(context):
            state.keep(refs.scan(line, path), f"有效决策索引 {location}")
        else:
            state.keep(refs.scan(line, path), f"现行文档引用，用途需复核 {location}", review=True)


def inspect_index(path, text, state):
    refs = state.refs
    for number, _, line, _, columns, cells in lines_with_context(text):
        if not standard_index_row(refs, path, columns, cells):
            state.keep(refs.scan(line, path), f"索引中还有待处理的引用或自定义内容 {path.name}:{number}", review=True)


def rewrite_policy(path, text, refs, keep, blocked, locators):
    output = []
    for _, original, visible, context, columns, cells in lines_with_context(text):
        if TRACE_TITLE.search(context):
            inline_code = [m.span() for m in CODE_SPAN_RE.finditer(original)]

            def to_git(link):
                name = refs.local_link(link, path)
                if name not in locators or any(start <= link.start() < end for start, end in inline_code):
                    return link[0]
                return f"{link['label']}（Git `{locators[name]}`）"
            # Fenced examples and their formatting have no runtime dependencies.
            if visible:
                original = LINK.sub(to_git, original)
        else:
            rule = rule_cell(refs, path, columns, cells, keep)
            if rule:
                column, links, names, selected = rule
                selected_links = [m[0] for m, name in zip(links, names) if name in selected or name in blocked]
                if len(selected_links) < len(links):
                    pieces = original.split("|")
                    pieces[column + 1] = " " + "；".join(selected_links) + " "
                    original = "|".join(pieces)
        output.append(original)
    return "".join(output)


def rewrite_index(path, text, refs, removed):
    return "".join(line for _, line, _, _, columns, cells in lines_with_context(text)
                   if standard_index_row(refs, path, columns, cells) not in removed)


def inspect_project_documents(state, graph, fingerprints):
    refs = state.refs
    reports, past_sources = {}, defaultdict(set)
    for path, data in graph.documents.items():
        source = path.relative_to(refs.root).as_posix()
        fingerprints[path] = digest(data)
        text = data.decode("utf-8-sig")
        report = graph.reports.get(path)
        if report:
            # A specific VER in a report's current-use or open-item statement can
            # be an obligation even when it was written as an ID instead of a link.
            current = refs.scan(graph.current.get(path, ""), path)
            review = refs.scan(graph.review.get(path, ""), path) - current
            state.keep(current, f"报告明确列为仍需的依据 {source}")
            state.keep(review, f"报告遗留项或证据用途待复核 {source}", review=True)
        else:
            fragment = graph.current.get(path, "")
            current = refs.clickable_records(current_document_evidence(fragment), path)
            referenced = refs.clickable_records(fragment, path) | refs.clickable_records(graph.review.get(path, ""), path)
            review = referenced - current
            state.keep(current, f"现行项目文档使用 {source}")
            state.keep(review, f"项目文档的用途待复核 {source}", review=True)
        past = refs.clickable_records(text, path) - current - review
        for name in past:
            past_sources[name].add(source)
        if report:
            reports[source] = {
                "status": report.status, "reason": report.reason,
                "current_use": report.current_use, "exit_condition": report.exit_condition,
                "current_records": sorted(current), "review_records": sorted(review),
                "past_reference_count": len(past),
            }
    return reports, past_sources


def sources_to_close(eligible, past_sources, edges):
    # Keep working-tree navigation valid until the owner retires the report or
    # updates its historical links. This is write ordering, not a retention reason.
    pending = defaultdict(set)
    queue = deque((name, source) for name in eligible for source in past_sources.get(name, ()))
    while queue:
        name, source = queue.popleft()
        if source in pending[name]:
            continue
        pending[name].add(source)
        queue.extend((target, source) for target in edges.get(name, {}) if target in eligible)
    return {name: sorted(sources) for name, sources in sorted(pending.items())}


def exit_groups(names, edges):
    """References between retiring records must survive any partial deletion."""
    neighbors = {name: set() for name in names}
    for source in names:
        for target in edges.get(source, {}):
            if target in neighbors:
                neighbors[source].add(target)
                neighbors[target].add(source)
    seen, groups = set(), []
    for name in names:
        if name in seen:
            continue
        group, pending = set(), [name]
        while pending:
            item = pending.pop()
            if item not in group:
                group.add(item)
                pending.extend(neighbors[item] - group)
        seen.update(group)
        groups.append(tuple(sorted(group)))
    return tuple(groups)


def inspect_cleanup_deliveries(root, state, task_sources, fingerprints):
    """A delivered task can still depend on its receipt after leaving the active queue."""
    references = []
    for source, content in task_sources.items():
        for item in read_changes(content, source.relative_to(root).as_posix()):
            if item.get("cleanup_delivery"):
                references.append((item["id"], item["cleanup_delivery"], False))
    rows, findings, _ = inspect_receipts(root, strict_task_candidates(root))
    unsure = {f.get("task") for f in findings if f["severity"] == "error"}
    for row in rows:
        archive = row.get("archive", "")
        if archive.startswith("delivery:"):
            references.append((row.get("task_id", ""), archive.removeprefix("delivery:"),
                               row.get("task_id") in unsure))
            try:
                source = project_path(root, row["path"])
            except (KeyError, ValueError):
                continue
            if source not in fingerprints and source.is_file():
                fingerprints[source] = digest(source.read_bytes())
    navigation = []
    for task, value, review in references:
        if not value or value.startswith("reply:"):
            continue
        try:
            target = project_path(root, value)
        except ValueError:
            continue  # The receipt checker reports malformed or external targets.
        if name := state.refs.by_path.get(target):
            state.keep([name], f"任务 {task} 的待清理交付依据", review=review)
        elif target.suffix.lower() in {".md", ".markdown"} and target.is_file():
            # Route an explicit project-root path through the usual document
            # consumer logic (including a report's present and past evidence).
            navigation.append(f"[交付依据](<{quote(target.relative_to(root).as_posix())}>)")
    if navigation:
        source = root / "logic_change.md"
        task_sources[source] = task_sources.get(source, "") + "\n" + "\n".join(navigation)


def build_plan(root: Path, *, keep_per_rule: int = 1) -> CompactPlan:
    if keep_per_rule < 1:
        raise ValueError("keep_per_rule 必须至少为 1")
    root = Path(root).absolute()
    if any(linked(part) for part in (root, *root.parents)):
        raise ValueError("项目根路径经过符号链接或 junction，无法安全整理")
    root = root.resolve()
    paths = record_paths(root)
    refs = References(root, paths)
    state = Retention(refs)
    fingerprints = {}
    readmes, ledgers, unknown_docs = current_sources(root)
    controls, task_sources = {}, {}
    for path in ledgers:
        text = unfenced(read_document(root, path, fingerprints))
        state.keep(refs.scan(text, path), f"在办任务或公报 {path.relative_to(root).as_posix()}")
        task_sources[path] = text
        for identity, block in change_blocks(text).items():
            key = identity.casefold()
            controls[key] = control_values(block) if key not in controls else {}
    trace = defaultdict(set)
    texts = {p: read_document(root, p, fingerprints) for p in readmes}
    for path, text in texts.items():
        inspect_policy(path, text, state, keep_per_rule, trace)
    for path in unknown_docs:
        text = unfenced(read_document(root, path, fingerprints))
        state.keep(refs.scan(text, path), f"独立文档引用需复核 {path.relative_to(root).as_posix()}", review=True)
    index = project_path(root, "logic_version/index.md")
    index_text = read_document(root, index, fingerprints) if index.exists() else ""
    inspect_index(index, index_text, state)
    inspect_cleanup_deliveries(root, state, task_sources, fingerprints)
    protected_sources = set(paths.values()) | set(fingerprints) | {index}
    graph = project_document_consumers(root, texts, protected_sources, task_sources=task_sources)
    reports, past_sources = inspect_project_documents(state, graph, fingerprints)
    inspect_records(root, refs, state, controls, fingerprints)
    state.propagate()

    candidates = {name: path for name, path in paths.items() if name not in state.reasons}
    recovered = find_recoverable_records(root, candidates) if candidates else {}
    state.keep(candidates.keys() - recovered.keys(), "未证明当前版本可从本地可达 Git 提交恢复", review=True)
    raw_prefix = read_local_git(root, "rev-parse", "--show-prefix") if trace.keys() & recovered.keys() else b""
    prefix = raw_prefix.rstrip(b"\r\n").decode("utf-8", errors="replace") if raw_prefix is not None else None
    locators = {}
    for name, commit in recovered.items():
        if name in trace:
            relative = paths[name].relative_to(root).as_posix()
            if prefix is None or any(c in (prefix or "") + relative for c in "`|\r\n\ufffd"):
                state.keep([name], "Git 路径不能安全写入原追溯说明", review=True)
            else:
                locators[name] = f"{commit}:{prefix}{relative}"
    # A blocked record remains in the working tree; its own references must still resolve.
    state.propagate()
    eligible = candidates.keys() - state.reasons.keys()
    after_source_cleanup = sources_to_close(eligible, past_sources, state.edges)
    removed = tuple(sorted(eligible - after_source_cleanup.keys()))
    retained = tuple(sorted(state.reasons))
    locators = {n: locators[n] for n in removed if n in locators}
    updates = tuple((p, new) for p, text in texts.items()
                    if (new := rewrite_policy(p, text, refs, keep_per_rule, state.blocked, locators)) != text)
    reasons = {name: sorted(values) for name, values in state.reasons.items()}
    for name in trace.keys() & reasons.keys():
        reasons[name].extend(f"另有仅追溯入口 {location}" for location in sorted(trace[name]))
    for name in eligible:
        reasons[name] = [f"Git {recovered[name]} 可恢复，未发现现行依赖"]
        if name in after_source_cleanup:
            reasons[name].append("先处置仍可点击的旧链接及其涉及的记录：" + "、".join(after_source_cleanup[name]))
        else:
            reasons[name].extend(f"仅追溯链接转为 Git 定位 {location}" for location in sorted(trace[name]))
    return CompactPlan(root, keep_per_rule, readmes, retained, removed, updates,
                       rewrite_index(index, index_text, refs, set(removed)), reasons,
                       {n: sorted(v) for n, v in state.blocked.items()}, reports, after_source_cleanup,
                       {n: recovered[n] for n in sorted(eligible)}, fingerprints,
                       exit_groups(removed, state.edges), locators)


def replace_document(root, path, expected, content):
    relative = path.relative_to(root).as_posix()
    target = project_path(root, relative)
    def checked(current):
        if digest(current) != expected:
            raise ValueError(f"文档已变化，保留新内容：{relative}")
        return content
    update_locked_file(target, checked)


def version_tables(text):
    tables, current = [], []
    for _, line, _, _, _, cells in lines_with_context(text):
        if not cells or cells[0] == "version_id":
            if current:
                tables.append("".join(current))
            current = []
        if cells and (current or cells[0] == "version_id"):
            current.append(line)
    if current:
        tables.append("".join(current))
    return tables


def restore_index(root, index, expected, desired):
    """Restore only our version rows while preserving edits to other sections."""
    label = index.relative_to(root).as_posix()
    def merge(data):
        current = data.decode("utf-8")
        if current == desired:
            return data
        if current == expected:
            return desired.encode()
        before, after = version_tables(expected), version_tables(desired)
        if len(before) != len(after):
            raise ValueError(f"索引表结构已变化，保留当前登记，请核实：{label}")
        for old, new in zip(before, after):
            if old != new:
                if current.count(new) == 1:
                    continue
                if current.count(old) != 1:
                    raise ValueError(f"版本索引同时被修改，保留当前登记，请核实：{label}")
                current = current.replace(old, new, 1)
        return current.encode()
    update_locked_file(project_path(root, label), merge)


def save_record(source, destination):
    """Retain the actual file object, including its ACL and alternate streams."""
    try:
        os.link(source, destination)
    except OSError as error:
        if error.errno not in {errno.ENOTSUP, errno.ENOSYS, errno.EXDEV} and getattr(error, "winerror", 0) not in {1, 50}:
            raise
        # Filesystems without hard links still get an exclusive byte-for-byte
        # savepoint; changing the permissions on the original is never needed.
        info = source.stat()
        with destination.open("xb") as out:
            out.write(source.read_bytes())
        destination.chmod(info.st_mode)
        os.utime(destination, ns=(info.st_atime_ns, info.st_mtime_ns))


def unlink_group(plan, lock, names):
    for name in names:
        original = plan.root / "logic_version/records" / name
        try:
            held = project_path(plan.root, lock.relative_to(plan.root) / name)
            if digest(held.read_bytes()) != plan.fingerprints[original]:
                raise ValueError(f"退出前记录已变化：{original.relative_to(plan.root).as_posix()}")
            if name != names[-1]:
                save_record(held, lock / (".restore-" + name))
            held.unlink()
        except (ValueError, OSError) as error:
            error.failed_paths = [original.relative_to(plan.root).as_posix()]
            raise


def documents_to_restore(plan, index, edited, completed):
    refs = References(plan.root, {n: plan.root / "logic_version/records" / n for n in plan.reasons})
    keep_links = plan.blocked.keys() | (set(plan.removed) - completed)
    locators = {n: value for n, value in plan.trace_locators.items() if n in completed}
    forward = dict(plan.readme_updates)
    forward[index] = plan.index_update
    documents = []
    for path, original, updated_digest in reversed(edited):
        text = original.decode("utf-8")
        if path == index:
            partial = rewrite_index(index, text, refs, completed)
        elif not completed:
            partial = text
        else:
            partial = rewrite_policy(path, text, refs, plan.keep_per_rule, keep_links, locators)
        if digest(partial.encode()) != updated_digest:
            documents.append({"path": path.relative_to(plan.root).as_posix(), "expected": forward[path],
                              "restore": partial})
    return documents


def return_record(root, directory, name, entry):
    label = f"logic_version/records/{name}"
    source = project_path(root, label)
    held = [project_path(root, directory.relative_to(root) / n) for n in (name, ".restore-" + name)]
    copies = [p for p in held if p.exists()]
    if any(not p.is_file() or digest(p.read_bytes()) != entry["sha256"] for p in copies):
        raise ValueError(f"暂存的内容已变化，保留实际文件：{label}")
    if not entry["completed"]:
        if not source.exists():
            if not copies:
                raise ValueError(f"没有可验证的文件可供归还：{label}")
            original = copies[0]
            if os.name == "nt":
                try:
                    original.rename(source)  # Windows refuses to overwrite a new file.
                    copies.remove(original)
                except OSError:
                    # A reader can allow a hard link while refusing rename and unlink.
                    save_record(original, source)
            else:
                # POSIX rename would replace a file created after the existence check.
                save_record(original, source)
        if not source.is_file() or digest(source.read_bytes()) != entry["sha256"]:
            raise ValueError(f"同名文件有新内容，保留两份供核实：{label}")
    for path in copies:
        path.unlink()


def repair_rollback(root, directory, marker, journal):
    records, documents = journal.get("records"), journal.get("documents")
    if not isinstance(records, dict) or not isinstance(documents, list):
        raise ValueError("无法核实历史整理的回退清单")
    known = {marker}
    for name, item in records.items():
        if (not RECORD_NAME_RE.fullmatch(name) or not isinstance(item, dict)
                or not re.fullmatch("[0-9a-f]{64}", str(item.get("sha256"))) or type(item.get("completed")) is not bool):
            raise ValueError("回退清单含无法核实的记录")
        known.update((name, ".restore-" + name))
    if any(p.name not in known for p in directory.iterdir()):
        raise ValueError(f"历史整理目录含未登记文件，须核实：{STAGING}")
    allowed = {root / "logic_readme.md", root / "logic_version/index.md", *(d.readme for d in registered_domains(root))}
    errors = {}
    for name, item in records.items():
        try:
            return_record(root, directory, name, item)
        except (OSError, ValueError) as error:
            errors[f"logic_version/records/{name}"] = str(error)
    for document in documents:
        label = document.get("path", "") if isinstance(document, dict) else ""
        try:
            path = project_path(root, label)
            if path not in allowed or not all(isinstance(document.get(k), str) for k in ("expected", "restore")):
                raise ValueError("回退清单含未登记的受管文档")
            if path.read_bytes() == document["restore"].encode():
                continue
            if label == "logic_version/index.md":
                restore_index(root, path, document["expected"], document["restore"])
            else:
                replace_document(root, path, digest(document["expected"].encode()), document["restore"].encode())
        except (OSError, ValueError) as error:
            errors[label] = str(error)
    if errors:
        failure = OSError("部分回退仍受阻：" + "；".join(f"{p} {e}" for p, e in errors.items()))
        failure.failed_paths = list(errors)
        failure.remaining_paths = sorted(set(errors) | {f"logic_version/records/{n}" for n, r in records.items() if not r["completed"]})
        raise failure


def apply_plan(plan: CompactPlan, *, completed_paths=None) -> None:
    """Revalidate, remove references first, then stage records for reversible removal."""
    root = plan.root
    resume_finished(root, repair_rollback)
    index = project_path(root, "logic_version/index.md")
    updates = list(plan.readme_updates)
    if index in plan.fingerprints and digest(plan.index_update.encode()) != plan.fingerprints[index]:
        updates.append((index, plan.index_update))
    if not updates and not plan.removed:
        return
    with staged_transaction(root) as transaction:
        apply_staged(plan, index, updates, transaction, completed_paths)


def apply_staged(plan, index, updates, transaction, completed_paths):
    root, lock = plan.root, transaction.directory
    edited, staged, completed = [], {}, set()
    operation = lock
    deleting = False
    try:
        if build_plan(root, keep_per_rule=plan.keep_per_rule) != plan:
            raise ValueError("预览后文档、记录或 Git 恢复依据已变化，请重新预览")
        for path, text in updates:
            operation = path
            original = path.read_bytes()
            replacement = text.encode("utf-8")
            replace_document(root, path, plan.fingerprints[path], replacement)
            edited.append((path, original, digest(replacement)))
        for name in plan.removed:
            path = project_path(root, f"logic_version/records/{name}")
            operation = path
            if not RECORD_NAME_RE.fullmatch(name) or path not in plan.fingerprints:
                raise ValueError(f"无法验证规范记录：{name}")
            destination = lock / name
            path.rename(destination)
            staged[name] = plan.fingerprints[path]
            if linked(destination) or not destination.is_file():
                raise ValueError(f"退出前记录已变化：{name}")
            staged[name] = digest(destination.read_bytes())
            if staged[name] != plan.fingerprints[path]:
                raise ValueError(f"退出前记录已变化：{name}")
        deleting = True
        for group in plan.exit_groups:
            unlink_group(plan, lock, group)
            completed.update(group)
            if completed_paths is not None:
                completed_paths.update(f"logic_version/records/{name}" for name in group)
            for name in group[:-1]:
                operation = lock / (".restore-" + name)
                operation.unlink()
    except BaseException as error:
        failed = getattr(error, "failed_paths", [operation.relative_to(root).as_posix()])
        error.failed_paths = failed
        journal = {"records": {name: {"sha256": sha, "completed": name in completed} for name, sha in staged.items()},
                   "documents": documents_to_restore(plan, index, edited, completed)}
        try:
            transaction.finish(rollback=journal, restore=repair_rollback)
        except (OSError, ValueError) as recovery:
            failure = OSError(f"历史整理受阻：{error}。回退尚未完成：{recovery}")
            failure.failed_paths = sorted(set(failed) | set(getattr(recovery, "failed_paths", ())))
            failure.remaining_paths = getattr(recovery, "remaining_paths", ())
            raise failure from recovery
        if deleting and isinstance(error, OSError):
            failure = OSError(f"已退出 {len(completed)} 条，其余记录及其索引已恢复。{error}")
            failure.failed_paths = failed
            raise failure from error
        raise
    transaction.finish()


def report_paths(root, plan, completed, error=None, previous=()):
    failed = set(getattr(error, "failed_paths", ()))
    for attr in ("filename", "filename2"):
        filename = getattr(error, attr, None)
        if filename:
            path = Path(filename)
            if path.is_relative_to(root):
                failed.add(path.relative_to(root).as_posix())
    pending = {f"logic_version/records/{n}" for n in plan.removed} - completed if plan else set()
    scan = inspect_transaction_paths(root)
    transactions = scan["paths"]
    return {"remaining_paths": sorted(pending | set(transactions) | set(getattr(error, "remaining_paths", ()))),
            "completed_paths": sorted(completed),
            "failed_paths": sorted(failed), "transaction_paths": transactions,
            "recovered_paths": sorted(set(previous) - set(transactions)),
            "transaction_scan_issues": [{"path": p, "reason": reason} for p, reason in scan["issues"]]}


def print_paths(paths):
    for key, label in (("failed_paths", "受阻路径"), ("remaining_paths", "仍待处理"),
                       ("completed_paths", "已退出路径"), ("recovered_paths", "本次已清理事务路径")):
        for path in paths[key]:
            print(f"  {label} {path}")
    for issue in paths["transaction_scan_issues"]:
        print(f"  未完整核实 {issue['path']} — {issue['reason']}")


def main(argv: list[str] | None = None) -> int:
    force_utf8_output()
    parser = argparse.ArgumentParser(description="预览或整理可恢复的 Recall 历史决策记录")
    parser.add_argument("--project", help="显式目标项目根")
    parser.add_argument("--keep-per-rule", type=int, default=1)
    parser.add_argument("--write", action="store_true", help="按本次核验结果更新文档并移除可恢复记录")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    plan, completed = None, set()
    root = Path(args.project).absolute() if args.project else find_project_root()
    previous = inspect_transaction_paths(root)["paths"] if args.write else []
    try:
        if args.write:
            resume_finished(root, repair_rollback)
        plan = build_plan(root, keep_per_rule=args.keep_per_rule)
        if args.write:
            apply_plan(plan, completed_paths=completed)
    except (OSError, ValueError) as error:
        paths = report_paths(root, plan, completed, error, previous)
        if args.json:
            print(json.dumps({"error": str(error), "write": args.write, **paths}, ensure_ascii=False))
        else:
            print(f"❌ 历史整理失败：{error}")
            print_paths(paths)
        return 1
    paths = report_paths(root, plan, completed, previous=previous)
    payload = {
        "project": str(plan.root), "keep_per_rule": plan.keep_per_rule, "retained": list(plan.retained),
        "removed": list(plan.removed), "write": args.write, "blocked": plan.blocked, "reasons": plan.reasons,
        "process_reports": plan.process_reports, "after_source_cleanup": plan.after_source_cleanup,
        "recovery_commits": plan.recovery_commits, "scope": SCOPE, **paths,
        "summary": {"records": len(plan.reasons), "retained": len(plan.retained),
                    "blocked": len(plan.blocked), "removed": len(plan.removed),
                    "after_source_cleanup": len(plan.after_source_cleanup), "eligible": len(plan.exit_candidates)},
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        action = "已整理" if args.write else "预览"
        print(f"📚 logic_version compact {action}：保留 {len(plan.retained)} 条"
              f"（其中 {len(plan.blocked)} 条待复核），{'已移除' if args.write else '当前可移除'} {len(plan.removed)} 条，"
              f"处置旧链接后另可移除 {len(plan.after_source_cleanup)} 条")
        print(SCOPE)
        print_paths(paths)
        if plan.process_reports:
            labels = {"active": "仍在使用", "completed": "可在原任务退出", "review": "需核实用途"}
            for source, report in list(plan.process_reports.items())[:8]:
                print(f"  核对报告 {source} — {labels[report['status']]}；{report['reason']}"
                      f"（仅曾核对或回看的记录 {report['past_reference_count']} 条）")
            if len(plan.process_reports) > 8:
                print(f"  另有 {len(plan.process_reports) - 8} 份核对报告，详见 --json")
        categories = (("可退出" if not args.write else "已退出", plan.removed), ("待复核", sorted(plan.blocked)),
                      ("先处置旧链接", sorted(plan.after_source_cleanup)),
                      ("保留", sorted(set(plan.retained) - plan.blocked.keys())))
        for label, names in categories:
            for name in names[:8]:
                if label == "先处置旧链接":
                    reason = "、".join(plan.after_source_cleanup[name])
                else:
                    reason = plan.blocked[name][0] if label == "待复核" else plan.reasons[name][0]
                print(f"  {label} {name} — {reason}")
            if len(names) > 8:
                print(f"  {label}另有 {len(names) - 8} 条；--json 提供全部路径和理由")
        if not args.write:
            print("预览完成；--write 才执行此次整理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
