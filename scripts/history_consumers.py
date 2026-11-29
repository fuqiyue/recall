"""Discover current Markdown consumers by following project-local document links."""

from __future__ import annotations

import os
import re
import stat
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote

from recall_audit.constants import CODE_SPAN_RE, RUNTIME_DATA_DIR_NAMES
from recall_audit.textutil import control_values, markdown_section_text, normalize_scope_path
from task_context import unfenced
from workspace_paths import field, linked, project_path, split_paths


MAX_DOCUMENTS = 2048
MAX_BYTES = 64 * 1024 * 1024
PRIVATE_OR_DATA = RUNTIME_DATA_DIR_NAMES | {
    ".git", ".hg", ".svn", ".agents", ".codex", ".claude", ".venv", "node_modules", "__pycache__",
    "backup", "backups", "备份", "raw", "raw-data", "raw_data", "fixtures", "testdata",
}
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+)$")
TRACE_ONLY = re.compile(r"(?<![不非])仅(?:供|作|用于)?追溯|(?<![不非])仅供历史查阅|追溯已结束|历史文档索引|history[- ]only|trace[- ]only", re.I)
TRACE_CLAUSE = re.compile(r"(?<![不非])仅(?:供|作|用于)?追溯|(?<![不非])仅供历史查阅|history[- ]only|trace[- ]only", re.I)
DEST = r"(?:<(?P<angle>[^<>\n]+)>|(?P<plain>(?:\\.|[^\s()<>\\]|\((?:\\.|[^()\n])*\))+))"
INLINE = re.compile(r"(?<!!)(?<!\\)\[[^\]\n]*\]\(\s*" + DEST + r"(?:\s+[\"'][^\n]*?[\"'])?\s*\)")
DEFINITION = re.compile(r"^ {0,3}\[(?P<id>[^\]\n]+)\]:[ \t]*" + DEST, re.M)
REFERENCE = re.compile(r"(?<!!)(?<!\\)\[([^\]\n]+)\](?:\[([^\]\n]*)\])?(?![(:])")


def _visible(text, *, preserve_ids=False):
    def code(match):
        token = match[0][1:-1]
        return token if preserve_ids and RECORD_ID.fullmatch(token) else ""
    return CODE_SPAN_RE.sub(code, COMMENT.sub("", unfenced(text)))


def _statements(line):
    """Split independent claims without splitting a link's label or destination."""
    boundaries = [0]
    last = 0
    separator = r"[。；;]|[，,](?=\s*(?:但|而|仍|现在|当前|当时|当次|曾|本次|发布|上线|放行|回滚|审计|运维|结论|核对))"
    for link in INLINE.finditer(line):
        boundaries.extend(last + m.end() for m in re.finditer(separator, line[last:link.start()]))
        last = link.end()
    boundaries.extend(last + m.end() for m in re.finditer(separator, line[last:]))
    boundaries.append(len(line))
    return [line[start:end] for start, end in zip(boundaries, boundaries[1:]) if end > start]


def _linked_text(text, *, include_trace=False, preserve_ids=False):
    """Resolve used reference links in place, so a single line keeps its own scope."""
    active, trace_level = [], None
    visible = _visible(text, preserve_ids=preserve_ids)
    definitions = {}
    for match in DEFINITION.finditer(visible):
        definitions.setdefault(match["id"].casefold(), match["angle"] or match["plain"])

    def expand(match):
        target = definitions.get((match[2] or match[1]).casefold())
        return f"[{match[1]}](<{target}>)" if target else match[0]

    for line in DEFINITION.sub("", visible).splitlines():
        heading = HEADING.match(line)
        if heading:
            level = len(heading[1])
            if trace_level and level <= trace_level:
                trace_level = None
            if TRACE_ONLY.search(heading[2]) and trace_level is None:
                trace_level = level
        if trace_level is not None and not include_trace:
            continue
        line = REFERENCE.sub(expand, line)
        if not include_trace and TRACE_ONLY.search(line):
            line = "".join(clause for clause in _statements(line) if not TRACE_CLAUSE.search(INLINE.sub("", clause)))
            def omit_trace(match):
                destination = match["angle"] or match["plain"]
                historic = any(p in {"history", "archive", "归档", "历史"} for p in destination.casefold().split("/"))
                words = INLINE.sub("该文档", line)
                if DUTY.search(words) and not (ENDED.search(words) or PAST_USE.search(words)):
                    return match[0]
                return "" if historic or TRACE_ONLY.search(match[0]) else match[0]
            line = INLINE.sub(omit_trace, line)
        active.append(line)
    return "\n".join(active)


