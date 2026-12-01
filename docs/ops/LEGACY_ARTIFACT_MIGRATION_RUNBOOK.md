# Runbook: legacy Author Commons artifact migration (#670)

**Purpose:** repair published artifacts that were written under the old folder layout, where
distinct book ids could share one file. See `backend/src/library/artifact_migration.py` and
`scripts/migrate_legacy_artifact_paths.py`.

**Who runs it:** the operator with production shell and database access (on the VPS).
**Not** run from a laptop or CI. Never run `--apply` without completing steps 1–4.

## Status: prod done (2026-12-01)

Prod dry run on backend `26680f98` (alembic 0046): `unique_legacy` 30, `move` 0, `lost` 0,
`missing` 0, `already_new` 0, `unknown_layout` 0. Nothing to apply, so no `--apply` and no author
notices. Recorded on #670. The steps below stay for any future run on a different store.

**The script is not in the prod image** (`scripts/` is not copied in). Run it over stdin:

```bash
ssh ketz1 'docker exec -i mentible-api python -' < scripts/migrate_legacy_artifact_paths.py
```

This runs the default dry run. For `--apply`, add the flag after `-` (only after the checks in steps 1–4):

```bash
ssh ketz1 'docker exec -i mentible-api python - --apply' < scripts/migrate_legacy_artifact_paths.py
```

---

## 0. What the run can do

| Decision | Meaning | Effect with `--apply` |
|---|---|---|
| `move` | The file on disk matches this row's hash, so this row owns it | Copy to the new path, repoint the row |
| `lost` | Another book overwrote the file; this row's content is gone | **Delete the row.** Downloads 404 until the author republishes |
| `missing` | The file is gone | **Delete the row.** Same effect as `lost` |
| `already_new` / `unique_legacy` | Nothing to do | None |
| `unknown_layout` | Path is neither layout | None (report only) |

`lost` and `missing` rows are the ones that matter for authors. Every such book must be listed
and its author told before the run is considered finished.

---

## 1. Stop writers

No publish or export job may run during the migration.

- Confirm no export/publish job is in progress (job status keys in Redis, or the worker queue).
- Pause new publishes: scale the export worker to zero, or put the publish route behind a
  maintenance flag, for the duration of the run.

## 2. Back up the artifact store

```bash
ARTIFACT_DIR=/path/to/artifact/store          # the ARTIFACT_STORE_DIR the API uses
sudo cp -a "$ARTIFACT_DIR" "$ARTIFACT_DIR.bak-$(date +%F-%H%M)"
du -sh "$ARTIFACT_DIR.bak-"*                  # confirm the copy is complete and the size is plausible
```

Also take a database backup (`pg_dump` of `published_artifact` and `author_commons_entry` is
enough, but a full dump is safer).

## 3. Dry run (changes nothing)

From the repo root, with the **same environment as the API** (`BYOK_MASTER_KEY`,
`SYSTEM_OWNER_SECRET`, etc.) plus the database and store locations:

```bash
DATABASE_URL="$PROD_DSN" ARTIFACT_STORE_DIR="$ARTIFACT_DIR" \
  python scripts/migrate_legacy_artifact_paths.py > migration-dryrun-$(date +%F).txt
cat migration-dryrun-$(date +%F).txt
```

The output starts with counts per action, then one line per row that needs action:

```
move     book=<id> fmt=epub path=<legacy path>
lost     book=<id> fmt=pdf  path=<legacy path>
missing  book=<id> fmt=epub path=<legacy path>
```

Save the file. It is the list of authors to notify.

## 4. Decide before applying

- Count the `lost` and `missing` lines. If the number is large or surprising, stop and investigate
  before going further.
- For each `lost` / `missing` book, decide with the owner whether to notify the author (recommended)
  and what to say. Draft the message: the book's file was damaged by a bug in an earlier version;
  the author should publish it again.
- Confirm the backup from step 2 exists.

## 5. Apply

Only after steps 1–4:

```bash
DATABASE_URL="$PROD_DSN" ARTIFACT_STORE_DIR="$ARTIFACT_DIR" \
  python scripts/migrate_legacy_artifact_paths.py --apply | tee migration-apply-$(date +%F).txt
```

The last line reports `moved`, `removed_rows`, and `deleted_files`.

## 6. Verify

Run the dry run again. Expected result:

- no `move`, `lost`, or `missing` lines;
- `unique_legacy` rows may remain (these are safe where they are);
- `already_new` count equals the number of published artifacts that were moved plus the ones
  already on the new layout.

Spot-check two moved books in the app: open the listing, download each format, and confirm the
file opens and is the right book.

## 7. Resume

- Re-enable publishing (step 1).
- Send the notices from step 4.
- Record the run in the #670 issue: date, counts from the dry run and the apply, the number of
  authors notified.

## 8. Rollback

- The row changes are in one transaction per moved file. To roll back the database, restore the
  `pg_dump` from step 2.
- To restore the files, replace the artifact store with the backup from step 2
  (`sudo rsync -a --delete "$ARTIFACT_DIR.bak-<stamp>/" "$ARTIFACT_DIR/"`) only after the database is
  restored, so the rows and files match.

## Known limits

- `unique_legacy` rows are not migrated. They keep the old folder name, which is safe because no
  other book shares it.
- A `lost` row leaves the Commons listing showing the format until the author republishes. The
  listing's download is what returns 404.
- The planner trusts the stored `content_hash`. A row whose hash was never recorded cannot be
  matched, and falls through to `lost`. Check the dry run for unexpected `lost` rows.
