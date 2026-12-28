# Driver requirements

Owns supported driver types, per-type configuration fields, dump and restore mechanics, dump credentials, placement resolution, driver preflight rules, and per-driver checks. Configuration layers and canonical example live in [config.md](config.md); restore flow orchestration and mapping in [restore.md](restore.md); failure and lease semantics in [safety.md](safety.md); run-record and snapshot metadata in [storage.md](storage.md); drill orchestration in [drills.md](drills.md).

### DRV-001 — Support only explicit driver types
**EARS:** The fudge driver registry shall support only the `postgres`, `mysql`, `sqlite`, `volume`, and `path` component types and shall not accept arbitrary script or hook drivers.
**Verify:** unit
**Stories:** US-001, US-004
**Decision:** ADR-0007

### DRV-002 — Configure postgres and mysql drivers
**EARS:** A `postgres` or `mysql` driver entry shall declare `service` and a `database`, or resolve the database from the container environment at backup and record it in the run record, with a single database per driver. For `postgres`, `mysql`, and `sqlite` drivers the resolved image (explicit driver `image` or the compose service image, per CFG-008) shall be non-empty and valid, validated after compose image population before any quiesce or mutation.
**Verify:** unit
**Stories:** US-001, US-004
**Decision:** ADR-0007

### DRV-003 — Configure volume drivers
**EARS:** A `volume` driver entry shall declare `service` and `volume` naming the compose volume.
**Verify:** unit
**Stories:** US-001, US-004
**Decision:** ADR-0007

### DRV-004 — Configure path drivers
**EARS:** A `path` driver entry shall declare `service` and an absolute host `path`, and may declare optional `owner` (`<uid>:<gid>`) and `mode` (octal permission bits, for example `0770`); these optional fields shall be validated for path drivers, rejected for other driver types, and surfaced in the read-only `fudgectl recover --plan --json` path directory entries so IaC wrappers can create host directories with the declared ownership and mode. When `owner` or `mode` is declared, backup preflight and dump shall compare the live path root owner/mode to the declared values and fail closed on mismatch, and restore shall verify the restored root metadata against the manifest and declared values.
**Verify:** unit
**Stories:** US-001, US-004
**Decision:** ADR-0007

### DRV-005 — Resolve volume mountpoints dynamically
**EARS:** The volume driver shall resolve the actual Docker volume from the running container's mounts via Docker inspect and compare it to the declared logical volume, failing closed on mismatch or ambiguity; it shall resolve the mountpoint through `docker volume inspect` and shall not hardcode `/var/lib/docker/volumes/...`.
**Verify:** unit, contract
**Stories:** US-004
**Decision:** ADR-0007

### DRV-006 — Resolve placement and container at run time
**EARS:** When a driver runs, fudge shall resolve through the uncloud API and Docker that the service is on the assigned machine, capture the ID of the non-hook service container, exclude hook containers from resolution and replica counts, and fail closed on placement drift or ambiguous containers. Database dumps and database restores shall require exactly one running non-hook replica on the assigned host (or exactly one running non-hook container matching an explicit `primary` name). Volume and path backup or restore inspection may resolve a non-hook container stopped by the same quiesce operation (or a running container before quiesce), but shall fail closed on multiple ambiguous non-hook containers; a service with one running and one stopped non-hook container is rejected unless an explicit `primary` selects exactly one.
**Verify:** unit, contract
**Stories:** US-004, US-016
**Decision:** ADR-0025, ADR-0027

### DRV-007 — Preflight volume mounts against quiesce
**EARS:** The volume driver preflight shall require every non-hook service container mounting the volume to belong to a service in the quiesce array or be stopped, and shall re-check this after quiesce stop.
**Verify:** unit, contract
**Stories:** US-004, US-007
**Decision:** ADR-0008

### DRV-008 — Preflight path writer against quiesce
**EARS:** The path driver preflight shall require the writer service to be in the quiesce array and shall fail closed when any running Uncloud service on the driver host bind-mounts the target path or any ancestor or descendant path unless that service is also in the quiesce array; after quiesce stop, no service bind-mounting an overlapping path may remain running.
**Verify:** unit
**Stories:** US-004, US-007
**Decision:** ADR-0008

### DRV-009 — Dump postgres inside the service container
**EARS:** The postgres driver shall run `pg_dump -Fc` inside the running service container, streaming stdout to restic stdin without buffering the full dump in memory, and pass `PGPASSWORD` via the container process environment, never argv or host environment.
**Verify:** contract
**Stories:** US-004
**Decision:** ADR-0007, ADR-0026