def markdown_link_targets(text, *, include_trace=False):
    """Yield actual Markdown destinations, optionally including trace-only sections."""
    for match in INLINE.finditer(_linked_text(text, include_trace=include_trace)):
        yield match["angle"] or match["plain"]


def _local_target(value, root, base):
    raw = value.strip().split("#", 1)[0].split("?", 1)[0]
    raw = unquote(re.sub(r"\\([() ])", r"\1", raw)).replace("\\", "/")
    if not raw.casefold().endswith(".md") or "\x00" in raw or raw.startswith("//"):
        return None
    path = Path(raw)
    if path.is_absolute():
        if not path.is_relative_to(root):
            return None
        base, raw = root, path.relative_to(root).as_posix()
    if raw.startswith("/") or PureWindowsPath(raw).drive or ":" in raw:
        return None
    return base, raw


def _nested(boundary, starts):
    if os.path.lexists(boundary / ".git") or os.path.lexists(boundary / "pyvenv.cfg"):
        return True
    marker = boundary / "logic_readme.md"
    if linked(marker):
        raise ValueError(f"无法核对链接路径中的项目范围声明：{marker}")
    try:
        info = marker.stat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"项目范围声明不是普通文件：{marker}")
    if marker in starts:
        text = starts[marker]
    else:
        if info.st_size > MAX_BYTES:
            raise ValueError(f"项目范围声明超出文档核对预算：{marker}")
        text = marker.read_text(encoding="utf-8-sig")
    values = control_values(markdown_section_text(text, "文档控制") or text)
    scopes = {normalize_scope_path(v) for k in ("scope", "scope_path") for v in values.get(k, [])}
    return scopes == {"."} and "root" in values.get("scope_type", [])


def _candidate(root, base, raw, exclusions, nested, starts):
    """Check each literal path component, including before any parent traversal."""
    path = base
    parts = Path(raw).parts
    for index, part in enumerate(parts):
        if part == "..":
            if path == root:
                return None
            path = path.parent
            continue
        path /= part
        if part.casefold() in PRIVATE_OR_DATA or path in exclusions:
            return None
        if linked(path):
            raise ValueError(f"无法核对当前文档的链接路径：{path.relative_to(root)}")
        if index + 1 < len(parts):
            if path not in nested:
                nested[path] = _nested(path, starts)
            if nested[path]:
                return None
    return path


@dataclass(frozen=True)
class ReportLifecycle:
    status: str
    reason: str
    current_use: str
    exit_condition: str


@dataclass
class ConsumerGraph:
    documents: dict[Path, bytes]
    current: dict[Path, str]
    review: dict[Path, str]
    reports: dict[Path, ReportLifecycle]


