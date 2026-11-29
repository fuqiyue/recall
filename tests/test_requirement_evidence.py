"""Git-backed regression tests for append-only requirement snapshots."""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from recall_common import run_git
from requirement_evidence import verified_requirement_supplements


class Errors:
    def __init__(self):
        self.messages = []

    def add_error(self, message):
        self.messages.append(message)


class RequirementEvidenceTests(unittest.TestCase):
    sections = '\n## 为什么做这个决策？\nsource\n## 影响范围\nrecord\n## 验证方式\ntest\n## 回滚方式\nappend\n'
    raw = '- raw_request: >-\n  保留  原文  \n\n  and its punctuation.'
    decomposition = '- decomposition: 分两步，先 A 再 B。'
    fit = '- fit_analysis: matches the existing API  '
    source_name = 'logic_changes/需求/logic_change.md'
    change = 'CHG-20261117-TASK'
    target_id = 'VER-20261117-010'
    correction_id = 'VER-20261118-010'

    def git(self, *args):
        ok, out, err = run_git(args, cwd=self.root)
        self.assertTrue(ok, err)
        return out

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Recall test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'core.autocrlf', 'false')
        self.source = self.root / self.source_name
        self.source.parent.mkdir(parents=True)
        self.proposal = (f'## {self.change}: history\n- change_id: {self.change}\n'
                         f'- proposal_revision: 2\n{self.raw}\n- plan: preserve\n{self.fit}\n{self.decomposition}')
        self.source.write_bytes(self.proposal.replace('\n', '\r\n').encode())
        self.git('add', '.')
        self.git('commit', '-qm', 'proposal')
        self.source_commit = self.git('rev-parse', 'HEAD')
        records = self.root / 'logic_version/records'
        records.mkdir(parents=True)
        self.target = records / 'logic_version-20261117-010-ordinary.md'
        self.correction = records / 'logic_version-20261118-010-correction.md'
        self.original = (f'# record\n- version_id: {self.target_id}\n- immutable: true\n'
                         f'- change_id: {self.change}\n- proposal_revision: 2\n- date: 2026-11-17\n- status: effective\n' + self.sections)
        self.target.write_bytes(self.original.encode())
        self.git('add', '.')
        self.git('commit', '-qm', 'archive')

    def proof(self):
        return (f'# correction\n- version_id: {self.correction_id}\n- immutable: true\n'
                f'- status: correction\n- date: 2026-11-18\n- corrects: {self.target_id}\n'
                f'- corrected_record_sha256: {hashlib.sha256(self.target.read_bytes()).hexdigest()}\n'
                f'- requirement_source_commit: {self.source_commit}\n- requirement_source_path: {self.source_name}\n'
                + self.sections + f'\x60\x60\x60recall-requirement-snapshot\n{self.raw}\n{self.decomposition}\n{self.fit}\n\x60\x60\x60\n')

    def validate(self, proof=None, extra=None, state='archived'):
        texts = {self.target: self.target.read_text('utf-8'), self.correction: proof if proof is not None else self.proof()}
        texts.update(extra or {})
        states = dict.fromkeys(texts, 'archived')
        states[self.correction] = state
        errors = Errors()
        verified = verified_requirement_supplements(self.root, texts, states, errors)
        return verified, errors.messages

    def assert_invalid(self, proof, **kwargs):
        verified, errors = self.validate(proof, **kwargs)
        self.assertEqual(verified, {})
        self.assertTrue(errors)

    def test_accepts_exact_original_fields_including_spaces_and_multiline(self):
        self.source.unlink()  # The only copy available to the reader is the Git blob.
        self.assertEqual(self.validate(), ({self.target: {self.correction}}, []))

    def test_requires_verbatim_text_and_one_real_block(self):
        good = self.proof()
        tag = '\x60\x60\x60recall-requirement-snapshot'
        for bad in (good.replace('  原文  ', ' 原文  '), good.replace(self.fit, self.fit.rstrip()),
                    good.replace(self.decomposition, self.fit), good.replace(self.fit, self.fit + '\n- another: x'),
                    good.replace(tag, '\x60\x60\x60\x60example\n' + tag) + '\x60\x60\x60\x60\n',
                    good.replace(tag, tag + '\n' + self.fit), good[:-4], good + good[good.index(tag):]):
            with self.subTest(bad=bad[-100:]):
                self.assert_invalid(bad)

    def test_source_identity_version_contents_and_path_are_bound(self):
        good = self.proof()
        for key, value in [(self.target_id, self.correction_id), (self.correction_id, self.target_id),
                           ('immutable: true', 'immutable: false'), ('status: correction', 'status: effective'),
                           ('corrected_record_sha256:', 'wrong_digest:'),
                           (self.source_commit, self.source_commit[:8]), (self.source_commit, 'b' * 40),
                           (self.source_name, 'logic_changes/../logic_change.md'), (self.source_name, 'outside.md'),
                           (self.source_name, 'logic_changes/missing/logic_change.md')]:
            with self.subTest(value=value):
                self.assert_invalid(good.replace(key, value))
        self.assert_invalid(good, state='draft')
        self.assert_invalid(good, extra={self.target.with_name('logic_version-20261117-010-duplicate.md'): self.original})
        self.target.write_bytes(self.target.read_bytes() + b'\n')
        self.assert_invalid(good)
        for old, new in [(self.change, 'CHG-20261117-OTHER'), ('revision: 2', 'revision: 3')]:
            self.target.write_bytes(self.original.replace(old, new).encode())
            self.assert_invalid(self.proof())

    def test_cannot_replace_existing_contradictory_text(self):
        self.target.write_bytes((self.original + '- raw_request: different wording\n').encode())
        self.assert_invalid(self.proof())

    def test_later_git_commit_cannot_rewrite_archived_requirements(self):
        self.source.write_text(self.proposal.replace('punctuation.', 'replacement.'), encoding='utf-8')
        self.git('add', '.')
        self.git('commit', '-qm', 'new scope')
        self.source_commit = self.git('rev-parse', 'HEAD')
        self.assert_invalid(self.proof().replace('punctuation.', 'replacement.'))

    def test_rejects_invalid_or_ambiguous_historical_proposal(self):
        base = self.git('rev-parse', 'HEAD')
        for name, bad in (
            ('duplicate heading', self.proposal + f'\n## {self.change}: duplicate'),
            ('mismatched title', self.proposal.replace('## ' + self.change, '## CHG-20261117-OTHER')),
            ('duplicate field', self.proposal + '\n' + self.raw),
            ('fenced field', self.proposal.replace(self.fit, '\x60\x60\x60text\n' + self.fit + '\n\x60\x60\x60')),
            ('placeholder', self.proposal.replace(self.decomposition, '- decomposition: none')),
            ('invalid UTF-8', self.proposal.encode() + b'\xff')
        ):
            with self.subTest(name=name):
                self.git('checkout', '-q', base, '--detach')
                self.git('rm', '-q', str(self.target.relative_to(self.root)))
                self.git('commit', '-qm', 'remove old record')
                self.source.write_bytes(bad.encode() if isinstance(bad, str) else bad)
                self.git('add', '.')
                self.git('commit', '-qm', 'second proposal')
                self.source_commit = self.git('rev-parse', 'HEAD')
                # Use a newly introduced archive path for this independent branch.
                target = self.target
                self.target = target.with_name('logic_version-20261117-010-second.md')
                self.target.parent.mkdir(parents=True, exist_ok=True)
                self.target.write_bytes(self.original.encode())
                self.git('add', '.')
                self.git('commit', '-qm', 'new archive')
                altered = self.proof()
                if name == 'placeholder':
                    altered = altered.replace(self.decomposition, '- decomposition: none')
                self.assert_invalid(altered)
                self.target = target

    def test_real_validator_requires_history_index_and_rejects_tampering(self):
        from validate import ValidationResult, _validate_version_records

        versions = self.target.parent.parent
        (versions / 'index.md').write_text(f'| {self.target_id} | original |\n', encoding='utf-8')
        missing = self.target.name + ' 关联 ' + self.change + ' 但缺少需求拆解字段'

        def validate_records():
            result = ValidationResult()
            _validate_version_records(self.root, versions, '', [], result)
            return '\n'.join(result.warnings), '\n'.join(result.errors)

        self.assertIn(missing, validate_records()[0])
        self.correction.write_text(self.proof(), encoding='utf-8')
        warnings, _ = validate_records()
        self.assertNotIn(missing, warnings)
        self.assertIn(self.correction_id + ' 未登记到', warnings)
        self.assertNotIn(self.target_id + ' 未被现行文档引用', warnings)
        self.correction.write_text(self.proof().replace(self.fit, self.fit.rstrip()), encoding='utf-8')
        warnings, errors = validate_records()
        self.assertIn(missing, warnings)
        self.assertIn('归档需求追加证明无效', errors)