### DRV-010 — Apply explicit postgres role policy
**EARS:** The postgres driver shall follow the configured `globals` policy: `iac` (default; roles are managed by IaC or container env and no globals are captured or applied) or `tar` (the component snapshot is a tar stream containing `db.dump` and `globals.sql` from `pg_dumpall --globals-only`). For `tar`, backup validation and restore/offline drill shall require exactly one `db.dump` entry and at most one `globals.sql` entry (rejecting duplicate tar entries), hash the single `db.dump` entry that restore will use and record `globals_sha256` over the exact `globals.sql` bytes (including the hash of an empty file) in the signed manifest, and extract it for `pg_restore --list`. Restore and offline drill shall verify `globals_sha256` before applying globals and shall reject `globals.sql` containing psql meta-commands except a paired `\restrict`/`\unrestrict` marker pair (which is stripped with comments before idempotent application). Restore and offline drill shall apply captured globals only when the recorded policy is `tar`; for `iac` they shall skip globals restore. Applying captured globals shall be idempotent: skip `CREATE ROLE`/`CREATE USER` and `ALTER ROLE`/`ALTER USER` statements for roles that already exist (including quoted identifiers), apply grants and other non-duplicate statements, and fail on any other error.
**Verify:** unit, contract
**Stories:** US-004
**Decision:** ADR-0007

### DRV-011 — Dump mysql with consistent flags
**EARS:** The mysql driver shall run `mysqldump --single-transaction --routines --triggers --events` inside the running service container with engine-aware flags such as `--set-gtid-purged=OFF` on MySQL 8.x and 9.x, stream stdout to restic stdin without buffering the full dump in memory, capture charset and collation (rejecting values outside `^[A-Za-z0-9_]+$`), pass credentials via the container process environment, and document the InnoDB-only consistency caveat. The driver shall acquire `FLUSH TABLES WITH READ LOCK` together with a DDL-blocking backup lock (`LOCK INSTANCE FOR BACKUP` on MySQL 8/9; `BACKUP STAGE START` and `BLOCK_DDL` on a dedicated session on MariaDB 10.4+) when supported. For engines with a DDL-blocking backup lock, it shall release FTWRL as soon as the dump stream reaches table/object output and establishes its consistent snapshot, capture the signed row-count manifest after the dump without FTWRL while still holding the DDL-blocking lock, and release that lock only after manifest capture; engines without a DDL-blocking backup lock keep FTWRL through the dump and manifest capture. DML writes resume after FTWRL release while DDL remains blocked so schema/object metadata, the manifest, and `mysqldump` output describe the same consistent point in time. A failure to acquire or release either lock, or to capture the manifest, fails the dump and forgets any created snapshot.
**Verify:** unit, contract
**Stories:** US-004
**Decision:** ADR-0007

### DRV-012 — Dump volume mountpoint with restic
**EARS:** The volume driver shall back up the resolved volume mountpoint with restic.
**Verify:** contract
**Stories:** US-004
**Decision:** ADR-0024

### DRV-013 — Dump path with restic
**EARS:** The path driver shall back up the declared absolute path with restic.
**Verify:** contract
**Stories:** US-004
**Decision:** ADR-0024

### DRV-014 — Use container environment for dump credentials
**EARS:** Database drivers shall authenticate inside the running service container using the container environment, store no database credentials on the host, and pass no passwords in argv or host environment; database passwords shall be expanded from the container environment inside the container process or provided on stdin.
**Verify:** unit, contract
**Stories:** US-004, US-019
**Decision:** ADR-0022

