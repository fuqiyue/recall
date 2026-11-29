"""Only current, reachable project documentation can own archive references."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import history_consumers
from history_consumers import current_document_evidence, linked_project_documents, markdown_link_targets, project_document_consumers


class HistoryConsumersTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return path

    def scan(self, text, protected=()):
        source = self.write("logic_readme.md", text)
        return linked_project_documents(self.root, {source: text}, set(protected))

    def graph(self, text, *, tasks=None):
        source = self.write("logic_readme.md", text)
        return project_document_consumers(self.root, {source: text}, set(), task_sources=tasks)

    def test_declared_documents_relative_links_reference_definitions_and_cycles(self):
        owned = self.write("tests/README.md", "[docs](../docs/README.md)")
        index = self.write("docs/README.md", '[ops][deploy]\n[tests](../tests/README.md)\n[deploy]: <Current Manual (v2).md>')
        manual = self.write("docs/Current Manual (v2).md", '[日志](version%20test%20log.md#last)')
        log = self.write("docs/version test log.md", '[返回](<Current Manual (v2).md> "部署")')
        self.write("docs/unlinked.md", b"\xff")
        found = self.scan("- owned_paths: tests/README.md, docs/\n[手册](docs/README.md)")
        self.assertEqual(found, {p: p.read_bytes() for p in (owned, index, manual, log)})

    def test_private_data_fences_external_and_trace_only_are_never_read(self):
        protected = self.write("docs/known.md", b"\xff")
        ignored = ["private/one.md", "staging/two.md", "logic_version/records/old.md", ".git/book.md",
                   "backups/snapshot.md", "examples/fence.md", "examples/code.md", "docs/history/index.md",
                   "examples/comment.md", "logic_changes/task/logic_change.md"]
        for name in ignored:
            self.write(name, b"\xff")
        current = self.write("docs/current.md", "active")
        source = """- data_roots: private/