REPORT_TYPE = re.compile(r"(?:对账|核对|核查|核验|比对|审计|盘点).*(?:结果|结论|报告|记录|清单)|reconciliation (?:report|results)|audit (?:report|results)", re.I)
RUN_PURPOSE = re.compile(r"(?:本(?:次|轮|报告)|这(?:次|一轮)|目的[：:]|核对范围|对账范围|this (?:audit|report|run)).{0,90}(?:核对|对账|核查|核验|盘点|比对|核实|检查|reconcil|check|audit)", re.I)
REPORT_PURPOSE = re.compile(r"(?:本(?:文档|报告|文|页)|报告(?:用途|目的)|一次性)[^。\n]{0,65}(?:一次性|记录|汇总|盘点|核对|对账|核查|核验|比对)|(?:本次|本轮)(?:工作|作业|任务)?(?:的)?(?:目的|范围)[：:]", re.I)
STANDING_MANUAL = re.compile(r"手册|操作指南|现行规则|规程|runbook|handbook|operating procedure", re.I)
OPERATING_STEP = re.compile(r"(?:运行时|启动时|发布前|上线前|回滚前|恢复时|验收时|测试时|值班时).{0,24}(?:核对|请查阅|检查|验证|执行|依据|读取|按|使用)|(?:must|shall) (?:check|verify|consult|follow)", re.I)
RESULT = re.compile(r"(?:已(?:经)?(?:逐项)?(?:核对|核查|核验|核实|对账|确认|验收|处置|移交|归入|修正|闭环)|(?:核对|对账|核查|核验|复核)(?:工作)?(?:已经|已)?(?:完成|完毕|结束)|(?:结论|结果)(?:已经|均已|已)?(?:写入|写回|归入|移交|合并)|reconciled|verified|findings (?:were |are )?(?:merged|published))", re.I)
FINISHED = re.compile(r"(?:核对|对账|核查|核验|复核|本轮工作|本[次轮]任务)(?:作业|工作|任务)?(?:现|已|全部|已经)*(?:完成|结束|完毕|收尾)|已完成(?:本轮|本次|全部|所有)?(?:核对|对账|核查|核验)|(?:结论|结果)(?:已经|均已|现已|已)?(?:写回|写入|归入|移交|合并)|(?:audit|reconciliation) (?:is |has been )?(?:complete|closed)", re.I)
CHECKED_ITEM = re.compile(r"\|\s*(?:已核|已完成|已处理|已关闭|通过|一致|done|verified)\s*\||(?:已核|已完成|已处理|已关闭)(?:[，。；;]|\s*$)", re.I)
PENDING = re.compile(r"待(?:确认|复核|处理|核对|补证|核实|裁决|验证)|尚(?:未|待|需)|未(?:确认|核实|完成|解决|修复|决)|(?:问题|故障|差异)仍(?:然)?存在|(?:剩余|尚有|还剩)\s*(?:[1-9]\d*|[一二三四五六七八九十]+)\s*项|存在(?:冲突|争议|分歧)|无法确认|pending|unresolved|unknown|conflicting", re.I)
NO_PENDING = re.compile(r"(?:没有|无|不存在|不再有)(?:其他|剩余|任何)?(?:待复核|待确认|未决|未完成|未解决|冲突|分歧)(?:的)?(?:项|事项|问题|记录)?|(?:待(?:复核|确认|处理|核对)|未决)(?:事项|问题|数量|项数|项)?\s*(?:[：:]|[为有共是])?\s*(?:无|零|0(?!\d)|none)(?:\s*(?:项|条))?|no (?:open|pending|unresolved) (?:issues|items)", re.I)
NO_USE = re.compile(r"^(?:无(?:持续用途|后续用途|需保留)?|none|n/a|不适用|-)[。.]?$", re.I)
ENDED = re.compile(r"不再(?:使用|依赖|作为|需要)|无需(?:再)?(?:使用|保留)|已(?:经)?解除|仅供追溯|no longer (?:used|needed|required)", re.I)
PAST_USE = re.compile(r"(?:本[次轮](?:审计|核对|对账|核查|验收)|当时|当次|此前|曾(?:经)?).{0,35}(?:使用|查阅|读取|参照|采用|依据|依照|按|引用)|(?:使用|查阅|参照|采用)了|previously (?:used|consulted)", re.I)
DUTY = re.compile(r"(?:发布|上线|放行|回滚|恢复|审计|验收|运维|值班|合规|监管|准入|复测|交接|复查).{0,35}(?:依(?:据|照|赖)|需(?:要)?|必须|须|使用|采用|读取|查验|核验|参照|按|以)|(?:仍(?:需|用|依赖|用于|由|被)|继续(?:用|保留)|(?:作为|用于|必须保留|须保留|依赖).{0,25}(?:依据|输入|原件|回滚|审计|放行|验收|凭证|恢复|复测))|唯一(?:原件|证据|凭证)|(?:保全|保管|保存|留存|保留)(?:义务|至|到)|(?:不可|不得|不能)删除|(?:requires?|relies on|must use|needed for|used for|retain until)", re.I)
WHOLE = re.compile(r"整份|整套|全套|全部(?:原件|依据|附件|记录)|所有(?:依据|原件|附件)|完整(?:报告|证据链)|entire report|all (?:attachments|evidence)", re.I)
LIMITED = re.compile(r"(?:仅|只)(?:需|须|要)?(?:留|保留|取用|使用|用|采用)?(?:最终|报告|核对)?(?:结论|摘要|其中|指定)|(?:不|无)(?:再|要|需|必|须)*(?:留|保留|保存|使用)?(?:整份|全套|全部)|only (?:the )?(?:summary|conclusion|selected)", re.I)
CONCLUSION_ONLY = re.compile(r"(?:仅|只)(?:需|须|要)?(?:留|保留|取用|使用|用|采用)?(?:最终|报告|核对)?(?:结论|摘要)|only (?:the )?(?:summary|conclusion)", re.I)
RECORD_ID = re.compile(r"\bVER-\d{8}-\d{3}\b", re.I)
CONTROL = re.compile(r"^\s*(?:[-*]\s*)?(report_status|current_use|exit_condition)\s*[:：]\s*(.*?)\s*$", re.I)