### DRV-015 — Restore postgres into a temp database before swap
**EARS:** The postgres driver shall restore into a temporary database created from `TEMPLATE template0` with the recorded database encoding, `LC_COLLATE`, `LC_CTYPE`, locale provider/locale, owner, database ACLs, and `pg_db_role_setting` GUCs (querying the live target database before swap when a legacy record lacks recorded metadata), with `pg_restore --single-transaction --exit-on-error` streaming from restic dump output (for `tar` policy, streaming the validated single `db.dump` entry from the extracted tar), check server major version compatibility against recorded metadata (unless `--allow-major-version-upgrade` is supplied, which permits a differing parseable major version while still failing closed when either version cannot be determined), verify the restored data against the run-record manifest and dump stream hash, and only then swap. The deterministic safety database location is persisted write-ahead; the safety database is created by rename-aside during the swap, verified immediately after the swap, and retained through all checks and on failure per RST-009. Before swap, the driver shall set `ALLOW_CONNECTIONS false` on the live database, terminate remaining backends, and rename; rollback shall disable connections on the safety database, terminate backends, rename back, and restore `ALLOW_CONNECTIONS true`. When the recorded `globals` policy is `tar`, it shall apply captured globals idempotently per DRV-010 before `pg_restore` and mark the restore mutated before applying globals; when the recorded policy is `iac`, it shall skip globals restore. Postgres SQL identifiers shall be quoted with doubled embedded quotes and literals escaped safely everywhere.
**Verify:** unit, contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021, ADR-0020, ADR-0026

### DRV-016 — Restore mysql into a temp database with safety copy
**EARS:** The mysql driver shall restore into a temporary database using the recorded engine, database, charset, and collation, streaming from restic dump output, check server major version compatibility against recorded metadata with the same `--allow-major-version-upgrade` override as DRV-015, check both ends of the pipeline and dump stream hash, verify the restored data and views/routines/triggers/events against the manifest, then swap base tables in a single atomic multi-table `RENAME TABLE` statement and copy views/routines/events/triggers with an explicit rollback path from the safety database; any failure after the first live change is post-mutation, retains the safety database, reports the mutated component, and fails closed. The deterministic safety database location is persisted write-ahead, the safety copy is created and verified during the swap, excluding the internal `_fudge_safety_objects` metadata table from the moved-table count, and it is retained through all checks and on failure, recording its location in the result and state; the temp database is removed after swap success or retained scratch cleanup per SAF-017. All MySQL identifier quoting shall use backticks with doubled embedded backticks; all MySQL string literals shall escape backslash and single quote; charset and collation shall match `^[A-Za-z0-9_]+$`.
**Verify:** unit, contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021

### DRV-017 — Restore volume into staging before swap
**EARS:** The volume driver shall restore into a unique operation-ID staging directory on the same filesystem as the target (verified by filesystem device ID during preflight), created atomically as a new directory under the target parent without following symlinks, and fail closed if an unexplained staging or safety path already exists, including a symlink, non-directory, or path that escapes the target parent. It shall verify the staged tree against the run-record manifest, resolve restored snapshot source paths with containment checks under the staging directory without following symlinks, and then swap into the volume mountpoint by rename-aside, clearing the live `_data` only after the staged restore is verified; the safety copy is created by that rename, verified by inode identity against the pre-swap target immediately after the swap without re-hashing the old tree, and retained on failure. Post-swap verification shall hash the restored live tree only once. It shall re-verify staging containment and target device identity immediately before the live rename, where the mutation boundary is recorded.
**Verify:** unit, contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021

### DRV-018 — Restore path into staging before swap
**EARS:** The path driver shall restore into a unique operation-ID staging directory on the same filesystem as the target (verified by filesystem device ID during preflight), created atomically as a new directory under the target parent without following symlinks, and fail closed if an unexplained staging or safety path already exists, including a symlink, non-directory, or path that escapes the target parent. It shall verify the staged tree against the run-record manifest, resolve restored snapshot source paths with containment checks under the staging directory without following symlinks, and then swap or rename into place by rename-aside while preserving ownership and permissions; the safety copy is created by that rename, verified by inode identity against the pre-swap target immediately after the swap without re-hashing the old tree, and retained on failure. Post-swap verification shall hash the restored live tree only once. It shall re-verify staging containment and target device identity immediately before the live rename, where the mutation boundary is recorded.
**Verify:** unit, contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021

