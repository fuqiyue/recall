"""A single-path cleanup is retryable and cannot hide changed or unrelated work."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from pending_cleanup import check_pending_cleanup, pending_rows, retired_task_paths
from task_cleanup import cleanup
from task_context import index_update, snapshot
from workspace_check import check_workspace

TASK = "CHG-20261129-example"
LABEL = "logic_changes/receipt/logic_change.md"


class TaskCleanupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="recall-cleanup-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        shutil.copytree(ROOT / "references/examples/mini-project", self.root, dirs_exist_ok=True)
        self.body = self.root / LABEL
        self.body.parent.mkdir(parents=True)
        self.delivery = self.root / "accepted.txt"
        self.delivery.write_text("accepted in staging", encoding="utf-8")
        self.index = self.root / "logic_version/index.md"
        self.index.parent.mkdir(parents=True, exist_ok=True)
        self.index.write_text("# index\n\n### Other records\n\nunchanged\n", encoding="utf-8")
        self.data = (f"## {TASK}: 已验收\n- status: promoting\n- effective: false\n"
                     "- decision_confirmed_by: user\n- decision_confirmed_at: 2026-11-29\n"
                     "- cleanup_disposition: delete\n- cleanup_delivery: accepted.txt\n"
                     "- current_result: staging acceptance passed\n- next_action: none\n").encode()
        self.body.write_bytes(self.data)

    def execute(self, write=True):
        return cleanup(self.root, "logic_changes/receipt", write=write)

    def active(self):
        return [i["id"] for i in snapshot(self.root)["items"]]

    def test_preview_write_and_repeat(self):
        roots = [p for p in self.root.rglob("*") if p.is_file()]
        before = {p: p.read_bytes() for p in roots}
        self.assertEqual(self.execute(False)["state"], "ready")
        self.assertEqual(before, {p: p.read_bytes() for p in roots})
        first = self.execute()
        self.assertTrue(first["cleanup_complete"], first)
        self.assertEqual(first["deleted"], [LABEL, "logic_changes/receipt"])
        self.assertTrue(self.execute()["cleanup_complete"])
        self.assertTrue(self.delivery.exists())

    def test_denied_delete_seals_original_and_refuses_drift(self):
        with patch.object(Path, "unlink", side_effect=PermissionError("delete denied")):
            response = self.execute()
        self.assertTrue(response["retired"], response)
        self.assertFalse(response["cleanup_complete"])
        self.assertTrue(self.body.read_bytes().startswith(self.data))
        self.assertEqual(pending_rows(self.root), [])
        self.assertEqual(self.active(), [])
        self.assertEqual(check_pending_cleanup(self.root)["items"][0]["path"], LABEL)
        self.body.write_bytes(self.body.read_bytes() + b"new work\n")
        self.assertEqual(self.active(), [TASK.upper()])
        self.assertEqual(self.execute()["state"], "blocked")
        self.assertTrue(self.body.is_file())
        self.assertIn("invalid-pending-cleanup", [f["code"] for f in check_pending_cleanup(self.root)["findings"]])

    def test_missing_evidence_or_new_duplicate_does_not_hide_task(self):
        with patch.object(Path, "unlink", side_effect=PermissionError("delete denied")):
            self.assertTrue(self.execute()["retired"])
        self.delivery.unlink()
        self.assertEqual(self.active(), [TASK.upper()])
        self.delivery.write_bytes(b"accepted")
        duplicate = self.root / "logic_changes/second/logic_change.md"
        duplicate.parent.mkdir()
        duplicate.write_bytes(self.data)
        self.assertFalse(retired_task_paths(self.root))
        self.assertEqual(len(self.active()), 2)
        self.assertFalse(self.execute()["cleanup_complete"])
        self.assertTrue(self.body.exists())

    def test_read_only_body_records_in_existing_index_and_cannot_hide_changed_data(self):
        with patch.object(Path, "unlink", side_effect=PermissionError("delete denied")), \
             patch("task_cleanup.seal_body", side_effect=PermissionError("write denied")):
            first = self.execute()
        self.assertTrue(first["retired"], first)
        self.assertEqual(self.body.read_bytes(), self.data)
        self.assertEqual(self.active(), [])
        row = pending_rows(self.root)[0]
        self.assertEqual(row["sha256"], hashlib.sha256(self.data).hexdigest())
        self.assertEqual(row["archive"], "delivery:accepted.txt")
        self.body.write_bytes(self.data + b"reopened\n")
        self.assertEqual(self.active(), [TASK.upper()])
        self.assertFalse(self.execute()["cleanup_complete"])
        self.assertTrue(self.body.exists())

    def test_neither_location_writable_remains_active_and_keeps_errors(self):
        with patch.object(Path, "unlink", side_effect=PermissionError("delete denied")), \
             patch("task_cleanup.seal_body", side_effect=PermissionError("body read-only")), \
             patch("task_cleanup.update_register", side_effect=PermissionError("index read-only")):
            first = self.execute()
        self.assertFalse(first["retired"])
        self.assertFalse(first["cleanup_complete"])
        self.assertEqual(self.body.read_bytes(), self.data)
        self.assertEqual(self.active(), [TASK.upper()])
        pending = check_workspace(self.root)["pending_cleanup"]
        self.assertFalse(pending["cleanup_complete"])
        self.assertIn(LABEL, pending["remaining_paths"])
        self.assertEqual(pending["retired_paths"], [])
        self.assertIn("logic_version/index.md", [x["path"] for x in first["remaining"]])
        self.assertTrue(self.execute()["cleanup_complete"])

    def test_retry_last_empty_directory_and_bulletin(self):
        bulletin, _, desired = index_update(self.root, snapshot(self.root))
        bulletin.write_text(desired, encoding="utf-8")
        with patch.object(Path, "rmdir", side_effect=PermissionError("directory denied")), \
             patch("task_context.refresh_cleanup_bulletin", side_effect=PermissionError("bulletin denied")):
            first = self.execute()
        self.assertFalse(self.body.exists())
        self.assertTrue(self.body.parent.exists())
        self.assertEqual({p["path"] for p in first["remaining"]}, {"logic_changes/receipt", "logic_change.md"})
        self.assertTrue(self.execute()["cleanup_complete"])
        self.assertNotIn(LABEL, bulletin.read_text(encoding="utf-8"))

    def test_read_only_preview_shows_only_the_outstanding_bulletin(self):
        bulletin, _, desired = index_update(self.root, snapshot(self.root))
        bulletin.write_text(desired, encoding="utf-8")
        with patch("task_context.refresh_cleanup_bulletin", side_effect=PermissionError("bulletin denied")):
            self.assertFalse(self.execute()["cleanup_complete"])
        self.assertFalse(self.body.parent.exists())
        preview = self.execute(False)
        self.assertEqual([r["path"] for r in preview["remaining"]], ["logic_change.md"])
        self.assertIn(LABEL, bulletin.read_text(encoding="utf-8"))
        self.assertTrue(self.execute()["cleanup_complete"])

    def test_retries_missing_body_and_directory_before_removing_index_row(self):
        with patch.object(Path, "unlink", side_effect=PermissionError("delete denied")), \
             patch("task_cleanup.seal_body", side_effect=PermissionError("body read-only")):
            self.assertTrue(self.execute()["retired"])
        with patch("task_cleanup.update_register", side_effect=PermissionError("index locked")):
            result = self.execute()
        self.assertFalse(result["cleanup_complete"])
        self.assertFalse(self.body.parent.exists())
        self.assertEqual([item["path"] for item in result["remaining"]], ["logic_version/index.md"])
        pending = check_workspace(self.root)["pending_cleanup"]
        self.assertIn("logic_version/index.md", pending["remaining_paths"])
        self.assertNotIn(LABEL, pending["remaining_paths"])
        self.assertFalse(self.active())
        self.assertTrue(self.execute()["cleanup_complete"])
        self.assertEqual(pending_rows(self.root), [])
        self.assertIn("unchanged", self.index.read_text(encoding="utf-8"))

    def test_requires_disposition_receipt_no_unfinished_work_and_personal_governance(self):
        for source in [
            self.data.replace(b"promoting", b"verifying"), self.data.replace(b"accepted.txt", b"missing.txt"),
            self.data.replace(b"accepted.txt", LABEL.encode()), self.data.replace(b"cleanup_disposition: delete", b"note: delete"),
            self.data.replace(b"next_action: none", b"next_action: deploy"), self.data + b"- history_retention: compact\n",
            self.data + b"- reserved_version_id: VER-20261129-777\n", self.data + b"- depends_on: CHG-new\n",
            self.data + b"- decision_record: required\n", self.data + b"- questions_for_user: Who accepts the result?\n",
            self.data + b"- proposal_revision: 2\n- confirmed_proposal_revision: 1\n",
            self.data + b"- decision_gate: required\n- decision_state: pending\n",
            self.data + b"- governance_mode: collaborative\n", self.data + b"## CHG-second: New task\n",
        ]:
            with self.subTest(source=source):
                self.body.write_bytes(source)
                self.assertEqual(self.execute()["state"], "blocked")
                self.assertTrue(self.body.is_file())
        self.body.write_bytes(self.data.replace(b"accepted.txt", b"reply:accepted staging result sent to the owner"))
        self.assertTrue(self.execute()["cleanup_complete"])

    def test_draft_other_artifacts_and_undeclared_task_are_preserved(self):
        archive = self.root / "logic_version/records/logic_version-20261129-001-sample.md"
        archive.parent.mkdir(exist_ok=True)
        archive.write_text(f"- immutable: false\n- change_id: {TASK}\n", encoding="utf-8")
        self.assertEqual(self.execute()["state"], "blocked")
        archive.unlink()
        other = self.body.parent / "users.txt"
        other.write_text("keep me", encoding="utf-8")
        self.assertEqual(self.execute()["state"], "blocked")
        self.body.unlink()
        blocked = self.execute()
        self.assertFalse(blocked["cleanup_complete"])
        self.assertTrue(other.exists())
        self.assertEqual(cleanup(self.root, "accepted.txt", True)["state"], "blocked")
        self.assertTrue(self.delivery.is_file())

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_real_windows_sharing_denial_then_same_command_retries(self):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
        command = [sys.executable, "-B", str(ROOT / "scripts/recall.py"), "cleanup", "logic_changes/receipt", "--write", "--json"]
        handle = create(str(self.body), 0x80000000, 0x00000001, None, 3, 0x80, None)
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value, ctypes.get_last_error())
        try:
            denied = subprocess.run(command, cwd=self.root, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(denied.returncode, 1, denied.stdout + denied.stderr)
            first = json.loads(denied.stdout)
            self.assertTrue(first["retired"], first)
            self.assertFalse(first["cleanup_complete"])
            self.assertEqual(self.active(), [])
            self.assertEqual(self.body.read_bytes(), self.data)
            self.assertEqual(check_pending_cleanup(self.root)["items"][0]["path"], LABEL)
            self.assertTrue(pending_rows(self.root))
        finally:
            self.assertTrue(close(handle))
        retry = subprocess.run(command, cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        second = json.loads(retry.stdout)
        self.assertTrue(second["cleanup_complete"], second)
        self.assertFalse(self.body.parent.exists())
        self.assertTrue(check_pending_cleanup(self.root)["cleanup_complete"])
        self.assertTrue(self.delivery.exists())
