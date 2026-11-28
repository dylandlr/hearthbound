"""Experiment-owner registry for #230. Keep its database outside Minecraft save backups."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import UUID

from event_scenarios import MAX_MANIFEST_BYTES, Scenario


def digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("expected a lowercase SHA-256 digest")
    return value


def world_id(value):
    if str(UUID(value)) != value:
        raise ValueError("expected a canonical world UUID")
    return value


def connect(path, mode):
    uri = Path(path).resolve().as_uri() + "?mode=" + mode
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA synchronous=EXTRA")
    return db


def declare(path, cohort, manifests):
    """Reserve all slots in a single transaction in a previously absent database."""
    digest(cohort)
    declared = []
    for filename in manifests:
        with Path(filename).open("rb") as f:
            scenario = Scenario.from_manifest(f.read(MAX_MANIFEST_BYTES + 1))
        if len(scenario.choices) != 1 or scenario.choices[0].kind != "crop_failure":
            raise ValueError("expected one latent crop choice")
        declared.append((scenario.trial_id, cohort, scenario.journal_run_id))
    if not declared or len({row[0] for row in declared}) != len(declared):
        raise ValueError("expected distinct predeclared slots")
    path = Path(path).resolve()
    os.close(os.open(path, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600))
    # A partial file remains evidence. Only the initial transaction installs v1.
    with closing(connect(path, "rw")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE slots (
            trial TEXT PRIMARY KEY, cohort TEXT NOT NULL, run TEXT UNIQUE NOT NULL,
            world TEXT UNIQUE, context TEXT, attempted INTEGER NOT NULL DEFAULT 0
        )""")
        db.executemany("INSERT INTO slots(trial, cohort, run) VALUES (?, ?, ?)", declared)
        db.execute("PRAGMA user_version=1")
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def check_version(db):
    if db.execute("PRAGMA user_version").fetchone()[0] != 1:
        raise ValueError("incomplete or unsupported registry")


def inspect(path, trial):
    with closing(connect(path, "ro")) as db:
        check_version(db)
        row = db.execute("SELECT * FROM slots WHERE trial=?", (trial,)).fetchone()
        if row is None:
            raise ValueError("undeclared trial")
        return dict(row)


def record(path, operation, trial, cohort, run, world, context):
    """A successful attempt claim consumes the slot even if the caller immediately stops."""
    key = (trial, digest(cohort), digest(run), world_id(world), digest(context))
    with closing(connect(path, "rw")) as db, db:
        check_version(db)
        if operation == "enroll":
            result = db.execute("""UPDATE slots SET world=?, context=?
                WHERE trial=? AND cohort=? AND run=? AND world IS NULL
                AND context IS NULL AND attempted=0""", (world, context, *key[:3]))
        elif operation == "begin-attempt":
            result = db.execute("""UPDATE slots SET attempted=1
                WHERE trial=? AND cohort=? AND run=? AND world=? AND context=? AND attempted=0""", key)
        else:
            raise ValueError("unknown registry operation")
        if result.rowcount != 1:
            raise ValueError("slot is absent, changed or already consumed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="operation", required=True)
    declaration = verbs.add_parser("declare")
    declaration.add_argument("database", type=Path)
    declaration.add_argument("cohort")
    declaration.add_argument("manifests", nargs="+", type=Path)
    for verb in ("enroll", "begin-attempt", "inspect"):
        cmd = verbs.add_parser(verb)
        cmd.add_argument("database", type=Path)
        cmd.add_argument("trial")
        if verb != "inspect":
            for field in ("cohort", "run", "world", "context"):
                cmd.add_argument(field)
    args = parser.parse_args()
    try:
        if args.operation == "declare":
            declare(args.database, args.cohort, args.manifests)
        elif args.operation == "inspect":
            print(json.dumps(inspect(args.database, args.trial), sort_keys=True))
        else:
            record(args.database, args.operation, args.trial, args.cohort,
                   args.run, args.world, args.context)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{args.operation} failed: {error}\n")


if __name__ == "__main__":
    main()
