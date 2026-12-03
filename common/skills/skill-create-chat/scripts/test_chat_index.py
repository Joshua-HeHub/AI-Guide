import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("chat_index.py")
SESSION_ID = "1e2abda3-b0b9-4d7e-8ccf-0abf785f2562"
OTHER_ID = "fd03de5b-c468-43bb-837e-5dc7af66be7e"
TITLE = "\u6280\u80fd\u4f18\u5316"


class ChatIndexTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = Path(self.temporary.name) / "private" / "index.sqlite3"

    def run_cli(self, *arguments, success=True):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--database", str(self.database), *arguments],
            capture_output=True, text=True, timeout=10,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result

    def register(self, *arguments, identity=SESSION_ID, goal=TITLE):
        return self.run_cli(
            "register", "--session-id", identity, "--title", TITLE,
            "--goal", goal, *arguments,
        )["record"]

    def test_repeated_registration_preserves_paths_and_merges_keywords(self):
        first = self.register("--debug-path", self.temporary.name, "--keywords", "create-chat")
        second = self.register("--keywords", "retro", "create-chat")
        self.assertEqual(second["registered_at"], first["registered_at"])
        self.assertEqual(second["debug_path"], self.temporary.name)
        self.assertEqual(second["keywords"], ["create-chat", "retro"])
        with sqlite3.connect(str(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM chats").fetchone()[0], 1)

    def test_goal_change_requires_explicit_confirmation(self):
        self.register()
        failure = self.run_cli(
            "register", "--session-id", SESSION_ID, "--title", TITLE,
            "--goal", "different goal", success=False,
        )
        self.assertIn("--confirm-goal-change", failure.stderr)
        self.assertEqual(self.run_cli("search", SESSION_ID)["matches"][0]["goal"], TITLE)
        changed = self.register("--confirm-goal-change", goal="different goal")
        self.assertEqual(changed["goal"], "different goal")

    def test_search_supports_chinese_aliases_and_ids(self):
        self.register("--keywords", "Create-Chat", "60980109")
        for query in (TITLE, "CREATE-CHAT", "60980109", SESSION_ID):
            with self.subTest(query=query):
                result = self.run_cli("search", query)
                self.assertEqual(result["matches"][0]["session_id"], SESSION_ID)
                self.assertEqual(result["matches"][0]["matched_terms"], [query.casefold()])

    def test_missing_index_search_does_not_create_files(self):
        result = self.run_cli("search", "old chat")
        self.assertTrue(result["index_missing"])
        self.assertEqual(result["matches"], [])
        self.assertFalse(self.database.parent.exists())

    def test_search_is_read_only_and_unmatched_is_empty(self):
        self.register()
        before = self.database.read_bytes()
        self.assertEqual(self.run_cli("search", "not-registered")["matches"], [])
        self.assertEqual(self.database.read_bytes(), before)

    def test_same_title_keeps_distinct_sessions_and_limits_results(self):
        self.register()
        self.register(identity=OTHER_ID)
        self.assertEqual(len(self.run_cli("search", TITLE)["matches"]), 2)
        self.assertEqual(len(self.run_cli("search", TITLE, "--limit", "1")["matches"]), 1)
        self.run_cli("search", TITLE, "--limit", "0", success=False)

    def test_invalid_id_and_date_fail_before_creating_index(self):
        for arguments in (
            ("--session-id", "guessed-id"),
            ("--session-id", SESSION_ID, "--session-date", "not-a-date"),
        ):
            self.run_cli(
                "register", "--title", TITLE, "--goal", TITLE, *arguments, success=False,
            )
        self.assertFalse(self.database.exists())

    def test_corrupt_index_is_not_rebuilt(self):
        self.database.parent.mkdir()
        self.database.write_bytes(b"not a sqlite database")
        self.run_cli("search", TITLE, success=False)
        self.assertEqual(self.database.read_bytes(), b"not a sqlite database")

    @unittest.skipUnless(os.name == "posix", "POSIX permissions required")
    def test_new_index_is_private(self):
        self.register()
        self.assertEqual(stat.S_IMODE(self.database.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.database.parent.stat().st_mode), 0o700)


if __name__ == "__main__":
    unittest.main()
