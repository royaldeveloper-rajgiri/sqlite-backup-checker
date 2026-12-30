# sqlite-backup-checker

A small, dependency-free, fail-closed checker for a restored SQLite database. It is meant to run before a restored generation is trusted or a service starts against it.

It opens the database read-only and checks:

- the file exists and is not zero bytes;
- `PRAGMA integrity_check` returns `ok`;
- `PRAGMA foreign_key_check` finds no violations;
- optional expected `application_id` and `user_version`;
- an identity and revision recorded in a small table (by default `_db_identity(id, revision)`), compared with expected values kept **outside** the data directory;
- an optional expected SHA-256, which can reveal an in-place overwrite that preserves the inode.

## Fail-closed result

| Status | Meaning | Exit code |
|---|---|---|
| `PASS` | Every requested check passed | 0 |
| `FAIL` | Missing, empty, corrupt, wrong or older database | 1 |
| `UNKNOWN` | Identity metadata or expected values are unavailable, so the right database cannot be confirmed | 2 |

Only `PASS` should allow a restored generation to become current. `FAIL` and `UNKNOWN` should both leave the last known-good generation in place.

## Example

Create the identity table once in your application database:

```sql
CREATE TABLE _db_identity (id TEXT, revision INTEGER);
INSERT INTO _db_identity VALUES ('my-app-instance-1', 1);
```

Update `revision` whenever a newer state must not be rolled back silently. Keep the expected identity and minimum accepted revision outside the backup/data directory.

```sh
python3 sqlite_backup_checker.py /path/to/restored/app.db \
  --expected-id my-app-instance-1 \
  --min-revision 2 \
  --application-id 12345 \
  --user-version 3
```

Add `--json` for machine-readable output. Table and column names can be changed with `--identity-table`, `--id-column` and `--revision-column`.

## Tests

Tests use synthetic databases only:

```sh
python3 -m unittest -v
```

They cover the correct database, a wrong database with the same schema, an older valid backup, a missing file, a zero-byte file, a corrupted file, missing identity metadata (`UNKNOWN`), no expected identity (`UNKNOWN`), and a SHA-256 mismatch.

## Limits

This tool detects a wrong, older or damaged file before it is trusted. It cannot by itself prevent replacement by a process that already has write permission, and a check-then-write sequence still has a small time-of-check/time-of-use window. Use it alongside restrictive directory permissions, separate backup/restore identities, generation directories with an atomic switch, and tested recovery.

## Licence

MIT. See [LICENSE](LICENSE).
