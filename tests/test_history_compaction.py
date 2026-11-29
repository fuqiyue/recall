# -*- coding: utf-8 -*-
"""History retirement through the normal preview, write and recovery boundaries."""

import json
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compact_history
from recall_common import read_git_blob, run_git


class CompactHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.root = self.repo / "exam"
        self.records = self.root / "logic_version/records"
        self.records.mkdir(parents=True)
        self.git("init", "-q")
        self.git("config", "user.name", "Recall Test")
        self.git("config", "user.email", "recall@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "core.hooksPath", str(self.repo / "unused-hooks"))
        self.readme = self.root / "logic_readme.md"
        self.index = self.root / "logic_version/index.md"
        self.old = self.record(1, "old")
        self.new = self.record(2, "current")
        self.readme.write_text("# 项目\n\n" + self.rule(self.old, self.new), encoding="utf-8")
        self.index.write_text("| version_id | date | status | summary | record |\n"
                              "|---|---|---|---|---|\n" + self.row(self.old) + self.row(self.new), encoding="utf-8")

    def git(self, *args):
        ok, result, error = run_git(args, cwd=self.repo)
        self.assertTrue(ok, error)
        return result

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def record(self, number, title, fields="", status="effective"):
        path = self.records / f"logic_version-20261129-{number:03d}-{title}.md"
        identity = compact_history.record_id(path.name)
        path.write_text(f"# {identity}\n- version_id: {identity}\n- status: {status}\n{fields}", encoding="utf-8")
        return path

    def link(self, path, prefix=""):
        return f"[{compact_history.record_id(path.name)}]({prefix}logic_version/records/{path.name})"

    def rule(self, *records, prefix=""):
        links = "；".join(self.link(path, prefix) for path in records)
        return "| rule_id | 决策记录 | 行为 |\n|---|---|---|\n" + f"| RULE-001 | {links} | 生效 |\n"

    def row(self, path):
        return f"| {compact_history.record_id(path.name)} | 2026-11-29 | effective | 示例 | [记录](records/{path.name}) |\n"

    def append(self, path, text):
        with path.open("a", encoding="utf-8") as stream:
            stream.write(text)

    def plan(self):
        return compact_history.build_plan(self.root)

    def cli(self, *options):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/recall.py"), "compact",
                                 "--project", str(self.root), "--json", *options],
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def local_cli(self, *options):
        output = io.StringIO()
        with redirect_stdout(output):
            code = compact_history.main(["--project", str(self.root), *options])
        return code, output.getvalue()

    def correction_chain(self):
        original = self.record(3, "original", "original bytes\r\n")
        correction = self.record(4, "correction", f"- corrects: {compact_history.record_id(original.name)}\n",
                                 status="correction")
        last = self.record(5, "last", f"- corrects: {compact_history.record_id(correction.name)}\n",
                           status="correction")
        for path in (original, correction, last):
            self.append(self.index, self.row(path))
        self.append(self.readme, f"\n## 仅追溯\n原条目 {self.link(original)}；独立项 {self.link(self.old)}。\n")
        self.commit()
        return original, correction, last

    def test_preview_and_write_preserve_trace_information_and_leave_no_local_link(self):
        remote = f"[外部记录](https://example.invalid/logic_version/records/{self.old.name})"
        self.append(self.readme, f"\n### 已取代的交付（仅追溯）\n\n旧行为的原因见{self.link(self.old)}。{remote}\n")
        original_doc = self.readme.read_bytes()
        original_record = self.old.read_bytes()
        commit = self.commit()
        preview = self.cli()
        self.assertEqual(preview["removed"], [self.old.name])
        self.assertEqual(preview["recovery_commits"][self.old.name], commit)
        self.assertIn("仅追溯", " ".join(preview["reasons"][self.old.name]))
        self.assertEqual(original_doc, self.readme.read_bytes())
        self.assertTrue(self.old.exists())
        self.assertTrue(self.cli("--write")["write"])
        locator = f"{commit}:exam/logic_version/records/{self.old.name}"
        updated = self.readme.read_text(encoding="utf-8")
        self.assertIn(locator, updated)
        self.assertIn("旧行为的原因", updated)
        self.assertIn(remote, updated)
        self.assertNotIn(self.link(self.old), updated)
        self.assertIn(self.link(self.new), updated)
        self.assertEqual(read_git_blob(locator, cwd=self.repo), original_record)
        self.assertNotIn(self.old.name, self.index.read_text(encoding="utf-8"))
        self.assertIn(self.new.name, self.index.read_text(encoding="utf-8"))
        self.assertFalse(self.old.exists())
        self.assertEqual(self.plan().removed, ())

    def test_registered_module_outside_logic_domains_and_active_task_are_preserved(self):
        module = self.root / "miniprogram"
        module.mkdir()
        self.append(self.readme, "\n## 范围登记表\n| module_id | scope_path | membership | doc_policy |\n"
                    "|---|---|---|---|\n| MOD-MINI | miniprogram | in-system | readme-only |\n")
        (module / "logic_readme.md").write_text(self.rule(self.old, prefix="../"), encoding="utf-8")
        draft = self.record(3, "draft", "- immutable: false\n- change_id: CHG-20261129-001\n"
                            "- proposal_revision: 1\n- version_slug: logic_version-20261129-003-draft\n")
        evidence = self.record(4, "evidence")
        full = self.record(5, "full", "- history_retention: full\n")
        task = self.root / "logic_changes" / "work" / "logic_change.md"
        task.parent.mkdir(parents=True)
        task.write_text(f"## CHG-20261129-001: 验证\n- status: implementing\n- proposal_revision: 1\n"
                        f"- version_slug: {draft.stem}\n复核依据 {compact_history.record_id(evidence.name)}\n", encoding="utf-8")
        self.commit()
        plan = self.plan()
        self.assertEqual(set(plan.retained), {self.old.name, self.new.name, draft.name, evidence.name, full.name})
        self.assertIn("miniprogram", " ".join(plan.reasons[self.old.name]))
        self.assertIn("在办任务", " ".join(plan.reasons[draft.name]))
        self.assertIn("在办任务", " ".join(plan.reasons[evidence.name]))
        self.assertFalse(plan.removed)

    def test_both_directions_of_corrections_and_retained_links(self):
        original = self.record(3, "original")
        supplement = self.record(4, "supplement", f"- corrects: `{compact_history.record_id(original.name)}`\n",
                                 status="correction")
        self.append(supplement, f"[附带依据]({self.old.name})\n")
        self.append(self.readme, "\n## 有效决策索引\n" + self.link(original) + "\n")
        self.commit()
        plan = self.plan()
        self.assertTrue({original.name, supplement.name, self.old.name}.issubset(plan.retained))
        self.readme.write_text(self.rule(supplement), encoding="utf-8")
        self.assertIn(original.name, self.plan().retained)

    def test_unknown_links_and_partial_trace_anchors_need_review(self):
        anchor = self.record(3, "anchored")
        fragment = self.link(anchor).replace(".md)", ".md#details)")
        foreign = f"[参考](https://elsewhere.invalid/logic_version/records/{self.new.name})"
        self.append(self.readme, f"\n现在还需用{self.link(self.old)}。{foreign}\n\n## 仅追溯\n{fragment}\n")
        self.commit()
        plan = self.plan()
        self.assertIn(self.old.name, plan.blocked)
        self.assertIn(anchor.name, plan.blocked)
        self.assertFalse(plan.removed)

    def test_trace_table_successor_is_still_a_current_dependency(self):
        successor = self.record(3, "replacement")
        self.append(self.readme, "\n### 交付（仅追溯）\n| version_id | 现行去向 | 决策记录 |\n"
                    f"|---|---|---|\n| {compact_history.record_id(self.old.name)} | {self.link(successor)} | {self.link(self.old)} |\n")
        self.commit()
        plan = self.plan()
        self.assertIn(successor.name, plan.retained)
        self.assertIn(self.old.name, plan.removed)
        compact_history.apply_plan(plan)
        self.assertIn(self.link(successor), self.readme.read_text(encoding="utf-8"))

    def test_dont_overwrite_custom_index_rows_or_pending_cleanup_evidence(self):
        pending = self.record(3, "pending")
        self.index.write_text(f"| version_id | date | status | summary | record | 自定义结论 |\n"
                              f"|---|---|---|---|---|---|\n{self.row(self.old).rstrip()} 需验收 |\n\n"
                              f"## 待清理文件\n| task_id | archive |\n|---|---|\n| CHG-20261129-001 | records/{pending.name} |\n",
                              encoding="utf-8")
        self.commit()
        plan = self.plan()
        self.assertFalse(plan.removed)
        self.assertIn(self.old.name, plan.blocked)
        self.assertIn(pending.name, plan.blocked)

    def test_handbook_dependencies_follow_live_links_and_ignore_bare_mentions(self):
        cited = self.record(3, "handbook-source")
        mentioned = self.record(4, "incident-id")
        unclear = self.record(5, "old-reference")
        docs = self.root / "docs"
        docs.mkdir()
        self.append(self.readme, "\n日常操作见[文档入口](docs/README.md)。\n")
        (docs / "README.md").write_text("[运维手册](operations.md)\n[杂记](notes.md)\n", encoding="utf-8")
        (docs / "notes.md").write_text("# 杂记\n" + self.link(unclear, "../"), encoding="utf-8")
        handbook = docs / "operations.md"
        handbook.write_text(f"运行时请核对 {self.link(cited, '../')}。\n"
                            f"已处理事项编号 {compact_history.record_id(mentioned.name)}。\n", encoding="utf-8")
        self.commit()
        original = handbook.read_bytes()
        plan = self.plan()
        self.assertIn(cited.name, plan.retained)
        self.assertNotIn(cited.name, plan.blocked)
        self.assertIn("docs/operations.md", " ".join(plan.reasons[cited.name]))
        self.assertIn("docs/notes.md", " ".join(plan.blocked[unclear.name]))
        self.assertIn(mentioned.name, plan.removed)
        compact_history.apply_plan(plan)
        self.assertTrue(cited.exists())
        self.assertEqual(handbook.read_bytes(), original)

    def test_finished_audit_of_213_records_releases_only_items_without_another_use(self):
        checked = [self.record(number, "checked") for number in range(10, 223)]
        docs = self.root / "docs"
        docs.mkdir()
        self.append(self.readme, "\n[项目文档](docs/README.md)\n")
        navigation = docs / "README.md"
        navigation.write_text("[核对结果](audit.md)\n[运维手册](operations.md)\n", encoding="utf-8")
        handbook = docs / "operations.md"
        handbook.write_text("回滚前依照 " + self.link(checked[0], "../") + "。", encoding="utf-8")
        task = self.root / "logic_changes/release/logic_change.md"
        task.parent.mkdir(parents=True)
        task.write_text("## CHG-20261129-009: 发布验证\n- status: verifying\n"
                        f"验收时核对 {compact_history.record_id(checked[1].name)}\n", encoding="utf-8")
        report = docs / "audit.md"
        report.write_text("# 一次性 Git 核对报告\n- report_status: completed\n"
                          "- exit_condition: 核对完成并移交异常项\n\n"
                          "本次核对已完成，未决项为零。\n\n## 已核对明细\n"
                          + "\n".join(self.link(item, "../") for item in checked), encoding="utf-8")
        commit = self.commit()
        self.append(checked[-1], "\n本地独有的修订\n")

        before = report.read_bytes()
        preview = self.cli()
        assessment = preview["process_reports"]["docs/audit.md"]
        self.assertEqual(assessment["status"], "completed")
        self.assertEqual(assessment["past_reference_count"], 213)
        self.assertEqual(assessment["current_records"], [])
        self.assertEqual(set(preview["after_source_cleanup"]), {p.name for p in checked[2:-1]})
        self.assertEqual(preview["after_source_cleanup"][checked[2].name], ["docs/audit.md"])
        self.assertEqual(preview["recovery_commits"][checked[2].name], commit)
        self.assertTrue({checked[0].name, checked[1].name, checked[-1].name}.issubset(preview["retained"]))
        self.assertIn(checked[-1].name, preview["blocked"])
        self.assertIn("docs/operations.md", " ".join(preview["reasons"][checked[0].name]))
        self.assertTrue(self.old.exists())
        self.assertEqual(report.read_bytes(), before)

        # The history command can act on an unrelated record immediately. The
        # report and its owner-controlled navigation belong to task closure.
        self.assertEqual(self.cli("--write")["removed"], [self.old.name])
        self.assertFalse(self.old.exists())
        self.assertEqual(report.read_bytes(), before)
        self.assertTrue(all(path.exists() for path in checked))
        navigation.write_text("[运维手册](operations.md)\n", encoding="utf-8")
        report.unlink()
        ready = self.plan()
        self.assertFalse(ready.after_source_cleanup)
        self.assertEqual(set(ready.removed), {p.name for p in checked[2:-1]})
        compact_history.apply_plan(ready)
        self.assertTrue(checked[0].exists() and checked[1].exists() and checked[-1].exists())
        self.assertFalse(any(path.exists() for path in checked[2:-1]))

    def test_closed_report_preserves_navigation_until_its_chain_can_exit(self):
        dependent = self.record(3, "linked")
        self.append(self.old, f"相关资料 [链接]({dependent.name})\n")
        report = self.root / "result.md"
        self.append(self.readme, "\n[核对结果](result.md)\n")
        report.write_text("# 一次性核对报告\n- report_status: completed\n"
                          "本次核对已完成，未决项为零。\n\n## 已核对\n" + self.link(self.old), encoding="utf-8")
        self.commit()
        plan = self.plan()
        for path in (self.old, dependent):
            self.assertIn(path.name, plan.after_source_cleanup)
            self.assertNotIn(path.name, plan.retained)
            self.assertNotIn(path.name, plan.blocked)
        self.assertEqual(plan.after_source_cleanup[dependent.name], ["result.md"])
        report.write_text(report.read_text(encoding="utf-8") + "\n- current_use: 上线时核对 "
                          + self.link(self.old), encoding="utf-8")
        self.assertNotEqual(self.plan(), plan)

    def test_mixed_report_explains_only_its_actual_use_and_its_outstanding_item(self):
        rollback = self.record(3, "rollback")
        pending = self.record(4, "open")
        report = self.root / "check.md"
        self.append(self.readme, "\n[本轮核对材料](check.md)\n")
        report.write_text(
            "# 账目核对报告\n- report_status: active\n"
            f"- current_use: 回滚时仍须采用 {self.link(rollback)}\n"
            "- exit_condition: 异常复核并解除回滚义务\n"
            f"\n## 已核对\n已核实 {self.link(self.old)}。\n"
            f"\n## 待复核\n差额待确认 [凭证][open]\n\n[open]: logic_version/records/{pending.name}\n",
            encoding="utf-8",
        )
        self.commit()
        result = self.cli()
        scope = result["process_reports"]["check.md"]
        self.assertEqual(scope["current_records"], [rollback.name])
        self.assertEqual(scope["review_records"], [pending.name])
        self.assertEqual(scope["past_reference_count"], 1)
        self.assertIn(pending.name, result["blocked"])
        self.assertIn(rollback.name, result["retained"])
        self.assertNotIn(rollback.name, result["blocked"])
        self.assertEqual(result["after_source_cleanup"], {self.old.name: ["check.md"]})
        self.assertEqual(result["summary"]["records"], 4)

    def test_mixed_rule_and_reference_style_links_keep_custom_content(self):
        referenced = self.record(3, "definition")
        self.append(self.readme, f"\n{self.rule(self.old, self.new).replace(' | 生效 |', ' / 自定义 | 生效 |')}"
                    f"\n参看[验收说明][results]。\n[results]: logic_version/records/{referenced.name} \"验收点\"\n")
        self.commit()
        before = self.readme.read_bytes()
        plan = self.plan()
        self.assertIn(self.old.name, plan.blocked)
        self.assertIn(referenced.name, plan.blocked)
        compact_history.apply_plan(plan)
        self.assertEqual(self.readme.read_bytes(), before)

    def test_absolute_project_links_still_show_the_required_report_evidence(self):
        report = self.root / "报表区" / "复核 v1.md"
        report.parent.mkdir()
        report.write_text("# 核对报告\n- report_status: active\n"
                          f"- current_use: 发布回滚依赖 [原件](<{self.old.as_posix()}#恢复>)\n",
                          encoding="utf-8")
        self.append(self.readme, f"\n[报告](<{report.as_posix()}>)\n")
        self.commit()
        plan = self.plan()
        scope = plan.process_reports["报表区/复核 v1.md"]
        self.assertEqual(scope["current_records"], [self.old.name])
        self.assertIn(self.old.name, plan.retained)
        self.assertNotIn(self.old.name, plan.blocked)

    def test_uncommitted_modified_staged_and_out_of_scope_data_survive(self):
        self.commit()
        self.append(self.old, "\n尚未提交的独有内容\n")
        staged = self.record(3, "staged")
        self.git("add", "--", staged.relative_to(self.repo).as_posix())
        untracked = self.record(4, "untracked")
        outputs = self.root / "outputs"
        outputs.mkdir()
        backup = outputs / self.old.name
        backup.write_bytes(b"business data")
        note = self.records / "handwritten.md"
        note.write_text("custom", encoding="utf-8")
        plan = self.plan()
        self.assertEqual(set(plan.blocked), {self.old.name, staged.name, untracked.name})
        self.assertFalse(plan.removed)
        compact_history.apply_plan(plan)
        self.assertEqual(backup.read_bytes(), b"business data")
        self.assertEqual(note.read_text(), "custom")

    def test_reject_changed_plan_before_writes_and_restore_on_mid_operation_failure(self):
        second = self.record(3, "also-old")
        self.commit()
        plan = self.plan()
        self.append(self.readme, "\n独立编辑\n")
        with self.assertRaisesRegex(ValueError, "已变化"):
            compact_history.apply_plan(plan)
        original = self.readme.read_bytes()
        index = self.index.read_bytes()
        rename = Path.rename

        def fail_second(source, target):
            if source == second:
                raise PermissionError("test failure")
            return rename(source, target)

        plan = self.plan()
        with mock.patch.object(Path, "rename", fail_second), self.assertRaises(PermissionError):
            compact_history.apply_plan(plan)
        self.assertTrue(self.old.is_file())
        self.assertTrue(second.is_file())
        self.assertEqual(self.readme.read_bytes(), original)
        self.assertEqual(self.index.read_bytes(), index)
        self.assertFalse((self.root / "logic_version/.compact-in-progress").exists())

    def test_unsafe_record_path_is_retained(self):
        self.commit()
        outside = self.repo / "outside.md"
        outside.write_text("outside", encoding="utf-8")
        alias = self.records / "logic_version-20261129-003-alias.md"
        try:
            alias.symlink_to(outside)
        except (NotImplementedError, OSError):
            self.skipTest("cannot create a local symlink on this host")
        plan = self.plan()
        self.assertIn(alias.name, plan.blocked)
        compact_history.apply_plan(plan)
        self.assertTrue(alias.is_symlink())
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside")

    def test_reported_reparse_point_is_never_read_or_selected(self):
        alias = self.record(3, "reparse")
        self.commit()
        check_link = compact_history.linked
        with mock.patch.object(compact_history, "linked", side_effect=lambda p: p == alias or check_link(p)):
            plan = self.plan()
            self.assertIn(alias.name, plan.blocked)
            self.assertNotIn(alias, plan.fingerprints)
            compact_history.apply_plan(plan)
        self.assertTrue(alias.exists())

    def test_partial_unlink_restores_surviving_record_and_its_index_for_retry(self):
        second = self.record(3, "also-old")
        self.append(self.index, self.row(second))
        self.commit()
        original_unlink = Path.unlink

        def fail_second(staged, *args, **kwargs):
            if staged.parent.name == ".compact-in-progress" and staged.name == second.name:
                raise PermissionError("test failure")
            return original_unlink(staged, *args, **kwargs)

        plan = self.plan()
        with mock.patch.object(Path, "unlink", fail_second), self.assertRaisesRegex(OSError, "已退出 1 条"):
            compact_history.apply_plan(plan)
        self.assertFalse(self.old.exists())
        self.assertTrue(second.exists())
        index = self.index.read_text(encoding="utf-8")
        self.assertNotIn(self.old.name, index)
        self.assertIn(second.name, index)
        self.assertFalse((self.root / "logic_version/.compact-in-progress").exists())
        self.assertEqual(self.plan().removed, (second.name,))

    def test_refused_correction_restores_whole_chain_and_keeps_independent_progress(self):
        chain = self.correction_chain()
        originals = {p: p.read_bytes() for p in chain}
        original_unlink = Path.unlink
        def deny_last(path, *args, **kwargs):
            if path.parent.name == ".compact-in-progress" and path.name == chain[-1].name:
                compact_history.update_locked_file(self.index, lambda data: data + b"\n## New registration\n\nkeep\n")
                raise PermissionError("locked last correction")
            return original_unlink(path, *args, **kwargs)
        with mock.patch.object(Path, "unlink", deny_last):
            status, text = self.local_cli("--write", "--json")
        self.assertEqual(status, 1, text)
        result = json.loads(text)
        expected = [p.relative_to(self.root).as_posix() for p in chain]
        self.assertEqual(result["remaining_paths"], expected)
        self.assertEqual(result["failed_paths"], expected[-1:])
        self.assertEqual(result["completed_paths"], [self.old.relative_to(self.root).as_posix()])
        self.assertEqual({p: p.read_bytes() for p in chain}, originals)
        updated = self.index.read_text(encoding="utf-8")
        self.assertIn("New registration", updated)
        for path in chain:
            self.assertIn(path.name, updated)
        self.assertNotIn(self.old.name, updated)
        self.assertIn(self.link(chain[0]), self.readme.read_text(encoding="utf-8"))
        self.assertEqual(self.cli("--write")["completed_paths"], expected)
        self.assertTrue(all(not p.exists() for p in chain))
        self.assertEqual(self.cli()["remaining_paths"], [])

    @unittest.skipUnless(os.name == "nt", "Windows read-only file attributes")
    def test_windows_read_only_correction_and_readme_retry_at_normal_entry(self):
        chain = self.correction_chain()
        self.readme.chmod(stat.S_IREAD)
        try:
            status, message = self.local_cli("--write")
            self.assertEqual(status, 1, message)
            self.assertIn("logic_readme.md", message)
            self.assertFalse(list(self.root.glob(".recall-compact-*")))
        finally:
            self.readme.chmod(stat.S_IWRITE)
        chain[-1].chmod(stat.S_IREAD)
        try:
            command = [sys.executable, "-B", str(ROOT / "scripts/recall.py"), "compact",
                       "--project", str(self.root), "--write", "--json"]
            result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=30)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            body = json.loads(result.stdout)
            self.assertIn("WinError 5", body["error"])
            self.assertEqual(body["remaining_paths"], [p.relative_to(self.root).as_posix() for p in chain])
            self.assertTrue(all(p.is_file() for p in chain))
            self.assertFalse(chain[-1].stat().st_mode & stat.S_IWRITE)
        finally:
            chain[-1].chmod(stat.S_IWRITE)
        self.assertFalse(self.cli("--write")["remaining_paths"])
        self.assertTrue(all(not p.exists() for p in chain))

    def test_finished_empty_directory_is_visible_and_retryable_with_zero_candidates(self):
        self.commit()
        lock = self.root / "logic_version/.compact-in-progress"
        original_rmdir = Path.rmdir
        def deny_directory(path):
            if path == lock:
                raise PermissionError(13, "directory denied", str(path))
            return original_rmdir(path)
        with mock.patch.object(Path, "rmdir", deny_directory):
            status, text = self.local_cli("--write", "--json")
        self.assertEqual(status, 1)
        failure = json.loads(text)
        self.assertIn(lock.relative_to(self.root).as_posix(), failure["remaining_paths"])
        self.assertEqual(len(failure["transaction_paths"]), 2)
        self.assertFalse(self.old.exists())
        snapshot = self.cli()
        self.assertFalse(snapshot["removed"])
        self.assertEqual(snapshot["remaining_paths"], failure["transaction_paths"])
        self.assertTrue(lock.is_dir())
        code, text = self.local_cli()
        self.assertEqual(code, 0)
        self.assertTrue(all(p in text for p in failure["remaining_paths"]))
        retry = self.cli("--write")
        self.assertEqual(retry["recovered_paths"], failure["transaction_paths"])
        self.assertFalse(retry["remaining_paths"])
        self.assertFalse(lock.exists())

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_held_staged_correction_is_restored_and_external_command_retries_once(self):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
        chain = self.correction_chain()
        originals = {p: p.read_bytes() for p in chain}
        expected = [p.relative_to(self.root).as_posix() for p in chain]
        unlink_group = compact_history.unlink_group
        handles = []
        def acquire_reader(plan, directory, names):
            if chain[-1].name in names:
                handle = create(str(directory / chain[-1].name), 0x80000000, 3, None, 3, 0x80, None)
                self.assertNotEqual(handle, ctypes.c_void_p(-1).value, ctypes.get_last_error())
                handles.append(handle)
            return unlink_group(plan, directory, names)
        try:
            with mock.patch.object(compact_history, "unlink_group", acquire_reader):
                code, output = self.local_cli("--write", "--json")
            self.assertEqual(code, 1, output)
            first = json.loads(output)
            self.assertIn("WinError 32", first["error"])
            self.assertTrue(set(expected).issubset(first["remaining_paths"]))
            self.assertIn("logic_version/.compact-in-progress/" + chain[-1].name, first["transaction_paths"])
            self.assertEqual({p: p.read_bytes() for p in chain}, originals)
            self.assertTrue(all(p.name in self.index.read_text(encoding="utf-8") for p in chain))
            code, output = self.local_cli("--write")
            self.assertEqual(code, 1)
            self.assertTrue(all(path in output for path in first["transaction_paths"]))
        finally:
            for handle in handles:
                self.assertTrue(close(handle))
        retry = self.cli("--write")
        self.assertEqual(retry["remaining_paths"], [])
        self.assertEqual(retry["completed_paths"], expected)
        self.assertTrue(all(not p.exists() for p in chain))

    def test_rollback_of_denied_index_can_resume_with_all_records_already_returned(self):
        chain = self.correction_chain()
        unlink = Path.unlink
        def deny_last(path, *args, **kwargs):
            if path.parent.name == ".compact-in-progress" and path.name == chain[-1].name:
                raise PermissionError("locked correction")
            return unlink(path, *args, **kwargs)
        with mock.patch.object(Path, "unlink", deny_last), \
                mock.patch.object(compact_history, "restore_index", side_effect=PermissionError("locked index")):
            code, output = self.local_cli("--write", "--json")
        first = json.loads(output)
        self.assertEqual(code, 1)
        self.assertTrue(all(path.exists() for path in chain))
        self.assertIn("logic_version/index.md", first["remaining_paths"])
        self.assertTrue(any(p.endswith(".state") for p in first["transaction_paths"]))
        self.append(self.index, "\n## New registration\n\nkeep\n")
        retry = self.cli("--write")
        self.assertFalse(retry["remaining_paths"])
        self.assertIn("New registration", self.index.read_text(encoding="utf-8"))
        self.assertTrue(all(not p.exists() for p in chain))

    def test_no_receipt_creation_permission_leaves_regular_files_and_index_intact(self):
        self.commit()
        originals = {p: p.read_bytes() for p in (self.readme, self.index, self.old, self.new)}
        original_open = Path.open
        def deny_receipt(path, mode="r", *args, **kwargs):
            if mode == "x+b" and path.name.startswith(".compact-cleanup-"):
                raise PermissionError(13, "receipt creation denied", str(path))
            return original_open(path, mode, *args, **kwargs)
        with mock.patch.object(Path, "open", deny_receipt):
            code, output = self.local_cli("--write", "--json")
        self.assertEqual(code, 1)
        result = json.loads(output)
        self.assertRegex(result["failed_paths"][0], r"^logic_version/\.compact-cleanup-.+\.state$")
        self.assertEqual(result["completed_paths"], [])
        self.assertEqual(result["transaction_paths"], [])
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        self.assertFalse((self.root / "logic_version/.compact-in-progress").exists())
        self.assertFalse(self.cli("--write")["remaining_paths"])

    def test_unowned_or_nonempty_lock_is_never_removed_even_without_candidates(self):
        self.commit()
        self.cli("--write")
        lock = self.root / "logic_version/.compact-in-progress"
        lock.mkdir()
        for entries in ([], ["unrelated"]):
            if entries:
                (lock / entries[0]).write_text("keep")
            status, text = self.local_cli("--write", "--json")
            self.assertEqual(status, 1)
            self.assertEqual(json.loads(text)["remaining_paths"],
                             [lock.relative_to(self.root).as_posix()]
                             + [(lock / name).relative_to(self.root).as_posix() for name in entries])
            self.assertTrue(lock.is_dir())

    def test_changed_index_is_read_inside_lock_and_does_not_lose_registration(self):
        self.commit()
        update = compact_history.update_locked_file
        def insert_registration(path, transform):
            if path == self.index:
                update(path, lambda data: data + b"\n## New registration\n\nkeep\n")
            return update(path, transform)
        with mock.patch.object(compact_history, "update_locked_file", insert_registration):
            status, text = self.local_cli("--write", "--json")
        self.assertEqual(status, 1)
        self.assertIn("logic_version/index.md", json.loads(text)["failed_paths"])
        self.assertIn("New registration", self.index.read_text(encoding="utf-8"))
        self.assertTrue(self.old.exists())

    def test_legacy_orphan_correction_identifies_missing_original_without_recreating_it(self):
        correction = self.record(3, "correction", "- corrects: VER-20261129-001\n", status="correction")
        self.commit()
        self.old.unlink()
        result = self.cli("--write")
        reason = " ".join(result["blocked"][correction.name])
        self.assertIn("VER-20261129-001", reason)
        self.assertIn("Git", reason)
        self.assertFalse(self.old.exists())
        self.assertTrue(correction.is_file())

    def test_sealed_delivery_protects_its_record_and_handbook_dependencies_until_cleanup(self):
        from task_cleanup import cleanup
        self.append(self.readme, "\n- governance_mode: personal\n")
        label = "logic_changes/receipt/logic_change.md"
        task = self.root / label
        task.parent.mkdir(parents=True)
        handbook = self.root / "accepted.md"
        handbook.write_text(self.link(self.old), encoding="utf-8")
        self.commit()
        for delivery in (self.old, handbook):
            with self.subTest(delivery=delivery.name):
                task.parent.mkdir(exist_ok=True)
                task.write_text("## CHG-20261129-500: 已交付\n- status: promoting\n- effective: false\n"
                                "- decision_confirmed_by: user\n- decision_confirmed_at: 2026-11-29\n"
                                f"- cleanup_disposition: delete\n- cleanup_delivery: {delivery.relative_to(self.root).as_posix()}\n"
                                "- current_result: acceptance passed\n- next_action: none\n", encoding="utf-8")
                with mock.patch.object(Path, "unlink", side_effect=PermissionError("refused")):
                    status = cleanup(self.root, label, write=True)
                self.assertTrue(status["retired"], status)
                self.assertNotIn(self.old.name, self.plan().removed)
                self.assertTrue(cleanup(self.root, label, write=True)["cleanup_complete"])
                self.assertIn(self.old.name, self.plan().removed)

    def test_registry_path_cannot_escape_project(self):
        self.append(self.readme, "\n## 范围登记表\n| module_id | scope_path | membership | doc_policy |\n"
                    "|---|---|---|---|\n| MOD-X | ../external | in-system | paired |\n")
        with self.assertRaises(ValueError):
            self.plan()


if __name__ == "__main__":
    unittest.main()
