import sqlite3
import tempfile
import unittest
from pathlib import Path

from sqlite_backup_checker import check, main


def make_db(path, identity="app-A", revision=2, with_identity=True):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA application_id = 12345")
    conn.execute("PRAGMA user_version = 3")
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO items VALUES (1, 'synthetic')")
    if with_identity:
        conn.execute("CREATE TABLE _db_identity (id TEXT, revision INTEGER)")
        conn.execute("INSERT INTO _db_identity VALUES (?, ?)", (identity, revision))
    conn.commit()
    conn.close()
    return path


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_correct_database_passes(self):
        db = make_db(self.dir / "app.db")
        outcome = check(db, expected_id="app-A", min_revision=2,
                        application_id=12345, user_version=3)
        self.assertEqual(outcome["status"], "PASS")
        self.assertEqual(main([str(db), "--expected-id", "app-A",
                               "--min-revision", "2"]), 0)

    def test_wrong_database_same_schema_fails(self):
        db = make_db(self.dir / "other.db", identity="app-B")
        outcome = check(db, expected_id="app-A", min_revision=1)
        self.assertEqual(outcome["status"], "FAIL")

    def test_older_valid_backup_fails(self):
        db = make_db(self.dir / "old.db", revision=1)
        outcome = check(db, expected_id="app-A", min_revision=2)
        self.assertEqual(outcome["status"], "FAIL")

    def test_missing_file_fails_and_creates_nothing(self):
        db = self.dir / "missing.db"
        self.assertEqual(check(db, expected_id="app-A")["status"], "FAIL")
        self.assertFalse(db.exists())

    def test_zero_byte_file_fails(self):
        db = self.dir / "empty.db"
        db.write_bytes(b"")
        self.assertEqual(check(db, expected_id="app-A")["status"], "FAIL")

    def test_corrupted_file_fails(self):
        db = self.dir / "corrupt.db"
        db.write_bytes(b"not a sqlite database" * 20)
        self.assertEqual(check(db, expected_id="app-A")["status"], "FAIL")

    def test_missing_identity_metadata_is_unknown_not_pass(self):
        db = make_db(self.dir / "nometa.db", with_identity=False)
        outcome = check(db, expected_id="app-A", min_revision=1)
        self.assertEqual(outcome["status"], "UNKNOWN")
        self.assertEqual(main([str(db), "--expected-id", "app-A"]), 2)

    def test_no_expected_identity_is_unknown(self):
        db = make_db(self.dir / "app.db")
        self.assertEqual(check(db)["status"], "UNKNOWN")

    def test_sha256_mismatch_detects_in_place_overwrite(self):
        db = make_db(self.dir / "app.db")
        outcome = check(db, expected_id="app-A", expected_sha256="0" * 64)
        self.assertEqual(outcome["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
