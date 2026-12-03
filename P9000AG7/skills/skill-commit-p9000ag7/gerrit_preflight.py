#!/usr/bin/env python3
"""Read-only checks for updating the Gerrit Change explicitly named by the user."""

import argparse
import json
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit


REVISION = re.compile(r"[0-9a-f]{40}")
CHANGE_ID = re.compile(r"I[0-9a-f]{40}")


def parse_query(output):
    try:
        rows = [json.loads(line) for line in output.splitlines() if line.strip()]
    except (ValueError, TypeError):
        raise ValueError("Invalid Gerrit JSON response") from None
    if any(row.get("type") == "error" for row in rows):
        raise ValueError("Gerrit query failed; do not substitute a new Change")
    changes = [row for row in rows if "number" in row]
    if len(changes) != 1:
        raise ValueError("Expected exactly one requested Gerrit Change")
    return changes[0]


def _identity(change, number, project, branch):
    if (str(change.get("number")) != str(number) or change.get("project") != project
            or change.get("branch") != branch):
        raise ValueError("Gerrit number, project, or branch differs from the requested target")
    if change.get("status") not in ("NEW", "DRAFT"):
        raise ValueError("Target Change is not open; restore or reuse needs a separate decision")
    if not CHANGE_ID.fullmatch(change.get("id", "")):
        raise ValueError("Remote Change-Id is missing or malformed")
    patchset = change.get("currentPatchSet", {})
    try:
        patchset_number = int(patchset["number"])
    except (ValueError, TypeError, KeyError):
        raise ValueError("Remote current patchset is missing") from None
    expected_ref = f"refs/changes/{int(number) % 100:02d}/{number}/{patchset_number}"
    if (patchset_number < 1 or patchset.get("ref") != expected_ref
            or not REVISION.fullmatch(patchset.get("revision", ""))):
        raise ValueError("Current patchset ref or revision does not match the requested Change")
    return patchset


def check_update(change, *, number, project, branch, message, parents, branch_tip):
    patchset = _identity(change, number, project, branch)
    footers = re.findall(r"^Change-Id: (I[0-9a-f]{40})$", message, re.MULTILINE)
    if (len(footers) != 1 or not message.strip().splitlines()
            or message.strip().splitlines()[-1] != "Change-Id: " + footers[0]):
        raise ValueError("Keep exactly one valid Change-Id as the final commit footer")
    if footers[0] != change["id"]:
        raise ValueError("Local Change-Id differs from the requested target; do not push")
    if not REVISION.fullmatch(branch_tip) or parents != [branch_tip]:
        raise ValueError("Expected one isolated commit directly on the current target branch tip")
    return {
        "action": "update-existing", "change": int(number), "project": project,
        "branch": branch, "change_id": change["id"],
        "patchset": int(patchset["number"]), "previous_revision": patchset["revision"],
        "previous_subject": change.get("subject", ""),
        "local_subject": message.splitlines()[0], "push_ref": "refs/for/" + branch,
        "base_revision": branch_tip,
    }


def verify_revision(change, expected, revision):
    try:
        patchset = _identity(change, expected["change"], expected["project"], expected["branch"])
        return (change["id"] == expected["change_id"]
                and patchset["revision"] == revision
                and int(patchset["number"]) > int(expected["patchset"]))
    except (KeyError, TypeError, ValueError):
        return False


def parse_branch_tip(output, branch):
    rows = [line.split() for line in output.splitlines() if line.strip()]
    if (len(rows) != 1 or len(rows[0]) != 2 or rows[0][1] != "refs/heads/" + branch
            or not REVISION.fullmatch(rows[0][0])):
        raise ValueError("Cannot confirm exactly one current target branch tip")
    return rows[0][0]


def _run(arguments, *, cwd=None, input_text=None):
    result = subprocess.run(arguments, cwd=cwd, input=input_text, capture_output=True,
                            text=True, timeout=30)
    if result.returncode:
        raise RuntimeError("Read-only command failed; no write or automatic fallback was run")
    return result.stdout.strip()


def _remote(repo, name):
    origin = urlsplit(_run(["git", "remote", "get-url", name], cwd=repo))
    project = unquote(origin.path).strip("/").removesuffix(".git")
    if (origin.scheme != "ssh" or not origin.hostname or origin.password
            or not re.fullmatch(r"[A-Za-z0-9._/-]+", project)):
        raise ValueError("Expected the repository's existing SSH Gerrit remote")
    destination = origin.hostname
    if origin.username:
        destination = unquote(origin.username) + "@" + destination
    command = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
               "-o", "ConnectTimeout=10", "-p", str(origin.port or 22), destination]
    return project, command


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--change", required=True, type=int)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--remote", default="origin")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inspect", help="Read the exact remote Change before constructing a commit")
    check = commands.add_parser("check", help="Check the isolated local commit; never push")
    check.add_argument("--commit", default="HEAD")
    verify = commands.add_parser("verify", help="Read a preflight JSON from stdin and verify a pushed revision")
    verify.add_argument("--revision", required=True)
    args = parser.parse_args(argv)
    if (args.change <= 0 or not re.fullmatch(r"[A-Za-z0-9._/-]+", args.branch)
            or not re.fullmatch(r"[A-Za-z0-9._-]+", args.remote)):
        parser.error("Invalid target Change, branch, or remote")
    project, ssh = _remote(args.repo, args.remote)
    output = _run(ssh + ["gerrit", "query", "--format=JSON", "--current-patch-set",
                         "change:" + str(args.change)])
    remote = parse_query(output)
    patchset = _identity(remote, args.change, project, args.branch)
    if args.command == "inspect":
        result = {
            "change": args.change, "project": project, "branch": args.branch,
            "change_id": remote["id"], "status": remote["status"],
            "subject": remote.get("subject", ""), "current_patchset": patchset,
        }
    elif args.command == "check":
        if args.commit.startswith("-"):
            parser.error("--commit must be a Git revision, not an option")
        revision = _run(["git", "rev-parse", "--verify", args.commit + "^{commit}"], cwd=args.repo)
        message = _run(["git", "show", "-s", "--format=%B", revision], cwd=args.repo)
        parents = _run(["git", "show", "-s", "--format=%P", revision], cwd=args.repo).split()
        branch_output = _run([
            "git", "-c", "core.sshCommand=ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10",
            "ls-remote", "--exit-code", args.remote, "refs/heads/" + args.branch,
        ], cwd=args.repo)
        result = check_update(remote, number=args.change, project=project, branch=args.branch,
                              message=message, parents=parents,
                              branch_tip=parse_branch_tip(branch_output, args.branch))
        result["local_revision"] = revision
        result["files"] = _run(["git", "diff-tree", "--no-commit-id", "--name-only", "-r", revision],
                               cwd=args.repo).splitlines()
        result["commit_message"] = message
    else:
        expected = json.load(sys.stdin)
        if (expected.get("change") != args.change or expected.get("branch") != args.branch
                or expected.get("project") != project):
            raise ValueError("Verification input differs from the requested target")
        if not REVISION.fullmatch(args.revision) or not verify_revision(remote, expected, args.revision):
            raise ValueError("Requested Change does not contain the expected new patchset revision")
        result = {"verified": True, "change": args.change, "revision": args.revision,
                  "patchset": patchset["number"], "status": remote["status"]}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        print("Gerrit preflight stopped: " + detail + ". No write was performed.", file=sys.stderr)
        sys.exit(1)