### DRV-019 — Run per-driver verification checks
**EARS:** After restore and during drills, each driver shall verify the restored target against the run-record verification manifest using the shared manifest rules in STO-006 and fail closed on any mismatch: postgres/mysql shall require a valid manifest (accepting legacy version-1 and version-2 key encodings with legacy object-selection semantics and current version-3 key encodings; current postgres manifests exclude extension-owned objects via `pg_depend.deptype = 'e'` and include partitioned parent tables with `relkind IN ('r','p')` while excluding temporary and toast tables; current mysql manifests capture and replay `sql_mode`, `character_set_client`, `collation_connection`, and event `time_zone`, and verify restored views with `SELECT 1 FROM <view> LIMIT 0` after staging cleanup), assert every listed schema-qualified table exists with exact row count, compare the listed objects including views, routines, triggers, postgres materialized views, postgres extensions, and mysql events (including zero-table, view/routine-only databases with at least one object), and run `SELECT 1` against the restored database, batching manifest row-count `UNION ALL` queries in bounded chunks inside the same snapshot transaction; sqlite shall require a valid version-2 manifest with quoted `"main"."table"` keys and view/trigger objects, run `PRAGMA integrity_check` returning `ok`, assert every listed table exists with exact row count, compare the listed view/trigger objects, and run `SELECT 1`; volume/path shall recompute file count, total bytes, and tree hash over sorted relative paths and contents (including directory entries) and require exact equality, accepting a directory-only tree with `empty=false`, `file_count=0`, `total_bytes=0`; current version-5 tree manifests include root directory metadata (mode including special setuid/setgid/sticky bits `0o7777`, uid, and gid) in addition to all version-4 entries and require exact equality, while legacy version-2, version-3, and version-4 tree manifests remain accepted for historical records (version-3 compares `0o777` permission bits); the root entry does not change `file_count`, `total_bytes`, or `empty` semantics. A component backed up as explicitly empty (`empty=true`) must restore as empty; symlinked volume/path roots are rejected; missing manifests, zero results without `empty=true`, and mismatches fail closed.
**Verify:** unit, contract
**Stories:** US-007, US-010, US-013
**Decision:** ADR-0020, ADR-0030

### DRV-020 — Reuse driver restore logic in offline drills
**EARS:** The offline drill shall use the same driver restore logic into invocation-labeled throwaway database containers or scratch directories, using recorded engine, image, version, database, and (for mysql) charset and collation metadata from the signed run record; for postgres it shall create the throwaway database from `TEMPLATE template0` with the recorded encoding, `LC_COLLATE`, `LC_CTYPE`, locale provider/locale, owner, ACLs, and `pg_db_role_setting` GUCs (applying role settings only for roles that exist in the throwaway container), for sqlite it shall start a throwaway helper container from the pinned sqlite3 helper image, restore the snapshot to a deterministic temporary database path inside that container, and run the sqlite integrity, table/object manifest, and `SELECT 1` checks; it shall validate the recorded image reference (tags or digests; operators should pin digests where reproducible offline restores are required), not require an exact match to the current config driver image, assert throwaway image/engine version compatibility with the recorded version (major version match, else fail closed before restore), for postgres/mysql use the recorded database name and charset/collation (validated against `^[A-Za-z0-9_]+$`); for sqlite validate the recorded absolute database path per DRV-022 and restore to a deterministic temporary database path inside the throwaway container, apply captured globals idempotently per DRV-010 only when the recorded policy is `tar` (skipping globals for `iac`), preflight required postgres roles (owner, ACL grantees, and `pg_db_role_setting` roles) before mutation and fail closed when missing, reject duplicate tar entries per DRV-010, and enforce manifest checks per DRV-019; offline drills shall use the same snapshot-path fallback and restore-to-subdirectory behavior as live drills.
**Verify:** unit, contract
**Stories:** US-010
**Decision:** ADR-0023, ADR-0020

### DRV-021 — Fail validation or doctor on unsupported datastores or bind mounts
**EARS:** If a configured component uses an unsupported datastore or bind mount, then compose validation or doctor shall fail and exit nonzero.
**Verify:** contract
**Stories:** US-012
**Decision:** ADR-0007