def current_document_evidence(text):
    """Keep actual operating references. Navigation alone establishes reachability."""
    visible = _linked_text(text)
    title = next((line for line in visible.splitlines() if line.startswith("# ")), "")
    manual = STANDING_MANUAL.search(title)
    evidence = []
    for line in visible.splitlines():
        for clause in _statements(line):
            words = INLINE.sub("该文档", clause)
            if (INLINE.search(clause) and not PAST_USE.search(words) and not ENDED.search(words)
                    and (manual or DUTY.search(words) or OPERATING_STEP.search(words))):
                evidence.append(clause)
    return "\n".join(evidence)


def _report_controls(text):
    values = defaultdict(list)
    in_metadata = True
    for line in COMMENT.sub("", unfenced(text)).splitlines():
        heading = HEADING.match(line)
        if heading and len(heading[1]) > 1:
            in_metadata = heading[2].strip().casefold() in {"文档控制", "报告状态", "报告控制", "document control"}
        match = CONTROL.match(line)
        if in_metadata and match:
            values[match[1].lower()].append(match[2].strip().strip("`"))
    return values


def _local_evidence(text, root):
    """Remote URLs can name a VER identifier without referring to a local record."""
    def local(match):
        destination = match["angle"] or match["plain"]
        if re.match(r"(?:[a-z][\w+.-]*:|//)", destination, re.I) and not _local_target(destination, root, root):
            return ""
        return match[0]
    return re.sub(r"\bhttps?://[^\s)>]+", "", INLINE.sub(local, text), flags=re.I)


