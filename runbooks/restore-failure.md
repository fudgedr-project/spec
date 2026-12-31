# Restore failure and safety-copy recovery runbook

Use when a restore, recover, or live-drill restore fails after mutating a target, when `fudgectl doctor` reports `stale quiesce state requires operator action`, or when `state/quiesce.json` has `mutated=true`. Fudgedr deliberately fails closed in this state: services are left stopped, there is no automatic cleanup for mutated stale state, and safety copies are retained for operator recovery (SAF-015, SAF-017, RST-008, RST-009, ADR-0021).

The doctor remediation for `quiesce-state` points here. Read this whole runbook before starting services or deleting state; do not start application services until the target data has been assessed.

## Parameters

Set these once in the operator shell before running any block below. Do not put secrets in this block; `fudgectl` resolves the operator `env.<env>.sh` (mode 0600) itself. S3 CLI blocks need the coordinator write credentials in `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`; export them from the operator secret manager for this shell only (never write them to files or shell history).

```sh
set -euo pipefail
umask 077
export CONFIG="fudge.toml"
export ENV="<env>"
export PROJECT="<project>"
export S3_ENDPOINT="https://<s3-endpoint>"
export S3_BUCKET="<bucket>"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
export STATE_KEY="${PROJECT}/${ENV}/state/quiesce.json"
# For a live drill, use the live control namespace instead:
# export STATE_KEY="${PROJECT}/${ENV}/live/<target-env>/state/quiesce.json"
```

## 1. Triage the failed operation