### DRV-022 — Configure and dump sqlite
**EARS:** A `sqlite` driver entry shall declare `service`, an absolute container `path` to the SQLite database file (not `/`, clean, with no control characters or single quotes), and an `image` (configured or populated from the compose service image; validation requires a non-empty valid image for app-image compatibility checks), with optional `primary`, optional `volume` naming the logical compose volume containing the database path, optional `host_path` (absolute clean host directory mounted at the database parent directory when the database lives on a bind mount instead of a named volume), optional `helper_image` (valid non-empty image reference; defaults to a pinned sqlite3 helper image digest), and optional `owner`/`mode` for a freshly created database file; it shall reject `database`, `globals`, `data_dir`, both `volume` and `host_path` together, and unknown keys, and its service may be listed in `[quiesce].services` because the app container is stopped during backup/restore and the app image need not contain `sqlite3`. Compose validation shall exempt a named or anonymous volume mounted by that service at a non-root directory containing the configured database path from undeclared-storage rejection and warn when the SQLite volume holds non-database sibling files that are not covered by another driver. Backup shall run against a pinned helper container started from `helper_image` with the target volume (resolved via the service container or absent-service volume matching) or `host_path` mounted at the database parent directory, without requiring the app container to be running; it shall verify the configured database path exists as a regular non-symlink file whose parent directory exists (failing closed without creating a missing database), verify declared owner/mode when configured, run all `sqlite3` queries with `-cmd ".timeout 30000"` so checkpoint, `.backup`, integrity, safety-copy, and manifest queries wait out transient writers, run `PRAGMA wal_checkpoint(PASSIVE)` before `.backup` (failing closed on nonzero exit; a busy checkpoint result does not fail because `.backup` uses the online backup API), verify available space on the database directory's backing filesystem using the sum of the database, `-wal`, and `-journal` file sizes before creating the copy and fail closed when insufficient, create a self-contained copy inside the helper container in the same directory as the database with `sqlite3 -batch -cmd ".timeout 30000" <path> ".backup '<temp>'"`, verify `PRAGMA integrity_check` returns `ok` on the copy, capture `sqlite_version()` and a version-2 verification manifest of all non-`sqlite_%` tables (quoted `"main"."<table>"` row counts) and views/triggers from the copy, stream the copy to restic stdin as `db.sqlite` without buffering the full database in memory, record `db_engine=sqlite`, `db_version`, `image`, `database` equal to the configured path, `uncompressed_bytes` equal to the copy size, and stream SHA-256, remove the copy and helper container on all paths, and preserve target file ownership/mode; failures forget any partial snapshot. When `dump_parse` is enabled, post-backup validation shall stream `/db.sqlite` back from restic through SHA-256 and verify it matches the recorded `StreamSHA256`, failing closed on missing or mismatched hashes or an empty stream. SQLite backups use the online `.backup` API (WAL sidecars are folded into the copy); the pinned helper image provides `sqlite3` so the app image need not.
**Verify:** unit, contract
**Stories:** US-001, US-004
**Decision:** ADR-0007, ADR-0020, ADR-0026

### DRV-023 — Restore and verify sqlite
**EARS:** SQLite restore and live-drill preflight shall run against a pinned helper container from `helper_image` mounting the target volume/host_path at the configured parent directory, without requiring the running app container or sqlite3 in the app image; they shall require matching configured app `image` when the app container exists, absolute target `path` whose parent directory exists inside the helper mount, a valid version-2 verification manifest, readable snapshot, sufficient disk space per RST-001 (including `-wal`/`-journal` target sizes), and source/target `sqlite3` major.minor version compatibility from the helper sqlite3 (patch differences allowed; differing parseable major.minor allowed only with the `--allow-major-version-upgrade` override per DRV-015, while unparseable versions fail closed). Restore/live-drill shall require the existing database to be a regular non-symlink file and fail closed when absent, while `recover` into a fresh empty volume may create the target database file when absent (skipping the safety copy because no prior data exists and creating it with declared `owner`/`mode` or root:root 0644). Restore shall stream `db.sqlite` into a deterministic temp file in the same directory inside the helper container, verify the stream SHA-256, `PRAGMA integrity_check`, and manifest table/object checks before mutation, record the deterministic safety location write-ahead when the target exists, create an online consistent safety copy of the live database with `sqlite3 -batch -cmd ".timeout 30000" <target> ".backup '<safety>'"` and verify its integrity before mutation, then update the live database in place with the SQLite online restore API via `sqlite3 -batch -cmd ".timeout 30000" <target> ".restore '<temp>'"` (never renaming database or WAL/journal/SHM files), preserve target ownership/mode, and verify the restored live database with `SELECT 1`, `PRAGMA integrity_check`, and that all manifest tables exist in `main.sqlite_master` (row counts/objects are proven on the staged copy before mutation and not reasserted live because a started service may write concurrently); any post-mutation failure shall retain the safety copy and report the component mutated, and successful checks remove the safety copy unless restore orchestration retains safety until all components verify. Offline drills restore into a throwaway helper container from `helper_image` to a deterministic temporary database path and run the full integrity, `SELECT 1`, and manifest table/object checks without concurrent writers; `fudgectl extract` writes `<to-dir>/db.sqlite` after verifying stream SHA-256.
**Verify:** unit, contract
**Stories:** US-007, US-008, US-009, US-010, US-013
**Decision:** ADR-0007, ADR-0020, ADR-0021, ADR-0026