def _report_scope(original, text, root):
    controls = _report_controls(original)
    statuses = {value.lower() for value in controls["report_status"]}
    heading = next((line for line in original.splitlines() if line.startswith("# ")), "")
    prose = "\n".join(line for line in text.splitlines() if not HEADING.match(line))
    intro = re.split(r"(?m)^ {0,3}#{2,6}\s+", text, maxsplit=1)[0]
    scope_heading = re.search(r"^#{1,2}\s+(?:本次|本轮)?(?:对账|核对|核查|核验)(?:范围|目的|对象)\s*$", text, re.M)
    paragraph = "\n".join(l for l in intro.splitlines() if not HEADING.match(l))
    declared_run = (RUN_PURPOSE.search(paragraph) and REPORT_PURPOSE.search(paragraph)) or scope_heading
    title_role = REPORT_TYPE.search(heading) and not STANDING_MANUAL.search(heading)
    if not statuses and not title_role:
        if STANDING_MANUAL.search(heading) or not (declared_run and RESULT.search(prose)):
            return None
    text = _local_evidence(text, root)
    terminal = statuses == {"completed"} or (not statuses and bool(FINISHED.search(prose)) and bool(RESULT.search(prose)))
    conflict = len(statuses) > 1 or bool(statuses - {"completed", "active", "review"})
    uses = [v for v in controls["current_use"] if v and not NO_USE.fullmatch(v)]
    exits = " / ".join(controls["exit_condition"])
    current, review, other = [], [], []
    scoped_sections, unspecified_sections = set(), set()
    unmet_exit = bool(PENDING.search(NO_PENDING.sub("", exits)))
    global_pending = unmet_exit
    headings = []
    rows = [statement for line in text.splitlines() for statement in _statements(line)]
    for line in rows:
        title = HEADING.match(line)
        if title:
            level = len(title[1])
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, title[2]))
            continue
        section = " / ".join(name for _, name in headings)
        if any(re.fullmatch(r"(?:格式|使用)?示例|examples?", name.strip(), re.I) for _, name in headings):
            continue
        control = CONTROL.match(line)
        if control and control[1].lower() != "current_use":
            continue
        words = INLINE.sub("该文档", line)
        pending = PENDING.search(NO_PENDING.sub("", words)) or (PENDING.search(section) and line.strip())
        concrete_use = (control and control[1].lower() == "current_use" and uses) or DUTY.search(words)
        concrete_use = concrete_use or re.search(r"当前用途|持续用途|仍在使用|仍需保留的依据", section)
        has_reference = INLINE.search(line) or RECORD_ID.search(line)
        if pending:
            if has_reference:
                review.append(line)
                scoped_sections.add(section)
            elif not line.lstrip().startswith("|"):
                global_pending = True
        elif concrete_use and not (ENDED.search(words) or PAST_USE.search(words)):
            if has_reference:
                current.append(line)
                scoped_sections.add(section)
            else:
                unspecified_sections.add(section)
            if not control and line.strip() and not line.lstrip().startswith("|"):
                uses.append(line.strip())
        elif has_reference and not (RESULT.search(words) or CHECKED_ITEM.search(words) or ENDED.search(words)
                                    or PAST_USE.search(words) or re.search(r"\[已(?:核(?:对|实)?|处理)\]\(", line)
                                    or re.search(r"已(?:核对|复核|处理|完成|核实)|已核(?:明细|清单|章节)", section)):
            other.append(line)
    if any(NO_USE.fullmatch(v) for v in controls["current_use"]) and (uses or current):
        conflict = True
    unclear = conflict or global_pending or (not terminal and not current and not review)
    full = any(WHOLE.search(use) and not LIMITED.search(use) and not ENDED.search(use) for use in uses)
    only_conclusion = bool(uses) and all(CONCLUSION_ONLY.search(use) for use in uses)
    if full:
        current.append(_local_evidence(_linked_text(original, include_trace=True, preserve_ids=True), root))
    if not full and not only_conclusion:
        review.extend(other)
    if unmet_exit and not review:
        review.extend(line for line in rows if INLINE.search(line) or RECORD_ID.search(line))
    if uses and not current and not only_conclusion and (not review or unspecified_sections - scoped_sections):
        review.extend(line for line in rows if INLINE.search(line) or RECORD_ID.search(line))
    reason = "已确认一次性核对结果，当前用途已结束"
    if unclear or review or "review" in statuses or (uses and not current and not only_conclusion):
        status = "review"
        reason = "仍有未决、冲突或范围未明的用途，需确认使用者和所需依据"
    elif current or uses:
        status, reason = "active", "报告仍列有具体使用者或持续用途"
    else:
        status = "completed"
    if conflict:
        review.extend(line for line in text.splitlines() if INLINE.search(line) or RECORD_ID.search(line))
    report = ReportLifecycle(status, reason, " / ".join(dict.fromkeys(uses)), exits)
    return report, "\n".join(current), "\n".join(dict.fromkeys(review)), text