1. Confirm no operation is active and inspect the persisted state through the CLI:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" --json status \
     | jq '{lease: .data.lease, lease_expired: .data.lease_expired,
            quiesce_state: .data.quiesce_state,
            live_quiesce_state: .data.live_quiesce_state,
            pending_drill: .data.pending_drill}'
   fudgectl --config "$CONFIG" --env "$ENV" doctor
   ```
   If `lease` is non-null and `lease_expired` is false, an operation may still own the state: do not mutate targets or delete state; wait for the lease TTL (default 15m) or investigate the owner/run ID first. Never delete `locks/lease.json` manually.
2. Inspect `state/quiesce.json` directly from S3. The object is a signed envelope; `(.record // .)` handles both signed envelopes and legacy raw state:
   ```sh
   STATE_FILE="$(mktemp)"
   trap 'rm -f "$STATE_FILE"' EXIT
   aws --endpoint-url "$S3_ENDPOINT" s3api get-object \
     --bucket "$S3_BUCKET" --key "$STATE_KEY" "$STATE_FILE" >/dev/null
   jq '(.record // .) | {
     schema, project, env, run_id, operation, operation_id, target_context,
     phase, mutated, mutated_components, safety_resources, retained_safety,
     scratch_resources, lifecycle, error, owner, coordinator, timestamp
   }' "$STATE_FILE"
   ```
   Key fields:
   - `operation`: `restore`, `recover`, or `live_drill`; `run_id` and `operation_id` identify the failed operation and deterministic resource names.
   - `phase`/`mutated`/`mutated_components`: `mutated=true` means at least one target was changed and automatic cleanup is forbidden (SAF-017). `phase=mutating` or `failed` with `mutated=true` is the operator-action state. `mutated=false` with remaining `scratch_resources` is a pre-mutation cleanup failure that the next run can clean automatically (SAF-015/SAF-016); still verify services and scratch before clearing it.
   - `safety_resources`: safety copies recorded write-ahead or still pending; `retained_safety`: safety copies retained after failure. Both use the same resource formats below; inspect both lists.
   - `scratch_resources`: temporary staging databases/files/paths that may still exist.
   - `lifecycle`: for example `services_left_stopped` or `post_mutation_failure`; `error` contains the failure that stopped the operation.
3. Record the affected components/hosts and resolve concrete target details from current config (current config is restore destination authority, COORD-015):
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" config get drivers.<component>.type
   fudgectl --config "$CONFIG" --env "$ENV" config get drivers.<component>.host
   fudgectl --config "$CONFIG" --env "$ENV" config get drivers.<component>.path   # sqlite/volume path driver
   fudgectl --config "$CONFIG" --env "$ENV" config get drivers.<component>.database
   ```
   On the target host, list containers and state to map the state's `<container-id>` and service names:
   ```sh
   ssh "root@<host>" "docker ps -a --format '{{.ID}}\t{{.Names}}\t{{.Status}}\t{{.Labels}}'"
   ```
4. Decide per component before changing anything:
   - **Restored data is incomplete or inconsistent** (failed staging, failed swap, failed verification): recover that component from its retained safety copy using the matching section below.
   - **Restored data is complete and verified** (for example a later component or unrelated check failed): verify the target directly, keep its safety copy until verification and state removal are complete, then clear state.
   - **`recover` profile**: app services are intentionally left stopped; after data recovery, deploy/start the application through your IaC recovery phase (for example `recover.sh` phase 3 / `uc deploy`), not by starting arbitrary containers.

## 2. Per-driver safety-copy recovery

Run each block on the target host as root (`ssh root@<host>`) after confirming no active lease and while application/writer services are stopped. Resource names may be truncated to database identifier limits; always use the exact names from `safety_resources`/`retained_safety` in the state JSON rather than reconstructing them by hand. Keep the failed target as a `.fudge-failed-*` copy until the recovered data is verified; do not delete the safety copy until verification and state removal succeed.

### Postgres

State resource format: `db:postgres:<host>:<container-id>:<safety-db>`. A `globals = "tar"` restore may also retain a roles safety database `fudge_roles_<component>_<operation-id>` and a staging database `fudge_tmp_<component>_<operation-id>`. The safety database is the pre-restore live database renamed out of the way; the live database name currently holds the restored database.

```sh
CID="<container-id>"
DB="<target-db>"
SAFETY="<fudge_safety_db>"
PGUSER="<postgres-user>"            # POSTGRES_USER in the container; default postgres
TS="$(date -u +%Y%m%dT%H%M%SZ)"
FAILED="${DB}_fudge_failed_${TS}"

pg() {
  docker exec -i "$CID" sh -c 'PGPASSWORD="${POSTGRES_PASSWORD:-}" exec psql -X -v ON_ERROR_STOP=1 -U "$1" -d "$2"' _ "$PGUSER" "$1"
}

# Confirm both databases exist and inspect their sizes before swapping:
pg postgres <<SQL
SELECT datname, pg_size_pretty(pg_database_size(datname)) FROM pg_database
WHERE datname IN ('$DB', '$SAFETY')
ORDER BY datname;
SQL

# Stop app writers, terminate connections, preserve the failed target, and put the safety copy back:
pg postgres <<SQL
ALTER DATABASE "$DB" WITH ALLOW_CONNECTIONS false;
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
WHERE datname = '$DB' AND pid <> pg_backend_pid();
ALTER DATABASE "$DB" RENAME TO "$FAILED";
ALTER DATABASE "$SAFETY" RENAME TO "$DB";
ALTER DATABASE "$DB" WITH ALLOW_CONNECTIONS true;
SQL
```
If `ALTER DATABASE ... RENAME` reports active sessions, repeat the terminate/wait step until sessions are gone, then rerun the rename block (use a fresh `$FAILED` suffix if it was partially created). If `$DB` is absent because the swap failed after moving the live database to safety, skip the disable/terminate/rename-live step and run only `ALTER DATABASE "$SAFETY" RENAME TO "$DB"; ALTER DATABASE "$DB" WITH ALLOW_CONNECTIONS true;`.

If a roles safety database is listed (`fudge_roles_...`), verify its chunked `fudge_globals_dump(seq, content, sha256)` table and compare it with current cluster globals before replaying missing/changed role definitions:

```sh
ROLES_SAFETY="<fudge_roles_db_or_empty>"
if [ -n "$ROLES_SAFETY" ]; then
  GLOBALS_SQL="$(mktemp /root/fudge-globals-rollback.XXXXXX.sql)"
  CURRENT_GLOBALS="$(mktemp /root/fudge-globals-current.XXXXXX.sql)"
  trap 'rm -f "$GLOBALS_SQL" "$CURRENT_GLOBALS"' EXIT
  docker exec -i "$CID" sh -c 'PGPASSWORD="${POSTGRES_PASSWORD:-}" exec psql -X -At -U "$1" -d "$2" -F "|" -c "SELECT seq, sha256, content FROM fudge_globals_dump ORDER BY seq"' _ "$PGUSER" "$ROLES_SAFETY" \
    | while IFS='|' read -r seq want content; do
        got="$(printf '%s' "$content" | base64 -d | sha256sum | awk '{print $1}')"
        [ "$got" = "$want" ] || { echo "globals chunk $seq checksum mismatch" >&2; exit 1; }
        printf '%s' "$content" | base64 -d >> "$GLOBALS_SQL"
      done
  docker exec "$CID" sh -c 'PGPASSWORD="${POSTGRES_PASSWORD:-}" exec pg_dumpall --globals-only -U "$1"' _ "$PGUSER" > "$CURRENT_GLOBALS"
  diff -u "$CURRENT_GLOBALS" "$GLOBALS_SQL" || true
  # Review the diff, then replay missing/changed role/tablespace statements against the postgres database:
  # docker exec -i "$CID" sh -c 'PGPASSWORD="${POSTGRES_PASSWORD:-}" exec psql -X -v ON_ERROR_STOP=0 -U "$1" -d postgres' _ "$PGUSER" < "$GLOBALS_SQL"
fi
```

After recovery, verify the database (for example `psql -l`, `\dt`, app-critical table counts, and `SELECT 1` in `$DB`). Drop the staging `fudge_tmp_...` database and, once verified, the roles safety and `$FAILED` databases only after recording/retaining what policy requires.

### MySQL

State resource format: `db:mysql:<host>:<container-id>:<safety-db>`. The safety database holds the pre-restore base tables plus the `_fudge_safety_objects` metadata table. That table stores old target and staged temp views/routines/events/triggers as SQL with their recorded `sql_mode`, `character_set_client`, `collation_connection`, and `time_zone` (`source='target'` are the old live objects; `source='temp'` are the staged restore objects). The live database currently holds the restored tables and objects.

```sh
CID="<container-id>"
DB="<target-db>"
SAFETY="<fudge_safety_db>"
TEMP="<fudge_tmp_db_or_empty>"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
FAILED="${DB}_fudge_failed_${TS}"

mysql_exec() {
  docker exec -i "$CID" sh -c 'MYSQL_PWD="${MYSQL_ROOT_PASSWORD:-${MARIADB_ROOT_PASSWORD:-}}" exec mysql -u root --default-character-set=utf8mb4 "$@"' _ "$@"
}

# Inspect safety metadata and base table count before changing anything:
mysql_exec -e "SELECT COUNT(*) AS base_tables FROM information_schema.tables WHERE table_schema='$SAFETY' AND table_type='BASE TABLE' AND table_name <> '_fudge_safety_objects';"
mysql_exec -e "SELECT source, ordinal, kind, name, sql_mode, character_set_client, collation_connection, time_zone FROM \`$SAFETY\`._fudge_safety_objects ORDER BY source, ordinal;"

# Stop app writers, terminate sessions against the target database:
for id in $(mysql_exec -N -e "SELECT id FROM information_schema.processlist WHERE db='$DB' AND id <> CONNECTION_ID()"); do
  mysql_exec -e "KILL $id;"
done

CHARSET="$(mysql_exec -N -e "SELECT default_character_set_name FROM information_schema.schemata WHERE schema_name='$DB'")"
COLLATION="$(mysql_exec -N -e "SELECT default_collation_name FROM information_schema.schemata WHERE schema_name='$DB'")"
mysql_exec -e "CREATE DATABASE \`$FAILED\` CHARACTER SET $CHARSET COLLATE $COLLATION"

# Preserve the restored target tables in the failed database:
RENAME_CLAUSES="$(mysql_exec -N -e "SELECT CONCAT('\`', table_name, '\` TO \`$FAILED\`.\`', table_name, '\`') FROM information_schema.tables WHERE table_schema='$DB' AND table_type='BASE TABLE' ORDER BY table_name")"
if [ -n "$RENAME_CLAUSES" ]; then
  { echo "SET SESSION FOREIGN_KEY_CHECKS=0; RENAME TABLE"; echo "$RENAME_CLAUSES" | paste -sd, -; echo "; SET SESSION FOREIGN_KEY_CHECKS=1;"; } | mysql_exec
fi

# Recreate an empty target database and move the old tables back from the safety database:
mysql_exec -e "DROP DATABASE \`$DB\`; CREATE DATABASE \`$DB\` CHARACTER SET $CHARSET COLLATE $COLLATION"
SAFETY_CLAUSES="$(mysql_exec -N -e "SELECT CONCAT('\`$SAFETY\`.\`', table_name, '\` TO \`$DB\`.\`', table_name, '\`') FROM information_schema.tables WHERE table_schema='$SAFETY' AND table_type='BASE TABLE' AND table_name <> '_fudge_safety_objects' ORDER BY table_name")"
if [ -n "$SAFETY_CLAUSES" ]; then
  { echo "SET SESSION FOREIGN_KEY_CHECKS=0; RENAME TABLE"; echo "$SAFETY_CLAUSES" | paste -sd, -; echo "; SET SESSION FOREIGN_KEY_CHECKS=1;"; } | mysql_exec
fi

# Recreate old target views/routines/events/triggers with their recorded session settings:
OBJECTS_SQL="$(mktemp /root/mysql-objects-rollback.XXXXXX.sql)"
trap 'rm -f "$OBJECTS_SQL"' EXIT
mysql_exec -N --raw -e "SELECT CONCAT(
  'SET SESSION sql_mode=', QUOTE(sql_mode), ';\n',
  'SET SESSION time_zone=', QUOTE(time_zone), ';\n',
  'SET NAMES ', QUOTE(character_set_client), ' COLLATE ', QUOTE(collation_connection), ';\n',
  'DELIMITER //\n', CONVERT(sql USING utf8mb4), '//\nDELIMITER ;\n')
  FROM \`$SAFETY\`._fudge_safety_objects WHERE source='target' ORDER BY ordinal" > "$OBJECTS_SQL"
[ -s "$OBJECTS_SQL" ] && mysql_exec < "$OBJECTS_SQL"
```

