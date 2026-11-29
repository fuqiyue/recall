"""Verify append-only requirement evidence against the proposal's historical Git bytes."""

import hashlib
import re
from pathlib import Path

from recall_common import CHANGE_ID_PATTERN, git_output, read_git_blob, run_git
from record_context import unique_archived_records

FIELDS = ('raw_request', 'decomposition', 'fit_analysis')
SNAPSHOT = 'recall-requirement-snapshot'
FENCE = re.compile(r'^ {0,3}(\x60{3,}|~{3,})(.*)$')
REQUIREMENT = re.compile(r'^- (raw_request|decomposition|fit_analysis):[ \t]*(.*)$')
CHANGE_HEADING = re.compile(rf'^##[ \t]+({CHANGE_ID_PATTERN})(?=[:： \t]|$)', re.I | re.M)


def _sections(text):
    """Extract explicitly tagged outer fences, keeping examples out of metadata."""
    visible, blocks = [], []
    fence = ''
    payload = None
    for line in text.replace('\r\n', '\n').split('\n'):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                if payload is not None:
                    blocks.append('\n'.join(payload))
                fence, payload = '', None
            elif payload is not None:
                payload.append(line)
        elif marker:
            fence = marker[1]
            visible.append('##')  # Opaque boundary between independent Markdown blocks.
            if marker[2].strip() == SNAPSHOT:
                payload = []
        else:
            visible.append(line)
    if payload is not None:
        blocks.append(None)  # A truncated proof must not become an accepted example.
    return '\n'.join(visible), blocks


def _value(text, field):
    matches = re.findall(rf'(?m)^- {field}:[ \t]*([^\n]*)$', text)
    if len(matches) != 1 or not matches[0].strip():
        raise ValueError(f'{field} 须有唯一非空值')
    return matches[0].strip()


def _requirement_fields(text, *, payload=False, partial=False):
    lines = text.split('\n')
    result = {}
    index = 0
    while index < len(lines):
        match = REQUIREMENT.match(lines[index])
        if not match:
            if payload and lines[index].strip():
                raise ValueError('快照含有需求三字段以外的内容')
            index += 1
            continue
        name, first = match.groups()
        start = index
        index += 1
        while index < len(lines):
            line = lines[index]
            if line and not line.startswith((' ', '\t')):
                if not lines[index - 1].strip() or re.match(r'^(?:[-*+#>|]|\d+[.)]\s)', line):
                    break
            index += 1
        end = index
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        value = '\n'.join([first, *lines[start + 1:end]]).strip()
        if first.strip() in {'>', '>-', '>+', '|', '|-', '|+'}:
            value = '\n'.join(lines[start + 1:end]).strip()
        if (name in result or value.casefold() in {'', '-', 'none', 'n/a', 'unknown', '...', 'tbd', 'todo', '待填写'}
                or re.fullmatch(r'<[^<>]+>', value)):
            raise ValueError(f'{name} 重复、为空或仍是占位')
        result[name] = '\n'.join(lines[start:end])
    if not partial and set(result) != set(FIELDS):
        raise ValueError('快照或历史提案缺少需求字段')
    return result


def _historical_proposal(root, target, commit, source, change_id, revision):
    if not re.fullmatch('[0-9a-f]{40}', commit) or git_output(['cat-file', '-t', commit], cwd=root) != 'commit':
        raise ValueError('需求来源须为本仓完整 Git 提交号')
    if not re.fullmatch(r'logic_changes/[^/\\:\x00-\x1f]+/logic_change\.md', source) or source.split('/')[1] in {'.', '..'}:
        raise ValueError('需求来源路径须指向单一任务正文')
    rel = target.resolve().relative_to(root.resolve()).as_posix()
    additions = git_output(['log', '--reverse', '--format=%H', '--diff-filter=A', 'HEAD', '--', rel], cwd=root)
    if not additions or not run_git(['merge-base', '--is-ancestor', commit, additions.splitlines()[0]], cwd=root)[0]:
        raise ValueError('需求来源须在原 VER 首次入库时或之前')
    prefix = git_output(['rev-parse', '--show-prefix'], cwd=root)
    if prefix is None:
        raise ValueError('无法定位该项目的 Git 根')
    first = additions.splitlines()[0]
    archived = read_git_blob(f'{first}:{prefix}{rel}', cwd=root)
    if archived is None:
        raise ValueError('无法读取首次归档的 VER')
    archived_text, _ = _sections(archived.decode('utf-8'))
    if (_value(archived_text, 'change_id').casefold() != change_id.casefold()
            or _value(archived_text, 'proposal_revision') != revision):
        raise ValueError('当前原件的 CHG 或版本与首次归档不符')
    data = read_git_blob(f'{commit}:{prefix}{source}', cwd=root)
    if data is None:
        raise ValueError('在该提交中无法读取提案')
    return data.decode('utf-8', errors='strict').replace('\r\n', '\n')


def _verified_target(root, path, metadata, blocks, texts, identities):
    target = identities.get(_value(metadata, 'corrects').casefold())
    if (identities.get(_value(metadata, 'version_id').casefold()) != path or target is None or target == path
            or _value(metadata, 'status').casefold() != 'correction' or _value(metadata, 'immutable') != 'true'):
        raise ValueError('勘误必须定稿并指向唯一、不同的归档原件')
    if len(blocks) != 1 or blocks[0] is None:
        raise ValueError('须有一个完整需求快照围栏')
    if target.is_symlink() or not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('原件位于项目外或是链接')
    if hashlib.sha256(target.read_bytes()).hexdigest() != _value(metadata, 'corrected_record_sha256'):
        raise ValueError('原件 SHA256 不符')
    original, _ = _sections(texts[target])
    change_id = _value(original, 'change_id')
    revision = _value(original, 'proposal_revision')
    proposal = _historical_proposal(root, target, _value(metadata, 'requirement_source_commit'),
                                    _value(metadata, 'requirement_source_path'), change_id, revision)
    proposal, _ = _sections(proposal)
    headings = list(CHANGE_HEADING.finditer(proposal))
    if len(headings) != 1 or headings[0][1].casefold() != change_id.casefold():
        raise ValueError('Git 提案标题与原件 CHG 不唯一或不一致')
    body = proposal[headings[0].end():]
    if (_value(body, 'change_id').casefold() != change_id.casefold() or not re.fullmatch(r'[1-9]\d*', revision)
            or _value(body, 'proposal_revision') != revision):
        raise ValueError('原件与 Git 提案的 CHG 或修订版不一致')
    historical = _requirement_fields(body)
    if any(historical[key] != value for key, value in _requirement_fields(original, partial=True).items()):
        raise ValueError('追加证明与原件已记载的需求字段冲突')
    if _requirement_fields(blocks[0], payload=True) != historical:
        raise ValueError('三个字段与历史提案逐字不一致')
    return target


def verified_requirement_supplements(root, texts, states, result=None):
    """Return target -> proven corrections. A malformed declared proof stays visible."""
    identities = unique_archived_records(texts, states)
    verified = {}
    for path, text in texts.items():
        metadata, blocks = _sections(text)
        if not blocks and not re.search(r'(?m)^- requirement_source_(?:commit|path):', metadata):
            continue
        try:
            target = _verified_target(Path(root), path, metadata, blocks, texts, identities)
        except (OSError, ValueError) as error:
            if result is not None:
                result.add_error(f'{path.name} 归档需求追加证明无效：{error}')
            continue
        verified.setdefault(target, set()).add(path)
    return verified