def _links_from(source, text, certainty):
    for line in text.splitlines():
        for clause in _statements(line):
            prose = INLINE.sub("该文档", clause)
            use = ""
            if certainty == "current" and DUTY.search(prose) and not (ENDED.search(prose) or PAST_USE.search(prose)):
                use = prose.strip()
            for match in INLINE.finditer(clause):
                yield source, match["angle"] or match["plain"], certainty, use


def _section(text, anchor):
    lines, level = [], 0
    for line in text.splitlines():
        title = HEADING.match(line)
        if title:
            if level and len(title[1]) <= level:
                break
            slug = re.sub(r"[^\w -]", "", title[2].casefold()).strip().replace(" ", "-")
            if not level and slug and slug == unquote(anchor).casefold():
                level = len(title[1])
        if level:
            lines.append(line)
    return "\n".join(lines)


def project_document_consumers(root: Path, starts: dict[Path, str], protected_sources: set[Path], *, task_sources=None) -> ConsumerGraph:
    """Discover current and unresolved consumers, keeping source bytes for write-time checks.

    A confirmed missing target has no working-tree contents. An existing source
    that cannot be checked, or an exhausted budget, stops the plan.
    """
    if linked(root):
        raise ValueError(f"无法核对链接的项目根：{root}")
    root = root.resolve(strict=True)
    exclusions = {root / name for name in ("logic_version", "logic_changes", ".work")}
    for source, text in starts.items():
        project_path(root, source.relative_to(root))
        visible = unfenced(text)
        for key in ("data_roots", "scratch_root", "temp_root", "version_root"):
            for value in split_paths(field(visible, key)):
                exclusions.add(Path(os.path.normpath(root / value)))
    nested = {}
    queue = deque()
    for source, text in starts.items():
        if _candidate(root, root, source.relative_to(root), exclusions, nested, starts) is None:
            continue
        visible = unfenced(text)
        queue.extend((root / "logic_readme.md", name, "current", "") for name in split_paths(field(visible, "owned_paths"))
                     if not any(c in name for c in "*?<>"))
        queue.extend(_links_from(source, _linked_text(text, preserve_ids=True), "current"))
    for source, text in (task_sources or {}).items():
        project_path(root, source.relative_to(root))
        queue.extend(_links_from(source, _linked_text(text, preserve_ids=True), "current"))

    documents, parsed, reports, report_routes = {}, {}, {}, {}
    complete_texts = {}
    report_uses = defaultdict(set)
    currents, reviews = defaultdict(dict), defaultdict(dict)
    total_bytes = 0
    protected = set(starts) | set(protected_sources) | set(task_sources or {})
    seen = set()
    while queue:
        source, target, certainty, use = queue.popleft()
        local = _local_target(target, root, source.parent)
        if local is None:
            continue
        base, raw = local
        path = _candidate(root, base, raw, exclusions, nested, starts)
        if path is None or path in protected or path.name.casefold() in {"logic_change.md", "logic_readme.md"}:
            continue
        anchor = target.partition("#")[2]
        visit = (path, certainty, source if use else None, use, anchor if use else "")
        if visit in seen:
            continue
        seen.add(visit)
        relative = path.relative_to(root)
        if path not in parsed:
            safe = project_path(root, relative)
            try:
                info = safe.stat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"当前文档不是普通文件：{relative}")
            if len(documents) >= MAX_DOCUMENTS or total_bytes + info.st_size > MAX_BYTES:
                raise ValueError(f"当前文档核对超出预算，尚未核对：{relative}")
            try:
                content = safe.read_bytes()
                original = content.decode("utf-8-sig")
            except (OSError, UnicodeDecodeError) as exc:
                raise ValueError(f"无法读取当前项目文档 {relative}：{exc}") from exc
            total_bytes += len(content)
            if total_bytes > MAX_BYTES:
                raise ValueError(f"读取时当前文档超出预算：{relative}")
            documents[path] = content
            text = _linked_text(original, preserve_ids=True)
            parsed[path] = text, _report_scope(original, text, root)
        text, scope = parsed[path]
        current, review = text, ""
        if scope is not None:
            report, current, review, report_text = scope
            if use:
                purpose = f"{source.relative_to(root).as_posix()}：{use}"
                whole = WHOLE.search(use) and not LIMITED.search(use)
                if whole or anchor:
                    if path not in complete_texts:
                        original = documents[path].decode("utf-8-sig")
                        complete_texts[path] = _local_evidence(_linked_text(original, include_trace=True, preserve_ids=True), root)
                    report_text = complete_texts[path]
                selected = _section(report_text, anchor) if anchor else ""
                ids = set(RECORD_ID.findall(use)) & set(RECORD_ID.findall(report_text))
                if selected or ids or whole or CONCLUSION_ONLY.search(use):
                    current += "\n" + (report_text if whole else selected or "\n".join(sorted(ids)))
                    report = ReportLifecycle("review" if review else "active", "现行使用者指定了所需依据", purpose, report.exit_condition)
                elif not current:
                    review += "\n" + report_text
                    report = ReportLifecycle("review", "现行使用者需要这份报告，须确认所需依据范围", purpose, report.exit_condition)
            if certainty == "review" and report.status == "active":
                report = ReportLifecycle("review", "报告仅由待复核来源引用，需确认实际使用者", report.current_use, report.exit_condition)
            order = {"completed": 0, "active": 1, "review": 2}
            previous = reports.get(path)
            if previous and report_routes[path] == certainty:
                winner = report if order[report.status] > order[previous.status] else previous
            else:
                winner = report
            if certainty == "current" or report_routes.get(path) != "current":
                if report_routes.get(path) != certainty:
                    report_uses[path].clear()
                report_uses[path].update(v for v in (scope[0].current_use, report.current_use) if v)
                reports[path] = ReportLifecycle(winner.status, winner.reason, " / ".join(sorted(report_uses[path])), winner.exit_condition)
                report_routes[path] = certainty
        if certainty == "review":
            review, current = current + "\n" + review, ""
        for target_map, certainty_out, fragment in ((currents, "current", current), (reviews, "review", review)):
            if fragment.strip() and fragment not in target_map[path]:
                target_map[path][fragment] = None
                queue.extend(_links_from(path, fragment, certainty_out))
    current_text = {p: "\n".join(parts) for p, parts in currents.items()}
    review_text = {}
    for path, parts in reviews.items():
        established = set(current_text.get(path, "").splitlines())
        remaining = [line for line in "\n".join(parts).splitlines() if line.strip() and line not in established]
        if remaining:
            review_text[path] = "\n".join(remaining)
    return ConsumerGraph(documents, current_text, review_text, reports)


def linked_project_documents(root: Path, starts: dict[Path, str], protected_sources: set[Path]) -> dict[Path, bytes]:
    """Compatibility view for callers needing raw bytes of current or unresolved sources."""
    graph = project_document_consumers(root, starts, protected_sources)
    return {p: data for p, data in graph.documents.items() if p not in graph.reports or p in graph.current or p in graph.review}