Verify with `SHOW FULL TABLES FROM \`$DB\``, table row counts, and `SHOW CREATE VIEW/PROCEDURE` for the recovered objects. Drop `_fudge_safety_objects` only when the safety database is no longer needed; drop `$TEMP`, `$SAFETY`, and `$FAILED` only after verification and state removal. If `_fudge_safety_objects` is absent, the restore failed before metadata was persisted: recover base tables only and verify there are no old non-table objects to replay. If the safety database had no base tables, the target was empty before restore; verify the empty/created state rather than inventing tables. If the target database is absent because the swap failed after moving the live database to safety, take the charset/collation from `$SAFETY`, create `$DB`, and skip moving failed tables.

### SQLite

State resource format: `db:sqlite:<host>:<container-id>:<safety-name>`. The safety copy is a `.backup` file created in the same directory as the configured database path; the safety name is `fudge_safety_<component>_<operation-id>`.

1. Resolve the target path and host mount directory from current config and Docker:
   ```sh
   TARGET_PATH="$(fudgectl --config "$CONFIG" --env "$ENV" config get drivers.<component>.path)"
   HOST_DIR="$(fudgectl --config "$CONFIG" --env "$ENV" config get drivers.<component>.host_path)"   # if host_path is set
   # Otherwise resolve the declared volume's mountpoint on the host:
   # HOST_DIR="$(docker volume inspect --format '{{.Mountpoint}}' '<actual-volume-name>')"
   TARGET="${HOST_DIR}/$(basename "$TARGET_PATH")"
   SAFETY="${HOST_DIR}/<safety-name-from-state>"
   ```
