"""Real filesystem regression cases for task workspaces and generated maps."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from recall_common import change_ledgers, run_git
from route_docs import build_plan
from task_context import snapshot, index_update
from workspace_check import (
    check_workspace,
    cleanup_overview,
    format_incomplete_temp_scan_summary,
    summarize_incomplete_temp_scan_paths,
)
from workspace_inventory import inventory, write_maps
from workspace_maps import read_map
from workspace_paths import project_path

ID = "CHG-20261020-001"


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="recall-workspace-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "vscode3" / "教材"
        shutil.copytree(ROOT / "references/examples/mini-project", self.root)
        self.root = self.root.resolve()

    def write(self, rel, text=""):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def task(self, rows="", extra="", slug="feature", scope=".", change_id=ID):
        text = (f'# 任务\n\n<a id="{ID.lower()}"></a>\n## {ID}: 目录治理\n'
                '- governance_mode: personal\n- status: implementing\n- effective: false\n'
                '- proposal_revision: 1\n- recall_route: medium\n- owner: self\n- changed_by: Codex\n'
                f'- scope: {scope}\n- affected_scopes: {scope}\n'
                '- decision_confirmed_by: user\n- decision_confirmed_at: 2026-10-20\n'
                '- raw_request: 测试任务的明确请求\n- decomposition: 修改路径治理并验证\n'
                '- fit_analysis: 复用已登记目录\n' + extra +
                '\n### 工作区产物台账\n| path | artifact_kind | disposition | reason | cleaned_at |\n'
                '|---|---|---|---|---|\n' + rows)
        text = text.replace(ID, change_id).replace(ID.lower(), change_id.lower())
        path = self.write(f"logic_changes/{slug}/logic_change.md", text)
        index, _, updated = index_update(self.root, snapshot(self.root))
        index.write_text(updated, encoding="utf-8")
        return path

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts/recall.py"), *args],
                              cwd=self.root, capture_output=True, encoding="utf-8")

    def codes(self, **options):
        return {f["code"] for f in check_workspace(self.root, **options)["findings"]}

    def test_empty_original_task_directory_is_visible_after_the_body_exits(self):
        body = self.task()
        body.unlink()
        folder = "logic_changes/feature"
        self.assertFalse(snapshot(self.root)["items"])
        selected = check_workspace(self.root, closing=ID)
        self.assertFalse(selected["selection_ok"])
        self.assertEqual(selected["task_result"]["pending_cleanup"],
                         {"cleanup_complete": False, "remaining_paths": [folder]})
        index, _, updated = index_update(self.root, snapshot(self.root))
        index.write_text(updated, encoding="utf-8")
        result = self.cli("workspace", "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        pending = json.loads(result.stdout)["pending_cleanup"]
        self.assertFalse(pending["cleanup_complete"])
        self.assertEqual(pending["remaining_paths"], [folder])
        self.assertIn(folder, self.cli("workspace").stdout)
        self.assertTrue(body.parent.is_dir())
        body.parent.rmdir()
        self.assertTrue(check_workspace(self.root)["pending_cleanup"]["cleanup_complete"])
        self.assertTrue((self.root / "logic_changes").is_dir())

    def test_mixed_task_residue_lists_nested_paths_without_touching_active_tasks(self):
        other = self.task(slug="active")
        sibling = self.write("logic_changes/active/working.txt", "in use")
        original = self.write("logic_changes/previous/review/keep.txt", "user material")
        empty = original.parent / "empty"
        empty.mkdir()
        result = check_workspace(self.root, task=ID)
        pending = result["pending_cleanup"]
        self.assertEqual(set(pending["remaining_paths"]),
                         {"logic_changes/previous", "logic_changes/previous/review",
                          "logic_changes/previous/review/empty", "logic_changes/previous/review/keep.txt"})
        self.assertFalse(pending["cleanup_complete"])
        self.assertTrue(result["selection_ok"])
        self.assertTrue(result["task_result"]["pending_cleanup"]["cleanup_complete"])
        file_finding = next(f for f in pending["findings"] if f["path"].endswith("keep.txt"))
        self.assertEqual(file_finding["code"], "unverified-task-entry")
        self.assertIn("核实", file_finding["message"])
        self.assertTrue(empty.is_dir() and other.is_file() and sibling.is_file())
        self.assertEqual(original.read_text(encoding="utf-8"), "user material")
        shown = self.cli("workspace", "--task", ID).stdout
        for rel in pending["remaining_paths"]:
            self.assertIn(rel, shown)

    def test_unreadable_linked_or_truncated_residue_is_reported_at_its_path(self):
        from workspace_paths import scan_entries
        original = self.write("logic_changes/old/deep/uninspected.txt", "keep")
        boundary = original.parent
        rel = boundary.relative_to(self.root).as_posix()

        def scan(folder, budget):
            if folder == boundary:
                raise PermissionError("denied for test")
            return scan_entries(folder, budget)

        with patch("workspace_check.scan_entries", side_effect=scan):
            pending = check_workspace(self.root)["pending_cleanup"]
        self.assertIn((rel, "incomplete-task-directory-scan"), {(f["path"], f["code"]) for f in pending["findings"]})
        self.assertIn(rel, pending["remaining_paths"])
        self.assertFalse(pending["cleanup_complete"])
        with patch("workspace_check.linked", side_effect=lambda path: path == boundary):
            pending = check_workspace(self.root)["pending_cleanup"]
        self.assertIn(rel, pending["remaining_paths"])
        self.assertNotIn(rel + "/uninspected.txt", pending["remaining_paths"])
        self.write("logic_changes/old/deep/other.txt")
        pending = check_workspace(self.root, max_entries=2)["pending_cleanup"]
        self.assertIn((rel, "incomplete-task-directory-scan"), {(f["path"], f["code"]) for f in pending["findings"]})
        self.assertFalse(pending["cleanup_complete"])

    def test_one_linked_task_folder_does_not_hide_other_residual_paths(self):
        safe = self.root / "logic_changes/empty"
        safe.mkdir(parents=True)
        unsafe = self.root / "logic_changes/linked"
        unsafe.mkdir()
        with patch("workspace_paths.linked", side_effect=lambda path: path == unsafe):
            result = check_workspace(self.root)
        self.assertFalse(result["ok"])
        self.assertEqual(set(result["pending_cleanup"]["remaining_paths"]),
                         {"logic_changes/empty", "logic_changes/linked"})
        self.assertFalse(result["pending_cleanup"]["cleanup_complete"])

    def test_pending_area_lists_specific_empty_directories_alongside_unknown_content(self):
        empty = self.root / "logic_version/pending_cleanup/CHG-20261020-099/empty"
        empty.mkdir(parents=True)
        self.write("logic_version/pending_cleanup/unassigned.txt", "keep")
        pending = check_workspace(self.root)["pending_cleanup"]
        self.assertIn("logic_version/pending_cleanup/CHG-20261020-099/empty", pending["remaining_paths"])
        self.assertIn("logic_version/pending_cleanup/CHG-20261020-099", pending["remaining_paths"])
        self.assertIn("logic_version/pending_cleanup/unassigned.txt", pending["remaining_paths"])
        self.assertFalse(pending["cleanup_complete"])

    def test_cleanup_overview_uses_the_same_paths_without_scanning_active_scratch(self):
        self.task()
        self.write(".work/active/large.bin", "unrelated")
        self.write("logic_changes/old/to-review.txt", "keep")
        expected = check_workspace(self.root)["pending_cleanup"]
        with patch("workspace_check.check_scratch", side_effect=AssertionError("unrelated scratch scan")), \
                patch("workspace_check.check_task", side_effect=AssertionError("unrelated task audit")):
            self.assertEqual(cleanup_overview(self.root), expected)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_interrupted_compaction_remains_visible_until_the_history_command_retries(self):
        from compact_history import apply_plan, build_plan
        from history_transaction import STAGING, transaction_paths

        self.task()
        name = "logic_version-20261129-098-finished.md"
        record = self.write(f"logic_version/records/{name}",
                            "# VER-20261129-098\n- version_id: VER-20261129-098\n- status: effective\n")
        self.write("logic_version/index.md", "| version_id | date | status | summary | record |\n"
                   "|---|---|---|---|---|\n"
                   f"| VER-20261129-098 | 2026-11-29 | effective | 已交付 | [记录](records/{name}) |\n")
        for args in (["init", "-q"], ["config", "core.autocrlf", "false"], ["add", "."],
                     ["-c", "user.name=Recall Test", "-c", "user.email=recall@example.invalid",
                      "-c", f"core.hooksPath={self.root / 'unused-hooks'}", "commit", "--no-gpg-sign", "-qm", "fixture"]):
            ok, out, error = run_git(args, cwd=self.root)
            self.assertTrue(ok, out + error)
        plan = build_plan(self.root)
        self.assertIn(name, plan.removed, plan.reasons)
        self.assertTrue(cleanup_overview(self.root)["cleanup_complete"])
        lock = self.root / STAGING
        original_rmdir = Path.rmdir

        def deny_staging_rmdir(path):
            if path == lock:
                raise PermissionError(13, "staging directory in use", str(path))
            return original_rmdir(path)

        with patch.object(Path, "rmdir", deny_staging_rmdir), self.assertRaises(OSError):
            apply_plan(plan)
        self.assertFalse(record.exists())
        expected = transaction_paths(self.root)
        self.assertIn(STAGING, expected)
        self.assertGreater(len(expected), 1)  # The receipt survived the failed directory removal.
        workspace = check_workspace(self.root, task=ID)
        pending = workspace["pending_cleanup"]
        self.assertEqual(pending["transaction_paths"], expected)
        self.assertEqual(pending["remaining_paths"], expected)
        self.assertFalse(pending["cleanup_complete"])
        self.assertTrue(workspace["selection_ok"])
        self.assertTrue(workspace["task_result"]["pending_cleanup"]["cleanup_complete"])
        for command in ("workspace", "status"):
            run = self.cli(command)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("recall compact --write", run.stdout)
            for path in expected:
                self.assertIn(path, run.stdout)
        self.assertEqual(transaction_paths(self.root), expected)
        retry = self.cli("compact", "--write", "--json")
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        cleared = check_workspace(self.root)["pending_cleanup"]
        self.assertEqual(cleared["transaction_paths"], [])
        self.assertTrue(cleared["cleanup_complete"])

    def test_unverified_compact_directory_reports_its_scan_boundary(self):
        from history_transaction import STAGING

        child = self.write(STAGING + "/unknown.txt", "unverified owner")
        pending = cleanup_overview(self.root, max_entries=1)
        self.assertIn(STAGING, pending["remaining_paths"])
        self.assertIn(("incomplete-compact-transaction-scan", STAGING),
                      {(f["code"], f["path"]) for f in pending["findings"]})
        self.assertFalse(pending["cleanup_complete"])
        full = cleanup_overview(self.root)
        self.assertIn(child.relative_to(self.root).as_posix(), full["transaction_paths"])
        self.assertEqual(child.read_text(encoding="utf-8"), "unverified owner")

    def test_boundary_summary_preserves_count_and_groups_roots(self):
        paths = [
            ".work/临时-全部已入课提示词更新/lessons/c_a",
            ".work/临时-全部已入课提示词更新/cli-jobs/c_b",
            ".work/临时-523课提示词更新",
            ".work/临时-全部已入课提示词更新/lessons/c_a",
        ]
        summary = summarize_incomplete_temp_scan_paths(paths)
        self.assertEqual(summary["count"], 4)
        self.assertEqual(summary["root_count"], 2)
        text = format_incomplete_temp_scan_summary(paths)
        self.assertIn("4 项", text)
        self.assertIn("2 个临时目录", text)
        self.assertIn("完整路径仍保留在 JSON 明细中", text)

    def test_paths_reject_escapes_windows_drives_and_duplicate_roots(self):
        for path in ["../outside", "D:/vscode3/教材/.work", "C:probe.py",
                     "vscode3/教材/.work/fixture", "/absolute", ".", r"vscode3\教材\.work"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                project_path(self.root, path)
        self.assertEqual(project_path(self.root, ".work/临时-目录核对/run.py"),
                         self.root / ".work/临时-目录核对/run.py")

    def test_path_does_not_follow_symlinks(self):
        target = Path(self.temp.name) / "outside"
        target.mkdir()
        try:
            (self.root / "linked").symlink_to(target, target_is_directory=True)
        except OSError:
            self.skipTest("host cannot create symlinks")
        with self.assertRaises(ValueError):
            project_path(self.root, "linked/file")
        data = inventory(self.root)
        self.assertTrue(any("链接未遍历" in n for n in data["notices"]))

    def test_junction_guard_without_host_link_privileges(self):
        boundary = self.root / "junction"
        boundary.mkdir()
        with patch("workspace_paths.linked", side_effect=lambda p: p == boundary):
            with self.assertRaises(ValueError):
                project_path(self.root, "junction/file")

    def test_inventory_separates_data_and_source_and_bounds_enumeration(self):
        self.write("content/lesson/app.py")
        self.write("资产库/book/chapters/page.png")
        data = inventory(self.root, ["content", "资产库"], data_roots=["资产库"])
        paths = {e["path"] for e in data["entries"]}
        self.assertIn("content/lesson/app.py", paths)
        self.assertNotIn("资产库/book/chapters/page.png", paths)
        limited = inventory(self.root, max_entries=2)
        self.assertEqual(limited["entries_inspected"], 2)
        self.assertFalse(limited["complete"])

    def test_inventory_reports_duplicate_project_even_empty(self):
        (self.root / "vscode3/教材/.work/empty").mkdir(parents=True)
        result = inventory(self.root, ["vscode3"])
        self.assertTrue(any(e["suspected_duplicate_root"] for e in result["entries"]))

    def test_generated_maps_use_ownership_and_preserve_handwritten_files(self):
        data = inventory(self.root, ["src"])
        written = write_maps(self.root, data)
        self.assertIn("logic_domains/core/file_map.md", written)
        self.assertIn("src/app.py", (self.root / "logic_domains/core/file_map.md").read_text(encoding="utf-8"))
        self.write("logic_domains/core/file_map.md", "手工资料")
        before = (self.root / "logic_domains/file_map.md").read_bytes()
        with self.assertRaises(ValueError):
            write_maps(self.root, data)
        self.assertEqual(before, (self.root / "logic_domains/file_map.md").read_bytes())

    def test_task_discovery_index_next_route_and_audit(self):
        self.task(scope="logic_domains/core")
        self.assertTrue(any(p.startswith("logic_changes/") for p, _ in change_ledgers(self.root)))
        self.assertEqual(len(snapshot(self.root)["items"]), 1)
        plan = build_plan(self.root, ["src/app.py"])
        self.assertEqual(plan["related_changes"][0]["id"], ID)
        self.assertFalse(any(r["path"].startswith("logic_changes/") for r in plan["reading_order"]))
        self.assertTrue(any(r["path"].startswith("logic_changes/") for r in
                            build_plan(self.root, ["src/app.py"], include_related=True)["reading_order"]))
        for args in [("index",), ("next", "--json"), ("workspace", "--closing", ID), ("audit", "--json")]:
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_task_discovery_and_maps_accept_equivalent_root_spelling(self):
        task = self.task()
        alias = self.root / ".." / self.root.name
        self.assertIn(("logic_changes/feature/logic_change.md", task), change_ledgers(alias))
        written = write_maps(alias, inventory(alias, ["src"]))
        self.assertIn("logic_domains/core/file_map.md", written)

    def test_invalid_task_not_hidden_from_audit(self):
        path = self.task()
        path.write_text(path.read_text(encoding="utf-8").replace("- effective: false", "- effective: true"), encoding="utf-8")
        result = self.cli("audit", "--json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("effective-must-be-false", result.stdout)

    def test_formal_review_does_not_skip_task_files(self):
        self.task(extra="- task_temp_dirs: none\n")
        result = self.cli("audit", "--formal-review", "--json")
        self.assertNotEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        issues = data["formal_review"]["proposal_issues"]
        self.assertTrue(any(ID + ":missing-formal-section:" in issue for issue in issues))
        self.assertNotIn(ID + ":missing-formal-field:temp_path", issues)

    def test_published_personal_template_runs_in_task_directory(self):
        text = (ROOT / "references/logic-change-template.md").read_text(encoding="utf-8")
        block = text.split("```markdown\n", 1)[1].split("```", 1)[0]
        block = block.replace('<a id="chg-yyyymmdd-nnn"></a>', "ANCHOR")
        block = re.sub(r"<[^>]+>", "实际说明", block).replace("YYYYMMDD-NNN", "20261020-001")
        block = block.replace("ANCHOR", f'<a id="{ID.lower()}"></a>')
        self.write("logic_changes/示例/logic_change.md", block)
        path, _, text = index_update(self.root, snapshot(self.root))
        path.write_text(text, encoding="utf-8")
        result = self.cli("audit", "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_new_readme_only_domain_is_audited_and_routed(self):
        policy = self.root / "logic_domains/core/logic_readme.md"
        policy.write_text(policy.read_text(encoding="utf-8").replace("module_doc_policy: paired", "module_doc_policy: readme-only")
                          .replace("canonical_change: logic_domains/core/logic_change.md", "canonical_change: none")
                          .replace("[logic_change.md](logic_change.md)", "[任务](../../logic_change.md)"), encoding="utf-8")
        (self.root / "logic_domains/core/logic_change.md").unlink()
        doc = self.root / "logic_readme.md"
        doc.write_text(doc.read_text(encoding="utf-8").replace(
            "domain/runtime-code | paired | [core](logic_domains/core/logic_readme.md) | [changes](logic_domains/core/logic_change.md)",
            "domain/runtime-code | readme-only | [core](logic_domains/core/logic_readme.md) | none"), encoding="utf-8")
        self.task(scope="logic_domains/core")
        result = self.cli("audit", "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = build_plan(self.root, ["src/app.py"])
        self.assertIn("logic_domains/core", data["matched_domains"])
        policy.write_text(policy.read_text(encoding="utf-8").replace("| RULE-002 | ordinary", "| RULE-002 | invalid"), encoding="utf-8")
        self.assertNotEqual(self.cli("audit", "--json").returncode, 0)

    def test_ignored_files_and_false_cleanup_are_detected(self):
        self.write(".gitignore", ".work/\n")
        self.write(".work/临时-诊断/probe.py")
        self.task("| .work/临时-诊断/ | probe | delete | 临时 | 2026-10-20 |\n",
                  "- task_temp_dirs: .work/临时-诊断\n- ledger_cleared: yes\n")
        codes = self.codes(closing=ID)
        self.assertTrue({"delete-still-exists", "false-cleanup-claim", "temp-folder-still-exists"} <= codes)
        self.assertNotEqual(self.cli("workspace", "--closing", ID).returncode, 0)

    def test_unlisted_files_and_orphan_empty_directories_are_detected(self):
        self.write(".work/临时-诊断/unlisted.py")
        (self.root / ".work/临时-孤儿").mkdir()
        self.task(extra="- task_temp_dirs: .work/临时-诊断\n")
        self.assertTrue({"unlisted-temp-artifact", "orphan-temp-artifact"} <= self.codes())

    def test_scratch_ownership_uses_valid_ledger_paths_and_keeps_unknown_siblings(self):
        self.write(".work/receipt.txt")
        self.write(".work/acceptance/approved.png")
        self.write(".work/acceptance/approved.png.bak")
        self.write(".work/acceptance/bundle/details.txt")
        self.write(".work/review/probe.py")
        self.write(".work/invalid-keep.py")
        self.task("| .work/receipt.txt | deliverable | keep | 正式收据 | - |\n"
                  "| .work/acceptance/approved.png | evidence | keep | 验收 | - |\n"
                  "| .work/acceptance/bundle/ | deliverable | keep | 验收包 | - |\n"
                  "| .work/review/probe.py | probe | delete | 待清理 | - |\n"
                  "| .work/invalid-keep.py | probe | keep | 临时 | - |\n")
        findings = check_workspace(self.root, closing=ID)["findings"]
        self.assertEqual({f["path"] for f in findings if f["code"] == "orphan-temp-artifact"},
                         {".work/invalid-keep.py", ".work/acceptance/approved.png.bak"})
        self.assertTrue(any(f["code"] == "delete-still-exists" and f["severity"] == "error"
                            for f in findings))
        self.assertTrue(any(f["code"] == "non-deliverable-kept" for f in findings))
        self.assertTrue((self.root / ".work/review/probe.py").is_file())

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_scratch_ownership_uses_registered_worktrees_and_reports_other_entries(self):
        def git(*args):
            ok, out, err = run_git(args, cwd=self.root)
            self.assertTrue(ok, out + err)

        git("init")
        git("-c", "user.name=Recall Test", "-c", "user.email=recall@example.test",
            "commit", "--allow-empty", "--no-gpg-sign", "-m", "initial")
        git("worktree", "add", "--detach", ".work/工作树 一", "HEAD")
        git("worktree", "add", "--detach", ".work/group/工作树 二", "HEAD")
        self.write(".work/group/notes.txt")
        self.write(".work/unregistered/.git", "gitdir: somewhere\n")
        findings = check_workspace(self.root)["findings"]
        self.assertEqual({f["path"] for f in findings if f["code"] == "orphan-temp-artifact"},
                         {".work/unregistered", ".work/group/notes.txt"})
        with patch("workspace_check.git_output", return_value=None):
            findings = check_workspace(self.root)["findings"]
        self.assertEqual({f["path"] for f in findings if f["code"] == "orphan-temp-artifact"},
                         {".work/工作树 一", ".work/group", ".work/unregistered"})

    def test_scratch_ownership_does_not_trust_prunable_or_parent_repo_registrations(self):
        marker = self.write(".work/checkpoint/.git", "gitdir: obsolete\n")
        path = marker.parent.as_posix()
        root = self.root.as_posix()
        stale = f"worktree {root}\0\0worktree {path}\0prunable gitdir file does not exist\0\0"
        nested = f"worktree {self.root.parent.as_posix()}\0\0worktree {path}\0\0"
        for listing in (stale, nested):
            with self.subTest(listing=listing), patch("workspace_check.git_output", return_value=listing):
                self.assertIn("orphan-temp-artifact", self.codes())

    def test_scratch_ownership_preserves_budget_boundaries_in_mixed_directories(self):
        self.write(".work/mixed/record.txt")
        self.write(".work/mixed/unknown.txt")
        self.task("| .work/mixed/record.txt | deliverable | keep | 验收收据 | - |\n")
        findings = check_workspace(self.root, max_entries=1)["findings"]
        self.assertTrue(any(f["code"] == "incomplete-scratch-scan" and f["path"] == ".work/mixed"
                            for f in findings))

    def test_gitignore_and_keep_cannot_hide_nondeliverables(self):
        self.write(".work/临时-诊断/a.py")
        for disposition in ["gitignore", "keep"]:
            self.task(f"| .work/临时-诊断/a.py | probe | {disposition} | 临时 | - |\n",
                      "- task_temp_dirs: .work/临时-诊断\n")
            self.assertFalse(check_workspace(self.root)["ok"])

    def test_delete_missing_deliverable_and_budget_checks(self):
        self.write(".work/临时-测试/a")
        self.write(".work/临时-测试/b")
        self.task("| src/absent.py | deliverable | keep | 正式功能 | - |\n"
                  "| .work/临时-测试 | scratch | delete | 临时 | - |\n",
                  "- task_temp_dirs: .work/临时-测试\n")
        self.assertIn("missing-deliverable", self.codes())
        self.assertIn("incomplete-temp-scan", self.codes(max_entries=1))

    def test_closure_succeeds_only_after_temp_directory_deleted(self):
        folder = self.root / ".work/临时-诊断"
        folder.mkdir(parents=True)
        self.task("| .work/临时-诊断 | scratch | delete | 临时 | - |\n",
                  "- task_temp_dirs: .work/临时-诊断\n")
        self.assertFalse(check_workspace(self.root, closing=ID)["ok"])
        folder.rmdir()
        self.assertTrue(check_workspace(self.root, closing=ID)["ok"])

    def test_cli_path_and_inventory(self):
        result = self.cli("path", ".work/临时-诊断/probe.py", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["resolved"].endswith("/.work/临时-诊断/probe.py"))
        self.assertNotEqual(self.cli("path", "vscode3/教材/.work").returncode, 0)
        result = self.cli("inventory", "src", "--json", "--max-entries", "10")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["entries"])

    def test_task_identity_routes_declared_rules_without_other_task_bodies(self):
        path = self.task(scope="logic_domains/core")
        other = self.task(slug="other", scope="logic_domains/core", change_id="CHG-20261020-002")
        other.write_text(other.read_text(encoding="utf-8").replace(ID, "CHG-20261020-002"), encoding="utf-8")
        for target in [ID.lower(), str(path), "logic_changes/feature", "logic_changes/feature/logic_change.md#" + ID.lower()]:
            with self.subTest(target=target):
                data = build_plan(self.root, [target])
                self.assertEqual(data["matched_domains"], ["logic_domains/core"])
                self.assertEqual(data["unmatched_targets"], [])
                self.assertEqual([i["id"] for i in data["matched_tasks"]], [ID])
                reading = [r["path"] for r in data["reading_order"]]
                self.assertIn("logic_domains/core/logic_readme.md", reading)
                self.assertIn("logic_changes/feature/logic_change.md", reading)
                self.assertNotIn("logic_changes/other/logic_change.md", reading)

    def test_task_scopes_include_primary_and_report_unregistered_scopes(self):
        path = self.task(scope="MOD-CORE")
        text = path.read_text(encoding="utf-8").replace("- affected_scopes: MOD-CORE", "- affected_scopes: .; logic_domains/missing")
        path.write_text(text, encoding="utf-8")
        data = build_plan(self.root, [ID])
        self.assertEqual(data["matched_domains"], ["logic_domains/core"])
        self.assertTrue(any("logic_domains/missing" in w for w in data["routing_warnings"]))
        unknown = build_plan(self.root, ["CHG-19990101-999"])
        self.assertEqual(unknown["matched_domains"], [])
        self.assertEqual(unknown["unmatched_targets"], ["CHG-19990101-999"])

    def test_duplicate_task_id_is_reported_without_silent_selection(self):
        path = self.task()
        self.write("logic_changes/duplicate/logic_change.md", path.read_text(encoding="utf-8"))
        data = build_plan(self.root, [ID])
        self.assertEqual(len(data["matched_tasks"]), 2)
        self.assertTrue(data["routing_warnings"])

    def saved_map(self):
        return read_map((self.root / "logic_domains/file_map.md").read_text(encoding="utf-8"))

    def test_partial_map_update_retains_other_scopes_and_timestamps(self):
        self.write("content/lesson.py")
        write_maps(self.root, inventory(self.root, ["src", "content"]))
        before = self.saved_map()
        self.write("src/new.py")
        write_maps(self.root, inventory(self.root, ["src"]))
        after = self.saved_map()
        old = next(r for r in before["entries"] if r["path"] == "content/lesson.py")
        self.assertIn(old, after["entries"])
        self.assertIn("src/new.py", {r["path"] for r in after["entries"]})
        self.assertEqual(len(after["scans"]), 2)

    def test_truncated_or_shallow_scan_preserves_unseen_children(self):
        self.write("src/sub/deep.py")
        self.write("src/tail.py")
        write_maps(self.root, inventory(self.root, ["src"]))
        old = {r["path"] for r in self.saved_map()["entries"]}
        write_maps(self.root, inventory(self.root, ["src"], max_entries=1))
        self.assertEqual(old, {r["path"] for r in self.saved_map()["entries"]})
        self.assertFalse(next(c for c in self.saved_map()["coverage"] if c["path"] == "src")["complete"])
        write_maps(self.root, inventory(self.root, ["src"], max_depth=0))
        self.assertEqual(old, {r["path"] for r in self.saved_map()["entries"]})

    def test_complete_scan_removes_vanished_subtree_from_map_only(self):
        path = self.write("src/sub/deep.py")
        write_maps(self.root, inventory(self.root, ["src"]))
        path.unlink()
        path.parent.rmdir()
        write_maps(self.root, inventory(self.root, ["src"], max_depth=0))
        self.assertFalse(any(r["path"].startswith("src/sub") for r in self.saved_map()["entries"]))
        self.assertTrue((self.root / "src/app.py").exists())

    def test_legacy_map_upgrade_keeps_unscanned_coverage(self):
        self.write("logic_domains/file_map.md", "<!-- recall-generated-file-map -->\n# 文件地图\n\n"
                   "扫描时间：2026-10-21\n范围：content；深度 3；预算 1000。\n"
                   "| 路径 | 简要说明 | 领域 |\n|---|---|---|\n| content/lesson.py | 代码/界面文件 | 待登记 |\n"
                   "\n扫描边界：\n- 数据边界未深入\n")
        write_maps(self.root, inventory(self.root, ["src"]))
        data = self.saved_map()
        self.assertEqual(data["legacy_boundary"]["generated_at"], "2026-10-21")
        self.assertTrue(any(r["path"] == "content/lesson.py" and r["scanned_at"] == "2026-10-21" for r in data["entries"]))

    def test_task_closure_separates_other_task_errors_and_exit_status(self):
        self.task()
        other = self.task(slug="other", extra="- task_temp_dirs: .work/临时-其他\n", change_id="CHG-20261020-002")
        other.write_text(other.read_text(encoding="utf-8").replace(ID, "CHG-20261020-002").replace(
            "status: implementing", "status: promoting"), encoding="utf-8")
        (self.root / ".work/临时-其他").mkdir(parents=True)
        data = check_workspace(self.root, closing=ID)
        self.assertTrue(data["task_result"]["ok"])
        self.assertFalse(data["global_result"]["ok"])
        self.assertFalse(data["ok"])
        self.assertTrue(data["other_findings"])
        self.assertEqual(self.cli("workspace", "--closing", ID).returncode, 0)
        self.assertNotEqual(self.cli("workspace").returncode, 0)
        self.assertFalse(check_workspace(self.root, task="CHG-19990101-999")["selection_ok"])

    def retirement_task(self, rows, **task_options):
        return self.task(extra="- retired_feature: 旧版成绩导出\n\n### 退役核对\n"
                         "| kind | path | disposition | evidence |\n|---|---|---|---|\n" + rows, **task_options)

    def test_retirement_review_only_runs_on_explicit_closure_of_its_task(self):
        other_id = "CHG-20261020-002"
        other = self.task(slug="other", change_id=other_id, extra="- retired_feature: 旧下载入口\n")
        other.write_text(other.read_text(encoding="utf-8").replace("status: implementing", "status: promoting"),
                         encoding="utf-8")
        for optional_field in ("", "- retired_feature: none\n", "- retired_feature:\n"):
            with self.subTest(field=optional_field):
                self.task(extra=optional_field + "- next_action: 交付\n\n```markdown\n- retired_feature: 仅为示例\n```\n")
                self.assertTrue(check_workspace(self.root, closing=ID)["ok"])
        self.assertTrue(check_workspace(self.root, task=other_id)["ok"])
        result = self.cli("workspace", "--closing", other_id, "--json")
        self.assertEqual(result.returncode, 1)
        findings = json.loads(result.stdout)["task_result"]["findings"]
        self.assertEqual([f["code"] for f in findings], ["missing-retirement-table"])
        self.assertEqual(findings[0]["path"], "logic_changes/other/logic_change.md")

    def test_retirement_requires_a_live_table_with_the_declared_columns(self):
        sample = ("| kind | path | disposition | evidence |\n|---|---|---|---|\n"
                  "| code | none | not-applicable | 查过路由 |\n| test | none | not-applicable | 查过 CI |\n")
        self.task(extra="- unused_field:\n- retired_feature: 旧下载\n\n```markdown\n### 退役核对\n" + sample
                  + "```\n\n### 退役核对示例\n" + sample + "\n### 退役核对\n| kind | path | disposition |\n|---|---|---|\n")
        self.assertIn("missing-retirement-table", self.codes(closing=ID))

    def test_retirement_checks_literal_removed_and_retained_paths(self):
        self.write(".gitignore", "old/\n")
        old = self.write("old/export.py")
        empty_dir = self.root / "tests/old-export"
        empty_dir.mkdir(parents=True)
        self.retirement_task("| code | old/export.py | remove | 路由和导出命令已切换 |\n"
                             "| code | src/reader.py | keep | 在校读取归档成绩所需 |\n"
                             "| test | tests/old-export | remove | 此目录旧入口验收已由新版覆盖 |\n"
                             "| test | tests/test_export.py | update | 旧入口拒绝，新导出缺考为空用例通过 |\n")
        findings = check_workspace(self.root, closing=ID)["task_result"]["findings"]
        self.assertEqual({(f["code"], f["path"]) for f in findings}, {
            ("retirement-path-still-exists", "old/export.py"), ("retirement-path-still-exists", "tests/old-export"),
            ("missing-retirement-path", "src/reader.py"), ("missing-retirement-path", "tests/test_export.py"),
        })
        old.unlink()
        empty_dir.rmdir()
        self.write("src/reader.py")
        self.write("tests/test_export.py")
        self.assertEqual(self.cli("workspace", "--closing", ID).returncode, 0)

    def test_retirement_requires_both_kinds_and_evidence_for_not_applicable(self):
        code = "| code | src/旧入口.py | remove | 菜单和命令注册均已更新 |\n"
        self.retirement_task(code)
        self.assertIn("missing-retirement-kind", self.codes(closing=ID))
        for evidence in ("-", "无", "<证据>"):
            with self.subTest(evidence=evidence):
                self.retirement_task(code + f"| test | none | not-applicable | {evidence} |\n")
                self.assertIn("missing-retirement-evidence", self.codes(closing=ID))
        self.retirement_task(code + "| test | none | not-applicable | 已查导出测试目录、脚本和 CI 用例清单 |\n")
        self.assertTrue(check_workspace(self.root, closing=ID)["selection_ok"])

    def test_retirement_rejects_placeholders_unsafe_paths_and_unsupported_dispositions(self):
        self.retirement_task("| code | ../other/old.py | remove | 路由已迁移 |\n"
                             "| code | src/*.py | remove | 原入口已移除 |\n"
                             "| code | none | remove | 已检查 |\n"
                             "| test | tests/a.py | skip | 原用例已停 |\n"
                             "| other | . | keep | 用户仍在使用 |\n")
        findings = check_workspace(self.root, closing=ID)["task_result"]["findings"]
        self.assertEqual({f["path"] for f in findings if f["code"] == "invalid-retirement-path"},
                         {"../other/old.py", "src/*.py", "none", "."})
        self.assertIn("invalid-retirement-kind", {f["code"] for f in findings})
        self.assertIn("invalid-retirement-disposition", {f["code"] for f in findings})

    def test_shared_temp_directory_blocks_both_tasks(self):
        self.task(extra="- task_temp_dirs: .work/临时-共用\n")
        other = self.task(slug="other", extra="- task_temp_dirs: .work/临时-共用\n", change_id="CHG-20261020-002")
        other.write_text(other.read_text(encoding="utf-8").replace(ID, "CHG-20261020-002"), encoding="utf-8")
        for task in (ID, "CHG-20261020-002"):
            data = check_workspace(self.root, task=task)
            self.assertFalse(data["selection_ok"])
            self.assertIn("shared-temp-directory", {f["code"] for f in data["task_result"]["findings"]})

    def test_task_ledger_supports_existing_level_two_sections(self):
        self.write(".work/临时-诊断/run.py")
        path = self.task("| .work/临时-诊断 | scratch | delete | 临时 | - |\n",
                         "- task_temp_dirs: .work/临时-诊断\n")
        path.write_text(path.read_text(encoding="utf-8").replace("### 工作区产物台账", "## 工作区产物台账"), encoding="utf-8")
        data = check_workspace(self.root, task=ID)
        self.assertTrue(data["selection_ok"])
        self.assertEqual({f["code"] for f in data["task_result"]["findings"]}, {"delete-still-exists"})

    def extended_task(self, rows):
        path = self.task(extra="- task_temp_dirs: .work/临时-多轮\n")
        text = path.read_text(encoding="utf-8").replace(
            "| path | artifact_kind | disposition | reason | cleaned_at |\n|---|---|---|---|---|",
            "| path | artifact_kind | disposition | reason | cleaned_at | retention_basis | exit_condition | round |\n"
            "|---|---|---|---|---|---|---|---|")
        path.write_text(text + rows, encoding="utf-8")

    def test_finished_round_cleans_own_rows_while_next_round_continues(self):
        self.write(".work/临时-多轮/round02/run.py")
        self.extended_task("| .work/临时-多轮/round01 | scratch | delete | 第一轮 | 2026-10-24 | - | 轮末清理 | 01 |\n"
                           "| .work/临时-多轮/round02 | scratch | delete | 第二轮 | - | - | 轮末清理 | 02 |\n")
        data = check_workspace(self.root, task=ID, round_id="1")
        self.assertTrue(data["round_result"]["ok"])
        self.assertFalse(check_workspace(self.root, task=ID, round_id="2")["selection_ok"])
        self.assertFalse(check_workspace(self.root, closing=ID)["selection_ok"])
        self.assertFalse(check_workspace(self.root, task=ID, round_id="3")["selection_ok"])
        self.assertEqual(self.cli("workspace", "--task", ID, "--round", "1").returncode, 0)

    def test_retained_evidence_and_runtime_data_need_basis_and_exit(self):
        self.write("data/live.json")
        self.write("logic_version/evidence/result.json")
        self.extended_task("| data/live.json | runtime-data | keep | 运行数据 | - | 业务查询引用 | 停用并确认无引用后复核 | 01 |\n"
                           "| logic_version/evidence/result.json | evidence | keep | 正式证据 | - | - | - | 01 |\n")
        self.assertIn("missing-retention-basis", self.codes())
        path = self.root / "logic_changes/feature/logic_change.md"
        path.write_text(path.read_text(encoding="utf-8").replace("| 正式证据 | - | - | - | 01 |",
            "| 正式证据 | - | 关案结论的验证依据 | 对应决定被替代且无引用时复核 | 01 |"), encoding="utf-8")
        self.assertTrue(check_workspace(self.root, closing=ID)["selection_ok"])

    def task_with_entry_paths(self, rows, **options):
        task = self.task(rows=rows, **options)
        original = "| path | artifact_kind | disposition | reason | cleaned_at |\n|---|---|---|---|---|"
        extended = "| path | artifact_kind | disposition | reason | cleaned_at | entry_paths |\n|---|---|---|---|---|---|"
        task.write_text(task.read_text(encoding="utf-8").replace(original, extended), encoding="utf-8")

    def test_closing_report_checks_its_actual_path_and_linked_entries(self):
        report = self.write("docs/核对/旧报告 v1.md", "一次性核对结论")
        self.write(".gitignore", "docs/核对/\n")
        index = self.write("docs/README.md", "[本周结果](<核对/旧报告 v1.md#结论>)\n")
        history = self.write("docs/历史/index.md", "## 仅供追溯\n[当时报告][old]\n\n[old]: ../核对/旧报告%20v1.md#复测\n")
        self.task_with_entry_paths("| docs/核对/旧报告 v1.md | scratch | delete | 结论已进现行说明，未决项已交维护任务 | - | docs/README.md; docs/历史/index.md |\n")
        self.assertIn("delete-still-exists", self.codes(closing=ID))
        report.unlink()
        self.assertTrue(check_workspace(self.root, task=ID)["selection_ok"])
        result = self.cli("workspace", "--closing", ID, "--json")
        self.assertEqual(result.returncode, 1)
        findings = json.loads(result.stdout)["task_result"]["findings"]
        self.assertEqual({f["path"] for f in findings if f["code"] == "artifact-entry-still-links"},
                         {"docs/README.md", "docs/历史/index.md"})
        index.write_text(f"[报告原件](<{report.as_posix()}#结论>)\n", encoding="utf-8")
        self.assertTrue(any(f["code"] == "artifact-entry-still-links" and f["path"] == "docs/README.md"
                            for f in check_workspace(self.root, closing=ID)["task_result"]["findings"]))
        index.write_text("历史编号 REPORT-12。示例 `[结果](<核对/旧报告 v1.md>)`。\n", encoding="utf-8")
        history.write_text("旧报告编号 REPORT-12。\n\n[old]: ../核对/旧报告%20v1.md\n"
                           "```md\n[当时报告][old]\n```\n<!-- [示例][old] -->\n"
                           "[同名外站](https://example.invalid/核对/旧报告%20v1.md)\n", encoding="utf-8")
        self.assertEqual(self.cli("workspace", "--closing", ID).returncode, 0)

    def test_retiring_both_report_and_entry_accounts_for_missing_entry(self):
        self.write("docs/旧入口/README.md", "[报告](../报告.md)\n")
        rows = ("| docs/报告.md | scratch | delete | 复测已结，结论在已有用例 | - | docs/旧入口/README.md |\n"
                "| docs/旧入口/ | scratch | delete | 该任务的临时导航也退出 | - | none |\n")
        self.task_with_entry_paths(rows)
        self.assertIn("artifact-entry-still-links", self.codes(closing=ID))
        (self.root / "docs/旧入口/README.md").unlink()
        (self.root / "docs/旧入口").rmdir()
        self.assertTrue(check_workspace(self.root, closing=ID)["selection_ok"])
        self.task_with_entry_paths(rows.splitlines(keepends=True)[0])
        self.assertIn("unverified-artifact-entry", self.codes(closing=ID))

    def test_report_entry_checks_only_declared_safe_entries_of_the_closing_task(self):
        self.task()
        other = "CHG-20261020-002"
        self.write("docs/binary.md").write_bytes(b"\xff")
        self.task_with_entry_paths("| docs/旧报告.md | scratch | delete | 结论已交付 | - | ../outside.md; docs/binary.md; docs/*.md; junction/index.md |\n",
                                   slug="other", change_id=other)
        self.assertTrue(check_workspace(self.root, closing=ID)["ok"])
        with patch("workspace_paths.linked", side_effect=lambda p: p == self.root / "junction"):
            findings = check_workspace(self.root, closing=other)["task_result"]["findings"]
        self.assertEqual({f["path"] for f in findings if f["code"] == "unverified-artifact-entry"},
                         {"../outside.md", "docs/binary.md", "docs/*.md", "junction/index.md"})
        self.assertTrue(any("junction" in f["message"] for f in findings if f["path"] == "junction/index.md"))

    def test_whole_temp_retention_warns_without_deleting_or_blocking_active_task(self):
        artifact = self.write(".work/临时-多轮/candidate.json", "pending candidate")
        self.extended_task("| .work/临时-多轮 | runtime-data | keep | 恢复材料 | - | 未完批次恢复 | 批次结束复核 | 01 |\n")
        data = check_workspace(self.root, task=ID)
        findings = [f for f in data["task_result"]["findings"] if f["code"] == "broad-temp-retention"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "warning")
        self.assertTrue(data["selection_ok"])
        self.assertEqual(self.cli("workspace", "--task", ID).returncode, 0)
        self.assertEqual(artifact.read_text(encoding="utf-8"), "pending candidate")
        self.assertFalse(check_workspace(self.root, closing=ID)["selection_ok"])

    def test_retention_scope_normalizes_paths_and_includes_ancestors(self):
        self.write(".work/临时-多轮/a.json")
        for rel in [".work\\临时-多轮\\", ".work/"]:
            with self.subTest(path=rel):
                self.extended_task(f"| {rel} | evidence | keep | 复核 | - | 原件核验 | 核验完复核 | 01 |\n")
                self.assertIn("broad-temp-retention", self.codes(task=ID, round_id="1"))

    def test_specific_retained_artifacts_do_not_trigger_whole_workspace_warning(self):
        self.write(".work/临时-多轮/pending/a.json")
        self.write(".work/临时-多轮/result.json")
        self.write("data/official/a.json")
        self.extended_task("| .work/临时-多轮/pending | runtime-data | keep | 候选 | - | 下轮恢复 | 本课提交后复核 | 02 |\n"
                           "| .work/临时-多轮/result.json | evidence | keep | 回执 | - | 本课验收 | 验收完成后复核 | 01 |\n"
                           "| data/official | runtime-data | keep | 正式数据 | - | 业务查询 | 功能退役后复核 | 01 |\n")
        data = check_workspace(self.root, task=ID)
        self.assertTrue(data["selection_ok"])
        self.assertNotIn("broad-temp-retention", {f["code"] for f in data["findings"]})

    def test_retention_warning_does_not_need_a_complete_scan_or_read_artifacts(self):
        self.write(".work/临时-多轮/a.bin", "not a document")
        self.write(".work/临时-多轮/b.bin")
        self.extended_task("| .work/临时-多轮 | evidence | keep | 原件 | - | 复核输入 | 本阶段结束复核 | 01 |\n")
        with patch.object(Path, "read_bytes", side_effect=AssertionError("artifact content must not be loaded")):
            codes = self.codes(task=ID, max_entries=1)
        self.assertIn("broad-temp-retention", codes)
        self.assertIn("incomplete-temp-scan", codes)


if __name__ == "__main__":
    unittest.main()
