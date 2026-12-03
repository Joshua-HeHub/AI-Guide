import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import UUID


def default_database():
    root = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(root) / "copilot-chat-index" / "index.sqlite3"


def session_id(value):
    try:
        return str(UUID(value))
    except ValueError as error:
        raise argparse.ArgumentTypeError("session ID must be a UUID") from error


def session_date(value):
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise argparse.ArgumentTypeError("session date must be YYYY-MM-DD") from error


def register(database, args):
    if not args.title.strip() or not args.goal.strip():
        raise ValueError("title and goal must not be empty")
    database.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(
        str(database), os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600
    )
    try:
        os.fchmod(descriptor, 0o600)
    finally:
        os.close(descriptor)
    with closing(sqlite3.connect(str(database), timeout=2)) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS chats "
            "(session_id TEXT PRIMARY KEY, record_json TEXT NOT NULL)"
        )
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = connection.execute(
                "SELECT record_json FROM chats WHERE session_id = ?",
                (args.session_id,),
            ).fetchone()
            record = json.loads(previous[0]) if previous else {}
            goal = args.goal.strip()
            if record and record["goal"] != goal and not args.confirm_goal_change:
                raise ValueError(
                    "goal differs: obtain user approval, then use --confirm-goal-change"
                )
            now = datetime.now(timezone.utc).isoformat()
            record.update(
                session_id=args.session_id,
                title=args.title.strip(),
                goal=goal,
                registered_at=record.get("registered_at", now),
                updated_at=now,
                keywords=list(
                    dict.fromkeys(
                        record.get("keywords", [])
                        + [word.strip() for word in args.keywords if word.strip()]
                    )
                ),
            )
            for field in ("workspace", "transcript_path", "debug_path", "session_date"):
                value = getattr(args, field)
                if value is not None:
                    record[field] = value
            connection.execute(
                "INSERT INTO chats (session_id, record_json) VALUES (?, ?) "
                "ON CONFLICT(session_id) DO UPDATE SET record_json = excluded.record_json",
                (args.session_id, json.dumps(record, ensure_ascii=False)),
            )
    return {"index_path": str(database), "record": record}


def search(database, args):
    if not database.exists():
        return {"index_path": str(database), "index_missing": True, "matches": []}
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        rows = connection.execute("SELECT record_json FROM chats").fetchall()
    terms = list(dict.fromkeys(args.query.casefold().split()))
    matches = []
    for row in rows:
        record = json.loads(row[0])
        text = " ".join(
            [record["session_id"], record["title"], record["goal"]]
            + record["keywords"]
            + [record.get("workspace", "")]
        ).casefold()
        matched_terms = [term for term in terms if term in text]
        if not terms or matched_terms:
            matches.append(dict(record, matched_terms=matched_terms))
    matches.sort(
        key=lambda record: (len(record["matched_terms"]), record["updated_at"]),
        reverse=True,
    )
    return {"index_path": str(database), "matches": matches[: args.limit]}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Private local chat metadata index")
    parser.add_argument(
        "--database", type=Path, default=default_database(),
        help="private index path (default: %(default)s)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    registration = commands.add_parser("register", help="register or update one session")
    registration.add_argument("--session-id", type=session_id, required=True)
    registration.add_argument("--title", required=True)
    registration.add_argument("--goal", required=True)
    registration.add_argument("--keywords", nargs="*", default=[])
    registration.add_argument("--workspace")
    registration.add_argument("--transcript-path")
    registration.add_argument("--debug-path")
    registration.add_argument("--session-date", type=session_date)
    registration.add_argument("--confirm-goal-change", action="store_true")
    lookup = commands.add_parser("search", help="find local metadata without remote calls")
    lookup.add_argument("query", nargs="?", default="")
    lookup.add_argument("--limit", type=int, choices=range(1, 21), default=5)
    args = parser.parse_args(argv)
    database = args.database.expanduser().absolute()
    try:
        result = register(database, args) if args.command == "register" else search(database, args)
    except (OSError, sqlite3.Error, ValueError, KeyError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