2. Verify and swap on the target host as root while application services are stopped. Use host `sqlite3` if installed, otherwise the pinned sqlite helper image with a bind mount of `$HOST_DIR`:
   ```sh
   TS="$(date -u +%Y%m%dT%H%M%SZ)"
   sqlite_check() {
     if command -v sqlite3 >/dev/null 2>&1; then
       sqlite3 "$1" 'PRAGMA integrity_check;'
     else
       docker run --rm --mount type=bind,source="$(dirname "$1")",target=/data,readonly "<helper_image>" \
         sqlite3 "/data/$(basename "$1")" 'PRAGMA integrity_check;'
     fi
   }
   sqlite_check "$SAFETY"
   mv "$TARGET" "${TARGET}.fudge-failed-${TS}"
   mv "$SAFETY" "$TARGET"
   chown --reference="${TARGET}.fudge-failed-${TS}" "$TARGET"
   chmod --reference="${TARGET}.fudge-failed-${TS}" "$TARGET"
   rm -f "${TARGET}-wal" "${TARGET}-shm"
   sqlite_check "$TARGET"
   ```
   Removing stale `-wal`/`-shm` files is required: they belong to the failed database, not the safety copy. The safety copy has no sidecar files because `.backup` writes a consistent single file. If `$TARGET` is absent because the swap failed after moving the target to safety, skip the `mv "$TARGET" ...` step and move the safety copy directly into `$TARGET`, then verify ownership/mode from the driver config (`owner`/`mode`) or the failed copy if one exists.

