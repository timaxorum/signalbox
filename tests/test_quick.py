"""Offline tests with real Git and stubbed model replies."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from signalbox import quick

DOC = "# Intro\n\nThe agent writs a report.\n"
EDITS = {"edits": [{"line": 3, "text": "The agent writes a report."}]}


class QuickTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "README.md"
        self.file.write_text(DOC)
        self.git("init", "-q")
        self.git("add", ".")
        self.commit()

    def git(self, *args, **kwargs):
        return quick.git(self.root, *args, **kwargs)

    def commit(self):
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qam", "fixture")

    def run_quick(self):
        return quick.run(self.root, "README.md", "Fix the typo")

    def test_reviewed_patch_only(self):
        with patch.object(quick, "ask", side_effect=[EDITS, {"approved": True}]) as ask:
            receipt, diff = self.run_quick()
        self.assertEqual([c.args[0] for c in ask.call_args_list], ["sonnet", "opus"])
        self.assertEqual(ask.call_args.args[2]["patch"], diff.decode())
        self.assertEqual(receipt["sha256"], hashlib.sha256(diff).hexdigest())
        self.assertEqual(self.git("status", "--porcelain"), b"")
        self.git("apply", "-", data=diff)
        self.assertEqual(self.file.read_text(), DOC.replace("writs", "writes"))

    def test_paths_escalate_before_model(self):
        with patch.object(quick, "ask") as ask:
            for path in ("../README.md", "docs/../README.md", "src/code.rs",
                         ".github/actions.md", "docs/missing.md", "docs/hook.sh"):
                with self.subTest(path=path), self.assertRaises(quick.Full):
                    quick.run(self.root, path, "test")
            ask.assert_not_called()

    def test_symlink_and_executable(self):
        docs = self.root / "docs"
        docs.mkdir()
        (docs / "link.md").symlink_to("../README.md")
        self.file.chmod(0o755)
        self.git("add", ".")
        self.git("update-index", "--chmod=+x", "README.md")
        self.commit()
        for path in ("docs/link.md", "README.md"):
            with self.assertRaises(quick.Full):
                quick.snapshot(self.root, path)

    def test_invalid_edit_escalates(self):
        for edits in ([], EDITS["edits"] * 2, [{"line": 1, "text": "Replace heading"}],
                      [{"line": 3, "text": "New\nline"}], [{"line": 3, "text": "<b>Hello"}],
                      [{"line": 3, "text": "Change", "path": "other.md"}],
                      [{"line": True, "text": "Change"}]):
            with self.subTest(edits=edits), self.assertRaises(quick.Full):
                quick.propose("README.md", DOC, {"edits": edits})

    def test_protected_content(self):
        for doc in ("~~~\n\nText\n~~~\n", "---\n\nText\n---\n", "<div>\n\nText\n"):
            with self.assertRaises(quick.Full):
                quick.propose("README.md", doc, EDITS)

    def test_rejection_or_invalid_review(self):
        for answer in ({"approved": False}, {"approved": 1}, {"approved": "true"}, None):
            with patch.object(quick, "ask", side_effect=[EDITS, answer]):
                with self.assertRaises(quick.Full):
                    self.run_quick()

    def test_new_head_during_review(self):
        def fake(model, task, ctx):
            if model == "sonnet":
                return EDITS
            self.file.write_text(DOC + "Another change.\n")
            self.commit()
            return {"approved": True}

        with patch.object(quick, "ask", side_effect=fake), self.assertRaises(quick.Full):
            self.run_quick()

    def test_cli_scope_failure_has_no_patch(self):
        result = subprocess.run(
            [sys.executable, "-c", "from signalbox.cli import main; raise SystemExit(main())",
             "quick", "main.rs", "--body-file", str(self.file), "--repo-path", str(self.root)],
            capture_output=True,
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertFalse(result.stdout)
        self.assertEqual(json.loads(result.stderr)["status"], "requires_full")

    def test_cli_issue_to_reviewed_patch(self):
        import os
        with tempfile.TemporaryDirectory() as temp:
            gh = Path(temp) / "gh"
            gh.write_text('#!/bin/sh\n[ "$3" = 42 ] || exit 2\necho "Fix the typo"\n')
            gh.chmod(0o755)
            model = Path(temp) / "claude"
            model.write_text("""#!/usr/bin/env python3
import json, sys
args = sys.argv
assert args[args.index("--tools")+1] == ""
assert "--strict-mcp-config" in args and "mcp__*" in args
prompt = sys.stdin.read()
assert "Fix the typo" in prompt
if "sonnet" in args:
    print(json.dumps({"edits":[{"line":3,"text":"The agent writes a report."}]}))
else:
    assert "opus" in args and "+The agent writes a report." in prompt
    print(json.dumps({"approved":True}))
""")
            model.chmod(0o755)
            result = subprocess.run(
                [sys.executable, "-c", "from signalbox.cli import main; raise SystemExit(main())",
                 "quick", "README.md", "--issue", "42", "--repo-path", str(self.root)],
                env=dict(os.environ, PATH=temp + os.pathsep + os.environ["PATH"]),
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stderr)["issue"], 42)
            self.assertIn(b"+The agent writes a report.", result.stdout)
            self.assertEqual(self.git("status", "--porcelain"), b"")
