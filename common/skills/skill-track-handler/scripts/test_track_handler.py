import copy
import os
from pathlib import Path
import tempfile
import unittest

from track_handler import (
    LOGIN_SCRIPT,
    approval_digest,
    approval_preview,
    load_credentials,
    prepare_plan,
    submit_once,
    validate_request,
    verify_saved,
)


def request():
    return {
        "defect_id": "60980107",
        "project": "P9500AG7",
        "theme": "BOX_Link_Status",
        "root_cause": "Host BMC access failures can cause false link alarms.",
        "comments": "1. Link probing updated.\n\n2. Original stress test pending.",
        "status": "Fixed",
        "owner": "Lei Zheng",
    }


def snapshot():
    return {
        "defect_id": "60980107",
        "project": "P9500AG7",
        "synopsis": "Stress test: BOX_Link_Status events",
        "root_cause": "",
        "comments": "Previous answer.",
        "status": "Assign",
        "owner": "Joshua He",
        "last_change": "11/20/2026 18:37:18",
        "priority": "High",
        "verify": {"ctlVerifyCount": "0"},
    }


class FakeTrack:
    def __init__(self, before, *, uncertain=False, corrupt=False):
        self.saved = copy.deepcopy(before)
        self.uncertain = uncertain
        self.corrupt = corrupt
        self.writes = 0
        self.reads = 0

    def read(self, defect_id, project):
        self.reads += 1
        return copy.deepcopy(self.saved)

    def write(self, reply):
        self.writes += 1
        self.saved.update({key: reply[key] for key in (
            "root_cause", "status", "owner"
        )})
        self.saved["comments"] = reply["comments"] + "\n" + self.saved["comments"]
        self.saved["last_change"] = "12/03/2026 15:33:00"
        if self.corrupt:
            self.saved["owner"] = ""
        if self.uncertain:
            raise TimeoutError("Response lost after the server saved the reply")


class TrackHandlerTests(unittest.TestCase):
    def test_native_login_does_not_click_or_embed_credentials(self):
        self.assertIn("f.submit()", LOGIN_SCRIPT)
        self.assertIn('h.value = "Login"', LOGIN_SCRIPT)
        self.assertNotIn(".click(", LOGIN_SCRIPT)
        self.assertNotIn("EXAMPLE_USER", LOGIN_SCRIPT)

    def test_request_preserves_approved_text(self):
        reply = request()
        reply["root_cause"] = "Host BMC uses IPMI+Ping; link state is different."
        self.assertEqual(validate_request(reply), reply)

    def test_request_rejects_control_characters_and_literal_escapes(self):
        for invalid in ("bad\rtext", "bad\x1btext", "bad\\rtext", "bad\\ntext"):
            with self.subTest(invalid=repr(invalid)):
                reply = request()
                reply["comments"] = invalid
                with self.assertRaises(ValueError):
                    validate_request(reply)

    def test_target_owner_and_status_are_required(self):
        for field in ("defect_id", "project", "theme", "status", "owner"):
            with self.subTest(field=field):
                reply = request()
                reply[field] = ""
                with self.assertRaises(ValueError):
                    validate_request(reply)

    def test_wrong_defect_or_theme_cannot_be_prepared(self):
        for field, value in (("defect_id", "60980001"), ("synopsis", "Other issue")):
            with self.subTest(field=field):
                before = snapshot()
                before[field] = value
                with self.assertRaises(ValueError):
                    prepare_plan(request(), before)

    def test_preview_is_plain_text_and_shows_all_changes(self):
        plan = prepare_plan(request(), snapshot())
        preview = approval_preview(plan)
        for text in ("60980107", "Fixed", "Lei Zheng", request()["root_cause"], request()["comments"]):
            self.assertIn(text, preview)
        self.assertNotIn("\\n", preview)
        self.assertNotIn("\r", preview)

    def test_changed_content_invalidates_approval(self):
        plan = prepare_plan(request(), snapshot())
        digest = approval_digest(plan)
        plan["reply"]["comments"] += " Changed after approval."
        client = FakeTrack(snapshot())
        with self.assertRaises(ValueError):
            submit_once(client, plan, digest)
        self.assertEqual(client.writes, 0)

    def test_changed_server_record_stops_before_writing(self):
        plan = prepare_plan(request(), snapshot())
        current = snapshot()
        current["last_change"] = "12/03/2026 15:32:00"
        client = FakeTrack(current)
        with self.assertRaises(ValueError):
            submit_once(client, plan, approval_digest(plan))
        self.assertEqual(client.writes, 0)

    def test_submit_once_reads_back_exact_fields(self):
        plan = prepare_plan(request(), snapshot())
        client = FakeTrack(snapshot())
        result = submit_once(client, plan, approval_digest(plan))
        self.assertTrue(result["verified"])
        self.assertEqual(client.writes, 1)
        self.assertGreaterEqual(client.reads, 2)

    def test_uncertain_response_is_read_back_not_retried(self):
        plan = prepare_plan(request(), snapshot())
        client = FakeTrack(snapshot(), uncertain=True)
        result = submit_once(client, plan, approval_digest(plan))
        self.assertTrue(result["verified"])
        self.assertTrue(result["response_uncertain"])
        self.assertEqual(client.writes, 1)

    def test_already_saved_reply_is_not_sent_again(self):
        plan = prepare_plan(request(), snapshot())
        client = FakeTrack(snapshot())
        client.write(request())
        client.writes = 0
        result = submit_once(client, plan, approval_digest(plan))
        self.assertTrue(result["already_saved"])
        self.assertEqual(client.writes, 0)

    def test_lost_owner_or_changed_priority_cannot_pass_verification(self):
        plan = prepare_plan(request(), snapshot())
        client = FakeTrack(snapshot(), corrupt=True)
        with self.assertRaises(RuntimeError):
            submit_once(client, plan, approval_digest(plan))
        self.assertEqual(client.writes, 1)
        client.saved["owner"] = "Lei Zheng"
        client.saved["priority"] = "Low"
        self.assertFalse(verify_saved(request(), client.saved, snapshot()))

    def test_credentials_use_private_key_value_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials"
            path.write_text("# fixture\nTRACK_USER=fixture-user\nTRACK_PASSWORD=fixture=secret\n")
            os.chmod(path, 0o600)
            self.assertEqual(load_credentials(path)["TRACK_PASSWORD"], "fixture=secret")
            os.chmod(path, 0o644)
            with self.assertRaises(ValueError):
                load_credentials(path)


if __name__ == "__main__":
    unittest.main()