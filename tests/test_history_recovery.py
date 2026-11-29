"""The compact preview may name a backup commit only after proving its contents."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import history_recovery
from history_recovery import find_recoverable_records


class HistoryRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name).resolve()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Recall Test")
        self.git("config", "user.email", "recall@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "commit.gpgSign", "false")
        self.git("config", "core.hooksPath", str(self.repo / "unused-hooks"))
        self.directory = self.repo / "logic_version" / "records"
        self.directory.mkdir(parents=True)

    def git(self, *args, data=None):
        result = subprocess.run(["git", *args], cwd=self.repo, input=data, capture_output=True,
                                check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout.strip().decode()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def record(self, slug, data=b"a decision\n"):
        path = self.directory / ("logic_version-20261129-001-" + slug + ".md")
        path.write_bytes(data)
        return path

    def recover(self, *paths, root=None):
        return find_recoverable_records(root or self.repo, {p.name: p for p in paths})

    def test_head_and_old_same_path_in_nested_project_accept_only_line_endings(self):
        project = self.repo / "课 程 [旧]"
        self.directory = project / "logic_version" / "records"
        self.directory.mkdir(parents=True)
        current = self.record("current", b"first\nsecond\r\n")
        changed = self.record("changed", b"old content\n")
        original = self.commit("first")
        changed.write_bytes(b"new content\n")
        head = self.commit("second")
        current.write_bytes(b"first\r\nsecond\n")
        changed.write_bytes(b"old content\r\n")
        self.assertEqual(self.recover(current, changed, root=project), {current.name: head, changed.name: original})
        changed.write_bytes(b"old content   \n")
        self.assertEqual(self.recover(changed, root=project), {})

    def test_worktree_reads_local_branch_but_never_reflog_or_working_only_data(self):
        (self.repo / "README.md").write_bytes(b"base")
        main = self.commit("base")
        self.git("switch", "-qc", "saved-record")
        record = self.record("branch")
        saved = self.commit("record")
        self.git("switch", "-q", "main")
        with tempfile.TemporaryDirectory() as temporary:
            checkout = Path(temporary).resolve() / "worktree"
            self.git("worktree", "add", "-q", "--detach", str(checkout), main)
            copy = checkout / record.relative_to(self.repo)
            copy.parent.mkdir(parents=True)
            copy.write_bytes(b"a decision\r\n")
            self.assertEqual(self.recover(copy, root=checkout), {copy.name: saved})
            self.git("branch", "-D", "saved-record")
            self.assertEqual(self.recover(copy, root=checkout), {})

    def test_index_or_identical_blob_at_different_path_is_insufficient(self):
        other = self.repo / "other.md"
        other.write_bytes(b"a decision\n")
        self.commit("unrelated document")
        staged = self.record("staged")
        self.git("add", str(staged))
        untracked = self.record("new")
        self.assertEqual(self.recover(staged, untracked), {})
        self.assertEqual(find_recoverable_records(self.repo, {staged.name: other}), {})

    def test_filter_cleaning_substantive_changes_cannot_supply_recovery_proof(self):
        self.git("config", "filter.trim.clean", "git stripspace")
        (self.repo / ".gitattributes").write_bytes(b"*.md filter=trim\n")
        record = self.record("filter", b"text\n")
        head = self.commit("canonical blob")
        self.assertEqual(self.recover(record), {record.name: head})
        record.write_bytes(b"text    \n")
        self.assertEqual(self.git("diff", "--", str(record)), "")
        self.assertEqual(self.recover(record), {})

    def test_no_repository_nested_repository_and_git_symlink_mode(self):
        record = self.record("link", b"somewhere")
        blob = self.git("hash-object", "-w", "--stdin", data=b"somewhere")
        self.git("update-index", "--add", "--cacheinfo", "120000", blob, record.relative_to(self.repo).as_posix())
        self.git("commit", "-qm", "historical symlink")
        self.assertEqual(self.recover(record), {})
        regular = self.record("real")
        head = self.commit("regular document")
        self.assertEqual(self.recover(regular), {regular.name: head})
        self.git("-C", str(self.directory), "init", "-q")
        self.assertEqual(self.recover(regular), {})
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            copy = root / regular.relative_to(self.repo)
            copy.parent.mkdir(parents=True)
            copy.write_bytes(regular.read_bytes())
            self.assertEqual(self.recover(copy, root=root), {})

    def test_filesystem_symlink_to_a_matching_file_is_not_a_record(self):
        record = self.record("symlink")
        self.commit("regular file")
        outside = self.repo / "outside.md"
        outside.write_bytes(record.read_bytes())
        record.unlink()
        try:
            os.symlink(outside, record)
        except OSError as exc:
            self.skipTest(f"cannot create a symlink here: {exc}")
        self.assertEqual(self.recover(record), {})

    def test_many_unmatched_records_share_a_single_history_walk(self):
        paths = [self.record(str(index)) for index in range(16)]
        head = self.commit("records")
        for path in paths:
            path.unlink()
        self.commit("remove records")
        self.directory.mkdir(parents=True, exist_ok=True)
        for path in paths:
            path.write_bytes(b"a decision\n")
        with patch.object(history_recovery, "read_local_git", wraps=history_recovery.read_local_git) as git:
            self.assertEqual(self.recover(*paths), {path.name: head for path in paths})
        self.assertEqual(sum(call.args[1] == "log" for call in git.call_args_list), 1)


if __name__ == "__main__":
    unittest.main()
