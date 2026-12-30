#!/usr/bin/env python3
"""Fail-closed checker for a restored SQLite database.

Only an explicit PASS exits 0. FAIL exits 1 and UNKNOWN exits 2, so a
startup script or restore gate must not promote a candidate on either.
The database is opened read-only. Expected identity values should be kept
outside the data directory being checked.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def result(status, reasons, details=None):
    return {"status": status, "reasons": reasons, "details": details or {}}


def sha256_of(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(path, expected_id=None, min_revision=None, application_id=None,
          user_version=None, expected_sha256=None,
          identity_table="_db_identity", id_column="id",
          revision_column="revision"):
    path = Path(path)
    for name in (identity_table, id_column, revision_column):
        if not IDENT.match(name):
            return result("UNKNOWN", [f"unsafe identifier: {name!r}"])
    if not path.is_file():
        return result("FAIL", ["database file is missing"])
    if path.stat().st_size == 0:
        return result("FAIL", ["database file is zero bytes"])
    details = {"path": str(path), "size": path.stat().st_size}
    if expected_sha256:
        actual = sha256_of(path)
        details["sha256"] = actual
        if actual.lower() != expected_sha256.lower():
            return result("FAIL", ["sha256 does not match the expected value "
                                   "(possible in-place overwrite)"], details)
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            integrity = [row[0] for row in conn.execute("PRAGMA integrity_check")]
            details["integrity_check"] = integrity
            if integrity != ["ok"]:
                return result("FAIL", ["integrity_check did not return ok"], details)
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            if fk:
                return result("FAIL", ["foreign_key_check found violations"], details)
            if application_id is not None:
                actual = conn.execute("PRAGMA application_id").fetchone()[0]
                details["application_id"] = actual
                if actual != application_id:
                    return result("FAIL", ["application_id mismatch"], details)
            if user_version is not None:
                actual = conn.execute("PRAGMA user_version").fetchone()[0]
                details["user_version"] = actual
                if actual != user_version:
                    return result("FAIL", ["user_version mismatch"], details)
            if expected_id is None and min_revision is None:
                return result("UNKNOWN", ["no expected identity or revision "
                                           "was supplied, so the right database "
                                           "cannot be confirmed"], details)
            rows = conn.execute(
                f'SELECT "{id_column}", "{revision_column}" FROM "{identity_table}"'
            ).fetchall()
            if len(rows) != 1:
                return result("UNKNOWN", ["identity table must contain exactly "
                                           "one row"], details)
            actual_id, actual_revision = rows[0]
            details["identity"] = actual_id
            details["revision"] = actual_revision
            if expected_id is not None and str(actual_id) != str(expected_id):
                return result("FAIL", ["database identity mismatch: this is a "
                                        "valid database, but not the expected one"],
                              details)
            if min_revision is not None:
                if not isinstance(actual_revision, int):
                    return result("UNKNOWN", ["revision is not an integer"], details)
                if actual_revision < min_revision:
                    return result("FAIL", ["revision is older than the minimum "
                                            "accepted revision"], details)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        if "no such table" in str(exc) or "no such column" in str(exc):
            return result("UNKNOWN", [f"identity metadata unavailable: {exc}"], details)
        return result("FAIL", [f"SQLite error: {exc}"], details)
    except OSError as exc:
        return result("UNKNOWN", [f"could not read database: {exc}"], details)
    return result("PASS", ["integrity, identity and revision checks passed"], details)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--expected-id")
    parser.add_argument("--min-revision", type=int)
    parser.add_argument("--application-id", type=int)
    parser.add_argument("--user-version", type=int)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--identity-table", default="_db_identity")
    parser.add_argument("--id-column", default="id")
    parser.add_argument("--revision-column", default="revision")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    outcome = check(args.database, args.expected_id, args.min_revision,
                    args.application_id, args.user_version,
                    args.expected_sha256, args.identity_table,
                    args.id_column, args.revision_column)
    if args.json:
        print(json.dumps(outcome, indent=2, sort_keys=True))
    else:
        print(outcome["status"] + ": " + "; ".join(outcome["reasons"]))
    return {"PASS": 0, "FAIL": 1, "UNKNOWN": 2}[outcome["status"]]


if __name__ == "__main__":
    sys.exit(main())
