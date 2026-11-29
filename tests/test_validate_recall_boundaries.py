import hashlib
import tempfile
import unittest
from pathlib import Path

from test_validate import VALIDATE


class WorklogRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'logic_readme.md').write_text('- scope: .\n', encoding='utf-8')
        self.slug = 'logic_version-20261013-101-test-active'
        (self.root / 'logic_change.md').write_text(
            '## CHG-20261013-101: live\n- status: implementing\n'
            '- proposal_revision: 2\n- version_slug: ' + self.slug + '\n', encoding='utf-8')
        self.worklog = self.root / 'logic_version/working' / self.slug / 'logic_temp.md'
        self.worklog.parent.mkdir(parents=True)
        self.worklog.write_text(
            '- version_id: VER-20261013-101\n- state: working\n'
            '- source_change_id: CHG-20261013-101\n- proposal_revision: 2\n'
            '- version_slug: ' + self.slug + '\n', encoding='utf-8')
        self.index = self.root / 'logic_version/index.md'
        self.row = ('| VER-20261013-101 | CHG-20261013-101 | working | '
                    f'[work](working/{self.slug}/logic_temp.md) |\n')
        self.index.write_text('## 活跃临时记录\n| version_id | change_id | state | path |\n'
                              '|---|---|---|---|\n' + self.row, encoding='utf-8')

    def run_check(self):
        result = VALIDATE.ValidationResult()
        VALIDATE.check_ver_registrations([], self.index, '', result)
        return result.errors

    def test_live_worklog_is_not_reported_as_missing_archive(self):
        self.assertEqual([], self.run_check())

    def test_missing_worklog_still_fails(self):
        self.worklog.unlink()
        self.assertTrue(self.run_check())

    def test_explicit_temp_path_binds_ledger_without_optional_slug(self):
        text = (self.root / 'logic_change.md').read_text(encoding='utf-8')
        text = text.replace('- version_slug: ' + self.slug,
                            '- temp_path: logic_version/working/' + self.slug + '/logic_temp.md')
        (self.root / 'logic_change.md').write_text(text, encoding='utf-8')
        self.assertEqual([], self.run_check())

    def test_wrong_revision_still_fails(self):
        text = self.worklog.read_text(encoding='utf-8').replace('revision: 2', 'revision: 3')
        self.worklog.write_text(text, encoding='utf-8')
        self.assertTrue(self.run_check())

    def test_outside_working_path_cannot_exempt_record(self):
        text = self.index.read_text(encoding='utf-8').replace('working/', 'records/')
        self.index.write_text(text, encoding='utf-8')
        self.assertTrue(self.run_check())

    def test_same_id_in_archive_table_still_requires_record(self):
        text = '## 决策记录\n| VER-20261013-101 | effective |\n' + self.index.read_text(encoding='utf-8')
        self.index.write_text(text, encoding='utf-8')
        self.assertTrue(any('没有对应记录文件' in e for e in self.run_check()))

    def test_closed_change_cannot_exempt_worklog(self):
        (self.root / 'logic_change.md').write_text('# no active changes\n', encoding='utf-8')
        self.assertTrue(self.run_check())

    def test_fenced_example_cannot_become_registration(self):
        text = '```markdown\n' + self.index.read_text(encoding='utf-8') + '```\n'
        self.index.write_text(text, encoding='utf-8')
        self.assertEqual([], self.run_check())


class AppendOnlySchemaTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.records = self.root / 'logic_version/records'
        self.records.mkdir(parents=True)
        (self.root / 'logic_readme.md').write_text('- scope: .\n', encoding='utf-8')
        (self.root / 'logic_change.md').write_text('# no changes\n', encoding='utf-8')
        self.original = self.records / 'logic_version-20261012-101-original.md'
        self.original.write_text('# Original decision\nPreserved source evidence.\n', encoding='utf-8')
        self.original_bytes = self.original.read_bytes()
        self.correction = self.records / 'logic_version-20261013-102-schema-supplement.md'
        headings = ('## 为什么做这个决策？\nSource evidence.\n## 影响范围\nDocumentation.\n'
                    '## 验证方式\nStatic review only.\n## 回滚方式\nKeep source.\n')
        self.correction.write_text(
            '- version_id: VER-20261013-102\n- date: 2026-10-13\n- status: correction\n'
            '- immutable: true\n- corrects: VER-20261012-101\n'
            '- corrected_record_sha256: ' + hashlib.sha256(self.original_bytes).hexdigest() + '\n'
            + headings + '\n```recall-schema-supplement\n'
            '- version_id: VER-20261012-101\n- date: 2026-10-12\n- status: effective\n'
            + headings + '```\n', encoding='utf-8')
        (self.root / 'logic_version/index.md').write_text(
            '| VER-20261012-101 | original |\n| VER-20261013-102 | supplement |\n', encoding='utf-8')

    def run_check(self):
        result = VALIDATE.ValidationResult()
        VALIDATE._validate_version_records(self.root, self.root / 'logic_version', '', [], result)
        return result

    def test_valid_supplement_resolves_format_without_modifying_source(self):
        result = self.run_check()
        self.assertEqual([], result.errors)
        self.assertEqual(self.original_bytes, self.original.read_bytes())
        self.assertTrue(any('原字节保持不变' in m for m in result.info))
        self.assertTrue(any('1 份历史记录' in m for m in result.info))
        self.assertFalse(any('现行规则' in m for m in result.warnings))
        (self.root / 'logic_version/index.md').write_text('', encoding='utf-8')
        self.assertTrue(any('VER-20261013-102 未登记' in m for m in self.run_check().warnings))

    def test_changed_source_bytes_invalidate_supplement(self):
        self.original.write_bytes(self.original_bytes + b'changed\n')
        result = self.run_check()
        self.assertTrue(any('SHA256 绑定无效' in m for m in result.errors))

    def test_supplement_cannot_claim_a_mismatched_target_identity(self):
        content = b'- version_id: VER-20261012-999\n' + self.original_bytes
        self.original.write_bytes(content)
        text = self.correction.read_text(encoding='utf-8')
        digest = hashlib.sha256(self.original_bytes).hexdigest()
        self.correction.write_text(text.replace(digest, hashlib.sha256(content).hexdigest()), encoding='utf-8')
        result = self.run_check()
        self.assertTrue(any('未绑定到唯一、不同的归档原件' in m for m in result.errors))

    def test_wrong_target_cannot_fix_original(self):
        text = self.correction.read_text(encoding='utf-8').replace('corrects: VER-20261012-101',
                                                                 'corrects: VER-20261012-999')
        self.correction.write_text(text, encoding='utf-8')
        self.assertTrue(self.run_check().errors)

    def test_nonfinal_correction_cannot_fix_original(self):
        text = self.correction.read_text(encoding='utf-8').replace('immutable: true', 'immutable: false')
        self.correction.write_text(text, encoding='utf-8')
        self.assertTrue(self.run_check().errors)

    def test_missing_correction_sections_cannot_fix_original(self):
        text = self.correction.read_text(encoding='utf-8').replace('## 验证方式', '## Other')
        self.correction.write_text(text, encoding='utf-8')
        self.assertTrue(self.run_check().errors)

    def test_payload_cannot_supply_own_correction_schema(self):
        text = self.correction.read_text(encoding='utf-8')
        outer, payload = text.split('```recall-schema-supplement', 1)
        self.correction.write_text(outer.replace('## 验证方式', '## Other') +
                                   '```recall-schema-supplement' + payload, encoding='utf-8')
        self.assertTrue(self.run_check().errors)


class HistoricalFormatTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.readme = '- scope: .\n- governance_mode: personal\n'
        (self.root / 'logic_readme.md').write_text(self.readme, encoding='utf-8')
        self.ledger = self.root / 'logic_change.md'
        self.ledger.write_text('# Tasks\n', encoding='utf-8')
        records = self.root / 'logic_version/records'
        records.mkdir(parents=True)
        self.record = records / 'logic_version-20261120-022-retired.md'
        self.record.write_text('- version_id: VER-20261120-022\n- date: 2026-11-20\n- status: effective\n'
                               '- change_id: CHG-20261120-012\n- after_commit: none\n\n'
                               '当时的运行路径和结果。\n', encoding='utf-8')
        self.index = self.root / 'logic_version/index.md'
        self.index.write_text('| version_id | date | status | summary | record |\n|---|---|---|---|---|\n'
                              f'| VER-20261120-022 | 2026-11-20 | effective | retired | [record](records/{self.record.name}) |\n',
                              encoding='utf-8')

    def commit_original(self):
        for args in (['init', '-q'], ['add', '--', 'logic_version'],
                     ['-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
                      '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Existing archive']):
            ok, _, err = VALIDATE.run_git(args, cwd=self.root)
            self.assertTrue(ok, err)

    def check(self, readme=None):
        result = VALIDATE.ValidationResult()
        current = self.readme if readme is None else readme
        (self.root / 'logic_readme.md').write_text(current, encoding='utf-8')
        VALIDATE._validate_version_records(self.root, self.index.parent, current, [], result)
        return result

    def test_trace_only_committed_original_keeps_its_visible_evidence_gap(self):
        self.commit_original()
        readme = self.readme + ('\n## 最近有效决策索引\n### 已收尾（仅追溯）\n'
                               f'| VER-20261120-022 | [旧依据](logic_version/records/{self.record.name}) |\n')
        result = self.check(readme)
        self.assertEqual([], result.errors)
        self.assertEqual([], result.warnings)
        self.assertTrue(any('历史来源缺口' in m for m in result.info))
        self.assertTrue(any('旧档章节' in m for m in result.info))
        self.assertTrue(any('1 份历史记录' in m for m in result.info))

    def test_new_unrecoverable_current_and_formal_records_keep_schema_checks(self):
        self.assertTrue(self.check().errors)
        self.commit_original()
        current = f'| RULE-001 | key | 规则 | 理由 | [当时决定](logic_version/records/{self.record.name}) |\n'
        for readme in (self.readme + current, self.readme.replace('personal', 'collaborative')):
            with self.subTest(readme=readme):
                result = self.check(readme)
                self.assertTrue(any('缺少必填字段' in m for m in result.errors))
                self.assertTrue(any('缺少需求拆解字段' in m for m in result.warnings))
        self.ledger.write_text('## CHG-20261129-002: 复核\n- status: verifying\n使用 VER-20261120-022 验收。\n',
                               encoding='utf-8')
        self.assertTrue(self.check().errors)

    def test_past_report_link_does_not_require_backfilling_retired_record(self):
        self.commit_original()
        report = self.root / 'audit.md'
        source = f'[原件](logic_version/records/{self.record.name})'
        readme = self.readme + '\n[核对结果](audit.md)\n'
        report.write_text('# 一次性核对报告\n- report_status: completed\n\n'
                          f'核对已完成。\n\n## 已核对\n{source}\n', encoding='utf-8')
        result = self.check(readme)
        self.assertFalse(result.errors)
        self.assertTrue(any('旧档章节' in item for item in result.info))
        report.write_text(f'# 核对报告\n- report_status: active\n- current_use: 回滚时需按 {source} 恢复\n',
                          encoding='utf-8')
        self.assertTrue(self.check(readme).errors)

    def test_changed_working_copy_cannot_rely_on_an_older_git_blob(self):
        self.commit_original()
        previous = self.record.read_text(encoding='utf-8')
        self.record.write_text(previous + '本轮新增但尚未验证的结论。\n', encoding='utf-8')
        self.assertTrue(any('缺少必填字段' in m for m in self.check().errors))

    def test_explicit_audit_retention_keeps_its_evidence_requirements(self):
        old = self.record.read_text(encoding='utf-8')
        self.record.write_text('- history_retention: full\n' + old, encoding='utf-8')
        self.commit_original()
        result = self.check()
        self.assertTrue(any('缺少必填字段' in m for m in result.errors))
        self.assertTrue(any('缺少需求拆解字段' in m for m in result.warnings))

    def test_current_record_path_must_match_the_file_even_if_id_exists(self):
        result = VALIDATE.ValidationResult()
        domain = ('| rule_id | 决策记录 | 规则 |\n|---|---|---|\n'
                  '| RULE-001 | [依据](../logic_version/records/logic_version-20261120-022-abandoned.md) '
                  '| 背景 VER-20260101-999 |\n')
        VALIDATE.check_ver_registrations([self.record], self.index, self.readme, result, [domain])
        self.assertEqual(len(result.errors), 1, result.errors)
        self.assertIn('abandoned.md', result.errors[0])


if __name__ == '__main__':
    unittest.main()