### Volume or path

State resource format: the absolute safety path `<target>.fudge-safety-<operation-id>`, where `<target>` is the Docker volume mountpoint (for example `/var/lib/docker/volumes/<volume>/_data`) or the configured path. The swap is a same-parent rename, so the safety copy is the original target inode/contents and preserves ownership/mode.

```sh
TARGET="<mountpoint-or-configured-path>"
SAFETY="${TARGET}.fudge-safety-<operation-id>"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
test ! -L "$TARGET"
test ! -L "$SAFETY"
mv "$TARGET" "${TARGET}.fudge-failed-${TS}"
mv "$SAFETY" "$TARGET"
stat -c '%u:%g %a %n' "$TARGET"
# For a path driver, confirm owner/mode match drivers.<component>.owner/mode (or the app requirement).
# Verify the restored tree: file listing, expected config/data files, and app-level checks after start.
```
If the target did not exist before the restore (for example a fresh `recover` volume/path), there is no safety copy; verify the newly created target or remove it before retrying, and record that no prior data existed. If the target is absent because a swap failed after moving it to safety, skip the failed-target `mv` and move the safety copy directly into `$TARGET`. Always use the exact safety path from the state JSON; `safeIdentifier` may sanitize the operation ID.

## 3. Clean up leftover scratch resources

Only after safety recovery/verification decisions are made, remove the exact entries from `scratch_resources` (never wildcard-delete live data):

- `db:postgres:<host>:<container>:fudge_tmp_...`: drop the staging database (`DROP DATABASE IF EXISTS "<name>";`) after terminating its sessions.
- `db:mysql:<host>:<container>:fudge_tmp_...`: drop the staging database (`DROP DATABASE IF EXISTS \`<name>\`;`).
- `db:sqlite:<host>:<container>:fudge_tmp_...`: remove the exact `fudge_tmp_...` file from the target database directory (and its `-wal`/`-shm` sidecars if present).
- `path:<host>:/.../.fudge-staging-...`: verify the path is absolute, clean, under the expected target parent, not a symlink, and has the `.fudge-staging-` prefix, then remove it. Prefer the same no-follow safeguards used by fudgedr; never follow a symlink out of the parent.

