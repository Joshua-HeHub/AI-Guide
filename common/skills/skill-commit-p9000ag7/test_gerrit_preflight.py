import copy
import unittest

from gerrit_preflight import check_update, parse_branch_tip, parse_query, verify_revision


CHANGE_ID = "I" + "a" * 40
REVISION = "b" * 40
BASE = "c" * 40


def change():
    return {
        "number": "19812", "id": CHANGE_ID,
        "project": "IPT/BMC/example", "branch": "P9500AG7", "status": "NEW",
        "subject": "Old issue, explicitly reusable by the user",
        "currentPatchSet": {
            "number": "2", "revision": REVISION,
            "ref": "refs/changes/12/19812/2",
        },
    }


def arguments():
    return {
        "number": 19812, "project": "IPT/BMC/example", "branch": "P9500AG7",
        "message": "New approved issue\n\nChange-Id: " + CHANGE_ID + "\n",
        "parents": [BASE], "branch_tip": BASE,
    }


class GerritPreflightTests(unittest.TestCase):
    def test_branch_tip_comes_from_one_exact_ls_remote_ref(self):
        self.assertEqual(parse_branch_tip(BASE + "\trefs/heads/P9500AG7\n", "P9500AG7"), BASE)
        for output in ("", BASE + "\trefs/heads/other\n",
                       BASE + "\trefs/heads/P9500AG7\n" + REVISION + "\trefs/heads/other\n"):
            with self.subTest(output=output):
                with self.assertRaises(ValueError):
                    parse_branch_tip(output, "P9500AG7")

    def test_statistics_are_not_a_change(self):
        with self.assertRaises(ValueError):
            parse_query('{"type":"stats","rowCount":0}\n')

    def test_multiple_changes_are_rejected(self):
        import json
        with self.assertRaises(ValueError):
            parse_query(json.dumps(change()) + "\n" + json.dumps(change()))

    def test_query_errors_do_not_become_new_changes(self):
        with self.assertRaises(ValueError):
            parse_query('{"type":"error","message":"query denied"}\n')

    def test_different_subject_is_allowed_when_target_is_explicit(self):
        result = check_update(change(), **arguments())
        self.assertEqual(result["change"], 19812)
        self.assertEqual(result["change_id"], CHANGE_ID)
        self.assertEqual(result["action"], "update-existing")

    def test_local_change_id_does_not_override_requested_number(self):
        inputs = arguments()
        inputs["message"] = "Bug fix\n\nChange-Id: I" + "d" * 40
        with self.assertRaises(ValueError):
            check_update(change(), **inputs)

    def test_wrong_project_branch_or_number_is_rejected(self):
        for field in ("project", "branch", "number"):
            with self.subTest(field=field):
                remote = change()
                remote[field] = "different"
                with self.assertRaises(ValueError):
                    check_update(remote, **arguments())

    def test_closed_change_requires_separate_restore_decision(self):
        for state in ("ABANDONED", "MERGED"):
            with self.subTest(state=state):
                remote = change()
                remote["status"] = state
                with self.assertRaises(ValueError):
                    check_update(remote, **arguments())

    def test_malformed_current_patchset_is_rejected(self):
        remote = change()
        remote["currentPatchSet"]["ref"] = "refs/changes/75/20075/1"
        with self.assertRaises(ValueError):
            check_update(remote, **arguments())

    def test_extra_commits_and_merge_parents_are_rejected(self):
        for parents in ([REVISION], [BASE, REVISION]):
            with self.subTest(parents=parents):
                inputs = arguments()
                inputs["parents"] = parents
                with self.assertRaises(ValueError):
                    check_update(change(), **inputs)

    def test_duplicate_or_nonfooter_change_ids_are_rejected(self):
        for message in (
            "Fix\n\nChange-Id: " + CHANGE_ID + "\nCherry-picked from old commit",
            "Fix\n\nChange-Id: " + CHANGE_ID + "\nChange-Id: " + CHANGE_ID,
        ):
            with self.subTest(message=message):
                inputs = arguments()
                inputs["message"] = message
                with self.assertRaises(ValueError):
                    check_update(change(), **inputs)

    def test_updated_revision_must_belong_to_the_requested_change(self):
        expected = check_update(change(), **arguments())
        pushed = copy.deepcopy(change())
        pushed["currentPatchSet"].update(number="3", revision="d" * 40,
                                         ref="refs/changes/12/19812/3")
        self.assertTrue(verify_revision(pushed, expected, "d" * 40))
        pushed["number"] = "20075"
        self.assertFalse(verify_revision(pushed, expected, "d" * 40))


if __name__ == "__main__":
    unittest.main()