- scratch_root: staging/
[原始](private/one.md) [临时](staging/two.md) [记录](logic_version/records/old.md)
[私有](.git/book.md) [备份](backups/snapshot.md) [其他](../outside.md)
[协议](file:///outside.md) [远端](https://example.invalid/guide.md) [网络](//files/guide.md)
[受保护](docs/known.md) [案](logic_changes/task/logic_change.md)
| 已结束事项 | [历史文档索引](docs/history/index.md) 与 [当前手册](docs/current.md) |
   ~~~markdown
[示例](examples/fence.md)
   ~~~
`[示例](examples/code.md)` <!-- [注释](examples/comment.md) -->
## 已完成（仅供追溯）
[旧资料](examples/fence.md)
"""
        self.assertEqual(self.scan(source, [protected]), {current: b"active"})

    def test_nested_root_and_nested_git_are_excluded_including_parent_traversal(self):
        self.write("vendor/nested/logic_readme.md", "## 文档控制\n- scope: .\n- scope_type: root")
        self.write("vendor/nested/book.md", b"\xff")
        self.write("other/repo/.git", "gitdir: elsewhere")
        self.write("other/repo/guide.md", b"\xff")
        self.write("vendor/current.md", b"\xff")
        self.assertEqual(self.scan("[外部](vendor/nested/book.md) [绕路](vendor/nested/../current.md) "
                                   "[子库](other/repo/guide.md)"), {})

    def test_missing_navigation_skips_but_existing_unreadable_source_blocks(self):
        self.assertEqual(self.scan("[以往](docs/no-longer-present.md)"), {})
        self.write("docs/live.md", b"\xff")
        with self.assertRaisesRegex(ValueError, "live.md"):
            self.scan("[文档](docs/live.md)")

    def test_symlink_boundary_checked_even_if_immediately_followed_by_parent_segment(self):
        boundary = self.root / "ambiguous"
        boundary.mkdir()
        with patch.object(history_consumers, "linked", side_effect=lambda path: path == boundary):
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                self.scan("[手册](ambiguous/../current.md)")

    def test_budget_never_returns_partial_proof(self):
        self.write("docs/one.md", "[二](two.md)")
        self.write("docs/two.md", "第二页")
        with patch.object(history_consumers, "MAX_DOCUMENTS", 1):
            with self.assertRaisesRegex(ValueError, "two.md"):
                self.scan("[一](docs/one.md)")

    def test_closed_report_and_its_cycle_do_not_make_evidence_reachable(self):
        finished = self.write("docs/a.md", "# 清单\n- report_status: completed\n## 已核对明细\n[明细](b.md) [原件](old.md)")
        self.write("docs/b.md", "[返回](a.md) [原件](old.md)")
        self.write("docs/old.md", "[返回](b.md)")
        graph = self.graph("[上次核对](docs/a.md)")
        self.assertEqual(set(graph.documents), {finished})
        self.assertEqual(graph.reports[finished].status, "completed")
        self.assertEqual((graph.current, graph.review), ({}, {}))

    def test_legacy_identity_and_result_without_a_form_and_zero_pending(self):
        for zero in ("未决项为零", "待复核 0 项", "未决事项：无"):
            with self.subTest(zero=zero):
                report = self.write("guide.md", "# 本地交接\n本报告记录本次逐项核对正式规则的结果。\n"
                                    f"本次核对已完成，{zero}。\n[已核](old.md)")
                graph = self.graph("[资料](guide.md)")
                self.assertEqual(graph.reports[report].status, "completed")
                self.assertFalse(graph.review)
        manual = self.write("audit-report-20261129.md", "# 工作路径与任务账本\n本文说明如何管理工作路径。\n"
                            "## 一次性核对报告\n本报告记录本次核对。核对已完成，无未决项。\n[规则](rule.md)")
        graph = self.graph("[使用办法](audit-report-20261129.md)")
        self.assertNotIn(manual, graph.reports)
        self.assertIn("rule.md", graph.current[manual])

    def test_uncertain_title_is_review_and_a_single_done_word_is_not_evidence(self):
        report = self.write("manifest.md", "# 归档核对报告\n完成。\n[依据](rule.md)")
        graph = self.graph("[登记](manifest.md)")
        self.assertEqual(graph.reports[report].status, "review")
        self.assertIn("rule.md", graph.review[report])

    def test_open_item_does_not_restore_completed_rows_or_section_dependencies(self):
        report = self.write("list.md", "# 本轮核对报告\n本次核对已完成，剩余 1 项待复核。\n"
                            "## 已核对\n[独立旧规则](a.md)\n## 待复核\n"
                            "- 运维需确认 `VER-20261129-002` 的[卷册][book]。\n[book]: <open.md>\n"
                            "```md\nVER-20261129-999\n```\n")
        graph = self.graph("[对账结果](list.md)")
        self.assertEqual(graph.reports[report].status, "review")
        fragment = graph.review[report]
        self.assertIn("VER-20261129-002", fragment)
        self.assertEqual(list(markdown_link_targets(fragment)), ["open.md"])
        self.assertNotIn("a.md", fragment)
        self.assertNotIn("VER-20261129-999", fragment)

    def test_real_use_is_per_clause_and_links_or_ids_but_not_an_external_id(self):
        report = self.write("facts.md", "# 归档核对报告\n- report_status: completed\n"
                            "- current_use: 发版负责人按[保留依据][rollback]核验 `VER-20261129-004`。\n"
                            "- exit_condition: 新基线通过验收。\n[rollback]: recover.md\n"
                            "[其他](old.md) 已核实；[订单](pending.md) 待复核。\n"
                            "仍需确认 [VER-20261129-998](https://example.invalid/VER-20261129-998) 的权限。")
        graph = self.graph("[资料](facts.md)")
        self.assertEqual(graph.reports[report].exit_condition, "新基线通过验收。")
        self.assertEqual(list(markdown_link_targets(graph.current[report])), ["recover.md"])
        self.assertIn("VER-20261129-004", graph.current[report])
        self.assertIn("pending.md", graph.review[report])
        self.assertNotIn("old.md", graph.review[report])
        self.assertNotIn("VER-20261129-998", graph.review[report])

    def test_only_conclusion_versus_explicit_entire_evidence_obligation(self):
        for wording, expected in (("审计仍须保留整份报告和全部原件", True), ("发布人仅留结论", False)):
            with self.subTest(wording=wording):
                report = self.write("report.md", f"# 归档对账报告\n- report_status: completed\n"
                                    f"- current_use: {wording}\n| [附件](old.md) | 已核实 |")
                graph = self.graph("[结果](report.md)")
                self.assertEqual(graph.reports[report].status, "active")
                self.assertEqual("old.md" in graph.current.get(report, ""), expected)
                self.assertNotIn(report, graph.review)

    def test_active_task_anchor_or_whole_claim_limits_which_links_it_protects(self):
        report = self.write("docs/report.md", "# 对账结果\n- report_status: completed\n"
                            "## 发布基线\n已核对 [当前基线](needed.md)\n## 已核对的旧检查\n[旧项](spare.md)")
        task = self.write("logic_changes/release/logic_change.md", "")
        for use, names in (("发布前按[报告](../../docs/report.md#发布基线)验收。", ["needed.md"]),
                           ("审计仍须保留整份[报告](../../docs/report.md)。", ["needed.md", "spare.md"])):
            with self.subTest(use=use):
                graph = self.graph("[历史登记](docs/report.md)", tasks={task: use})
                self.assertEqual(graph.reports[report].status, "active")
                self.assertEqual(list(markdown_link_targets(graph.current[report])), names)
        graph = self.graph("", tasks={task: "发布前依据[报告](../../docs/report.md)确定放行。"})
        self.assertEqual(graph.reports[report].status, "review")
        self.assertIn("所需依据范围", graph.reports[report].reason)
        self.assertNotIn(report, graph.current)

    def test_conflicting_report_and_independent_dependency_survive_with_their_own_reasons(self):
        report = self.write("docs/close.md", "# 对账报告\n- report_status: completed\n- report_status: active\n[凭证](support.md)")
        support = self.write("docs/support.md", "发布手册\n[现行依据](dec.md)")
        graph = self.graph("[旧材料](docs/close.md) [发布指南](docs/support.md)")
        self.assertEqual(graph.reports[report].status, "review")
        self.assertIn("support.md", graph.review[report])
        self.assertIn("dec.md", graph.current[support])
        self.assertNotIn(support, graph.review)

    def test_markdown_target_trace_switch_excludes_examples_and_unused_definitions(self):
        text = ("[活动][live]\n仅供追溯：[旧项][past]\n<!-- [内部](hidden.md) -->\n"
                "`[样例](code.md)`\n```md\n[样例](fenced.md)\n```\n"
                "## 仅供追溯\n[仅在此处](trace.md)\n[live]: active.md\n[past]: old.md\n[unused]: lost.md")
        self.assertEqual(list(markdown_link_targets(text)), ["active.md"])
        self.assertEqual(list(markdown_link_targets(text, include_trace=True)), ["active.md", "old.md", "trace.md"])

    def test_legacy_handoff_clears_checked_items_and_preserves_only_real_obligations(self):
        base = ("# 10 月导入改动的 Git 核对报告\n本次任务已完成。修复已验收，结论已经写入导入规则，没有后续复测。\n"
                "## 已核对的历史记录\n[A](old1.md) [B](old2.md) [C](old3.md) [D](old4.md)；4 项已核。\n")
        report = self.write("result.md", base)
        graph = self.graph("[上次结果](result.md)")
        self.assertEqual(graph.reports[report].status, "completed")
        self.assertEqual((graph.current, graph.review), ({}, {}))
        self.write("result.md", base + "## 签章附件\n合同约定，签章原件保存到 2030 年。\n[签字裁决书](sign.md) 由档案员保存至合同期满。")
        graph = self.graph("[上次结果](result.md)")
        self.assertEqual(graph.reports[report].status, "active")
        self.assertEqual(list(markdown_link_targets(graph.current[report])), ["sign.md"])
        self.write("result.md", base + "## 跨年卷\n[跨年卷字段差异](year.md) 对应的问题仍然存在。新版转换器修正前不可删除。")
        graph = self.graph("[上次结果](result.md)")
        self.assertEqual(graph.reports[report].status, "review")
        self.assertEqual(list(markdown_link_targets(graph.review[report])), ["year.md"])
        self.write("result.md", base + "## 附件\n[用途未注明](attachment.md)")
        graph = self.graph("[上次结果](result.md)")
        self.assertEqual(graph.reports[report].status, "review")
        self.assertEqual(list(markdown_link_targets(graph.review[report])), ["attachment.md"])

    def test_past_examination_and_ongoing_use_on_same_line(self):
        report = self.write("check.md", "# 一次性对账报告\n- report_status: completed\n"
                            "本次审计使用了 [凭证](receipt.md)，核对已完成。\n"
                            "当时按 [曾用项](old.md)，上线时仍需 [基线](baseline.md)。")
        graph = self.graph("[结果](check.md)")
        self.assertEqual(graph.reports[report].status, "active")
        self.assertEqual(list(markdown_link_targets(graph.current[report])), ["baseline.md"])
        self.assertNotIn(report, graph.review)

    def test_explicit_unmet_exit_requires_review_but_a_trigger_alone_does_not(self):
        target = "## 已核对\n[回执](receipt.md)"
        for condition, status in (("签字回执尚未收到", "review"), ("核对完成后退出", "completed")):
            with self.subTest(condition=condition):
                report = self.write("check.md", f"# 核对报告\n- report_status: completed\n- exit_condition: {condition}\n{target}")
                graph = self.graph("[结果](check.md)")
                self.assertEqual(graph.reports[report].status, status)
                self.assertEqual(report in graph.review, status == "review")

    def test_ordinary_navigation_must_not_claim_an_operational_use(self):
        self.assertEqual(current_document_evidence("# 杂记\n[某条记录](one.md)"), "")
        self.assertEqual(current_document_evidence("# 文档目录\n[运行手册](logs.md)"), "")
        practical = "# 交接\n[旧记录](old.md)。运行时请核对 [实际依据][basis]。\n[basis]: live.md"
        self.assertEqual(list(markdown_link_targets(current_document_evidence(practical))), ["live.md"])
        manual = "# 操作手册\n[配置依据](a.md)；当时按 [旧依据](b.md)。\n## 仅供追溯\n[过往](c.md)"
        self.assertEqual(list(markdown_link_targets(current_document_evidence(manual))), ["a.md"])

    def test_two_handbooks_keep_both_purposes_and_only_their_requested_sections(self):
        report = self.write("report.md", "# 对账报告\n- report_status: completed\n## 已核对\n"
                            "### 启动基线\n[启动](boot.md)\n### 回滚基线\n[回滚](rollback.md)\n### 旧试验\n[旧](old.md)")
        self.write("live/start.md", "# 启动手册\n发布前依照 [报告](../report.md#启动基线)核对服务。")
        self.write("live/recover.md", "# 恢复手册\n回滚前依照 [报告](../report.md#回滚基线)恢复。")
        graph = self.graph("[手册](live/start.md) [恢复](live/recover.md)")
        self.assertEqual(graph.reports[report].status, "active")
        self.assertIn("live/start.md", graph.reports[report].current_use)
        self.assertIn("live/recover.md", graph.reports[report].current_use)
        self.assertCountEqual(markdown_link_targets(graph.current[report]), ["boot.md", "rollback.md"])

    def test_explicit_whole_or_named_section_can_require_trace_only_attachments(self):
        report = self.root / "check.md"
        annex = self.write("annex.md", "original")
        contents = "# 对账报告\n- report_status: completed\n{use}\n## 附件（仅供追溯）\n[原件](annex.md)"
        for use, source in (("- current_use: 审计须保留整份报告及全部原件", "[摘要](check.md)"),
                            ("", "合同审计必须使用全套[报告](check.md)"),
                            ("", "恢复时使用[报告附录](check.md#附件仅供追溯)")):
            with self.subTest(use=use, source=source):
                self.write("check.md", contents.format(use=use))
                graph = self.graph(source)
                self.assertIn(annex, graph.documents)
                self.assertIn("annex.md", graph.current[report])
        self.write("check.md", contents.format(use=""))
        self.assertNotIn(annex, self.graph("[摘要](check.md)").documents)


if __name__ == "__main__":
    unittest.main()