For `mutated=false` pre-mutation cleanup failures, a next restore/backup run can clean these automatically (SAF-015); manually remove them only after confirming no active lease and that services are healthy.

## 4. Verify and restart services

1. Verify recovered data with driver-specific checks:
   - Postgres: `psql -l`, `\dt`, expected table row counts, and `SELECT 1` in the target database.
   - MySQL: `SHOW FULL TABLES`, expected table row counts, and `SHOW CREATE VIEW/PROCEDURE` for recovered objects.
   - SQLite: `PRAGMA integrity_check;` returns `ok` and expected table counts are present.
   - Volume/path: expected files/directories exist with correct ownership/mode; compare against the last known-good manifest/app expectations.
2. Start only the services that were stopped for the operation, as recorded in the state's `prior_running_services`/`services` and your incident notes. On each host:
   ```sh
   docker ps -aq --filter label=uncloud.service.name='<service>' --filter status=exited | xargs -r docker start
   ```
   For `recover`, do not start app services here; deploy/start them through the IaC recovery phase (for example `recover.sh` phase 3 / `uc deploy`) after the data phase is verified.
3. Confirm application health and that no container is stuck in a restart loop. Keep the `.fudge-failed-*` copies and any retained safety copies until this verification passes.

## 5. Safely delete `state/quiesce.json`

Fudgedr has no delete-state CLI; the operator removes the exact S3 object only after the state has been resolved. Require all of the following first:

- No active lease: `lease` is absent or `lease_expired=true`; no backup/restore/recover/prune/drill is running.
- Every `mutated_components` entry has been recovered from its safety copy or verified as restored; every `retained_safety`/`safety_resources` entry is accounted for and no longer needed (or is intentionally retained and recorded).
- Leftover scratch resources are removed; services are verified and started (or intentionally left stopped for `recover`).
- The state object still matches the incident (`run_id`, `operation_id`, `mutated=true` or the failed cleanup state) so you do not delete a newer operation's state.

```sh
# Re-check no active lease and capture the current state:
fudgectl --config "$CONFIG" --env "$ENV" --json status \
  | jq -e '(.data.lease == null) or (.data.lease_expired == true)' >/dev/null
STATE_FILE="$(mktemp)"
trap 'rm -f "$STATE_FILE"' EXIT
aws --endpoint-url "$S3_ENDPOINT" s3api get-object \
  --bucket "$S3_BUCKET" --key "$STATE_KEY" "$STATE_FILE" >/dev/null
jq '(.record // .) | {run_id, operation_id, operation, phase, mutated, mutated_components, retained_safety}' "$STATE_FILE"
# Confirm the printed run_id/operation_id match this incident, then delete only this key:
aws --endpoint-url "$S3_ENDPOINT" s3api delete-object \
  --bucket "$S3_BUCKET" --key "$STATE_KEY"
rm -f "$STATE_FILE"
trap - EXIT
```

Do not delete `locks/lease.json`, `state/prune.json`, `state/prune-intent.json`, `state/sync.json`, run records, drill markers, or the restic repository. For a live drill, the state key is the live control path `<project>/<env>/live/<target-env>/state/quiesce.json`; never delete production state to clear a live-drill failure or vice versa.

## 6. Final verification

```sh
fudgectl --config "$CONFIG" --env "$ENV" status
fudgectl --config "$CONFIG" --env "$ENV" doctor
fudgectl --config "$CONFIG" --env "$ENV" verify
```
`quiesce-state` must report `ok` (no stale state), and the lease check must show no active lease left by the failed operation. Once the application is healthy and the signing key is configured, run a fresh backup (`fudgectl --config "$CONFIG" --env "$ENV" backup run`) and an offline/live drill (`drill offline` / `drill live`) to re-establish a verified baseline. Retain or remove the `.fudge-failed-*` copies according to your incident policy only after the new baseline succeeds.
