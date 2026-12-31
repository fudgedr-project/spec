# Signing key loss runbook

Use when the coordinator/operator Ed25519 signing private key is lost, compromised, or must be rotated.

`fudgectl` never reads a signing key from a file path on the coordinator or operator workstation. The operator stores the base64 private key in `FUDGE_SIGNING_PRIVATE_KEY` in the operator-local `env.<env>.sh` (mode `0600`), and `fudgectl sync` validates it against `[signing].public_key` before rendering it into the coordinator host's `fudge.env`. Drill and live-target hosts receive only `FUDGE_SIGNING_PUBLIC_KEY`; peers receive neither.

## Parameters

Set these once in the operator shell before running any block below. Do not put secrets in this block; `fudgectl` resolves the operator `env.<env>.sh` (mode 0600) itself.

```sh
set -euo pipefail
umask 077
export CONFIG="fudge.toml"
export ENV="<env>"
export LIVE_ENV="<live-env>"              # leave empty when no live-target env exists
export PROJECT="<project>"
export S3_ENDPOINT="https://<s3-endpoint>"
export S3_BUCKET="<bucket>"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
export ESCROW_DIR="/media/offline-escrow" # offline encrypted media; never cluster, S3, or git
```

## Lost, compromised, and rotated key states

The trust placement differs by state. Do not blur them:

| State | `[signing].trusted_public_keys` | `[signing].historical_public_keys` | Meaning |
|---|---|---|---|
| Normal rotation overlap | Prior key stays during overlap | — | Both keys may verify; only the new primary writes. |
| **Lost private key** | **Remove the lost key; it must never stay here** | Add `<lost-public-key>@<revoked_at>` when historical records must remain verifiable | Nobody holds the lost private key, so it must not be trusted for new writes. Historical verification accepts only records timestamped at or before `revoked_at`. |
| **Compromised private key** | **Remove immediately** | Add `<compromised-public-key>@<revoked_at>` only if historical restorability is required | An attacker may hold the key; never trust it for new writes and treat records/markers signed after `revoked_at` as untrusted. |
| Retired after overlap | Removed | Add with `revoked_at` when historical records must remain verifiable | Normal end of a rotation overlap window. |

`trusted_public_keys` accepts new writes signed by those keys; a lost or compromised key must never remain there. `historical_public_keys` is verification-only and rejects records timestamped after `revoked_at`.

## Normal rotation with overlap

Use only when the old private key is still under operator control and no compromise is suspected. For a lost key, go directly to [Lost private key](#lost-private-key) and move the old public key directly to `historical_public_keys`; never place a lost key in `trusted_public_keys`.

1. Generate a new key pair in a temporary directory with mode `0700`; keep the private key file at mode `0600`:
   ```sh
   KEY_DIR="$(mktemp -d "${HOME}/.config/fudgedr/fudge-signing.XXXXXX")"
   trap 'rm -rf "$KEY_DIR"' EXIT
   chmod 700 "$KEY_DIR"
   KEY_FILE="$KEY_DIR/key"
   fudgectl keygen --out "$KEY_FILE"
   ```
   The command prints `public_key`; the private key is written only to `$KEY_FILE`.
2. Update `[signing]` in `fudge.toml` (or the environment overlay that owns it):
   ```toml
   [signing]
   public_key = "<new-public-key>"
   trusted_public_keys = ["<old-public-key>"]
   ```
   If a live-target env overlay pins `[signing].public_key` (for example `fudge.staging.toml`), update it to the same new public key so production/live-target parity holds (DRL-013).
3. Set `FUDGE_SIGNING_PRIVATE_KEY` in the operator-local `env.<env>.sh` to the base64 seed from `$KEY_FILE` (keeping mode `0600`). Do not place the private key in `env.<live-env>.sh`; live-target hosts receive only the public key. Keep `$KEY_FILE` until sync and verification succeed:
   ```sh
   KEY_SEED="$(tr -d '\n' < "$KEY_FILE")"
   # Edit env.<env>.sh (mode 0600) and set:
   # FUDGE_SIGNING_PRIVATE_KEY="<base64-seed>"
   unset KEY_SEED
   ```
4. Sync both the production environment and any live-target environment so the coordinator receives the new private key and the live-target host receives the new public key:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" sync
   fudgectl --config "$CONFIG" --env "$LIVE_ENV" sync
   ```
   Production sync validates that the live-target config pins the same `[signing].public_key`; if a live-target overlay exists, sync it after updating that overlay.
5. Verify with `fudgectl --config "$CONFIG" --env "$ENV" doctor`, `verify`, and a fresh backup/drill. During the overlap window, records signed by either the primary or any trusted key verify. Remove the temporary private-key directory only after sync and verification succeed:
   ```sh
   rm -rf "$KEY_DIR"
   trap - EXIT
   ```
6. End the overlap when convenient: remove the retired public key from `[signing].trusted_public_keys`, move it to `[signing].historical_public_keys` as `<base64-public-key>@<RFC3339 revoked_at>` if historical records must remain verifiable, and sync production and any live-target environment. Run `doctor` and `verify`; post-revocation records signed by the historical key fail closed.

## Lost private key

A lost key is not a normal overlap. The old private key is gone, so the old public key must leave `trusted_public_keys` immediately and go directly to `historical_public_keys` (never remain in `trusted_public_keys`):

1. Generate a new key pair as in steps 1–3 above.
2. Update `[signing]` so the new key is `public_key`, the lost key is **removed** from `trusted_public_keys`, and (when historical records must remain verifiable) the lost key is recorded in `historical_public_keys` with the loss/revocation timestamp:
   ```toml
   [signing]
   public_key = "<new-public-key>"
   trusted_public_keys = []                  # must not contain the lost key
   historical_public_keys = ["<lost-public-key>@<RFC3339 revoked_at>"]
   ```
   Keep any other actively trusted keys in `trusted_public_keys`; do not leave the lost key there. If the lost public key is unknown, old records signed by it cannot be verified; preserve the restic repository and run records until a new backup and drill are proven.
3. Set `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh` to the new private key, update any live-target `[signing].public_key` parity override, and sync production and live-target environments:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" sync
   fudgectl --config "$CONFIG" --env "$LIVE_ENV" sync
   ```
4. Run `fudgectl --config "$CONFIG" --env "$ENV" doctor`, `verify`, and a fresh backup/drill under the new key. Records signed by the lost key before `revoked_at` remain verifiable; records timestamped after `revoked_at` fail closed. Remove `$KEY_DIR` only after verification succeeds.

## Compromised private key

1. Rotate immediately to a new primary key as in [Lost private key](#lost-private-key), but **remove the compromised key from `trusted_public_keys`** and add it to `historical_public_keys` with `revoked_at` only if historical restorability is required.
2. Update `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh` and sync production and live-target environments before relying on the coordinator. Do not render the new key to the compromised host if the coordinator itself is compromised; follow [coordinator-loss.md](coordinator-loss.md).
3. Treat records or markers signed after `revoked_at` as untrusted and investigate S3 access logs.
4. Re-run `fudgectl --config "$CONFIG" --env "$ENV" verify`, `doctor`, and a fresh backup/drill under the new key. If the coordinator itself was compromised, also follow the credential-rotation steps in [coordinator-loss.md](coordinator-loss.md), including rotating `RESTIC_PASSWORD` role keys with `fudgectl repo rotate-key`.

## `RESTIC_PASSWORD` custody and escrow

Signing keys are covered by STO-018, but losing the operator `env.<env>.sh`/secret-manager source **and** the coordinator simultaneously makes the restic repository undecryptable and backups unrecoverable. Restic keys only re-wrap the unchanged repository master key; the master key cannot be recovered from S3 ciphertext, run records, or snapshots. `RESTIC_PASSWORD` and role passwords live only in the operator source and root-owned 0600 host `fudge.env` files, never in S3 or git.

1. Keep the operator env source in an operator-controlled secret manager with access controls, audit logging, versioning, and an emergency/second-custodian access path.
2. Keep an offline encrypted escrow copy of `env.<env>.sh` outside the cluster, outside the S3 bucket, and outside git/CI. It must cover at minimum `RESTIC_PASSWORD`, any configured `RESTIC_PASSWORD_PEER`, `RESTIC_PASSWORD_DRILL`, `RESTIC_PASSWORD_LIVE_TARGET`, `RESTIC_PASSWORD_COORDINATOR` while a rotation is in flight, and `FUDGE_SIGNING_PRIVATE_KEY`; include S3 credentials and Healthchecks keys if they are stored only in the env source.
3. Create/refresh the escrow after every credential or repository-key rotation (use `age` below, or `gpg --symmetric --cipher-algo AES256` with the same workflow). Store the escrow passphrase separately from the ciphertext (secret manager and/or offline safe):
   ```sh
   ENV_FILE="env.${ENV}.sh"
   mkdir -p "$ESCROW_DIR"
   chmod 700 "$ESCROW_DIR"
   OUT="${ESCROW_DIR}/fudge-${ENV}-env-$(date -u +%Y%m%dT%H%M%SZ).tar.gz.age"
   tar -czf - "$ENV_FILE" | age -p -o "$OUT"
   sha256sum "$OUT" > "${OUT}.sha256"
   ```
4. Verify the escrow decrypts and contains the required keys without printing secret values, then remove the temporary extraction:
   ```sh
   TMP_DIR="$(mktemp -d)"
   trap 'rm -rf "$TMP_DIR"' EXIT
   age -d "$OUT" | tar -xzf - -C "$TMP_DIR"
   for key in RESTIC_PASSWORD FUDGE_SIGNING_PRIVATE_KEY; do
     grep -q "^${key}=" "$TMP_DIR/$ENV_FILE" || { echo "escrow missing $key" >&2; exit 1; }
   done
   rm -rf "$TMP_DIR"
   trap - EXIT
   ```
   Record the escrow date, location, checksum, and custodian in the operator runbook/secret-manager notes. Repeat this decryption check at least quarterly and after every rotation. Never commit the escrow or passphrase to git, upload it to the S3 bucket, or leave it on a production host.

## Break-glass raw restic restore (no verifiable run records)

When both the production and signing keys are lost, `fudgectl` refuses unverifiable run records; do not hand-edit signatures. Restore directly from the restic repository with the repository URL, S3 credentials, and `RESTIC_PASSWORD` (read-only `--no-lock` operations), then re-attest with a fresh backup/drill once a signing key is configured. Raw restore bypasses fudgedr's lease/quiesce/safety-copy orchestration, so you must enforce those guardrails manually before touching any live target.

### Mandatory guardrails

1. **Lease check — never restore while another operation holds the project lease.** Confirm the production lease is absent or expired; if active, wait for it to expire (default TTL 15m) or investigate the active operation. Never delete `locks/lease.json`:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" --json status \
     | jq -e '(.data.lease == null) or (.data.lease_expired == true)' >/dev/null
   ```
   Also inspect `quiesce_state`/`live_quiesce_state` in the same output. If a state is active or `mutated=true`, stop and follow [restore-failure.md](restore-failure.md) instead of overwriting targets.
2. **Quiesce writers.** Stop every application/writer service for the target components and wait for containers to exit before taking safety copies or swapping data. On each host (repeat for every host in the context):
   ```sh
   QUIESCE_SERVICES="$(fudgectl --config "$CONFIG" --env "$ENV" config get --lines quiesce.services)"
   STOP_GRACE="<stop_grace_seconds>"   # from [quiesce].stop_grace, default 30
   for service in $QUIESCE_SERVICES; do
     ssh "root@<host>" "docker ps -q --filter label=uncloud.service.name='$service' | xargs -r docker stop --time $STOP_GRACE"
   done
   ```
   For a database raw restore, also terminate remaining database sessions before replacing the database. Record the containers you stopped so you can start exactly those again after verification.
3. **Safety copy the current target before any overwrite.** For filesystem targets, keep the safety copy on the same filesystem; for database dumps, keep the dump in the private working directory below. Record its path in the incident log and do not delete it until the restored data is verified and the application is healthy. Create a private working directory with an `EXIT` cleanup trap for temporary staging:
   ```sh
   WORKDIR="$(mktemp -d /var/tmp/fudge-breakglass.XXXXXX)"
   trap 'rm -rf "$WORKDIR"' EXIT
   TS="$(date -u +%Y%m%dT%H%M%SZ)"
   ```
   Per-driver safety copy (run on the target host as root):
   - **Postgres** (`<cid>` postgres container, `<user>`, `<db>`):
     ```sh
     docker exec "$CID" sh -c 'PGPASSWORD="${POSTGRES_PASSWORD:-}" exec pg_dump -Fc -U "$1" -d "$2"' _ "$PGUSER" "$DB" > "$WORKDIR/safety-${DB}-${TS}.dump"
     docker exec "$CID" sh -c 'PGPASSWORD="${POSTGRES_PASSWORD:-}" exec pg_restore --list' < "$WORKDIR/safety-${DB}-${TS}.dump" >/dev/null
     ```
   - **MySQL** (`<cid>` mysql/mariadb container, `<db>`):
     ```sh
     docker exec "$CID" sh -c 'MYSQL_PWD="${MYSQL_ROOT_PASSWORD:-${MARIADB_ROOT_PASSWORD:-}}" exec mysqldump -u root --single-transaction --routines --triggers --events "$1"' _ "$DB" > "$WORKDIR/safety-${DB}-${TS}.sql"
     test -s "$WORKDIR/safety-${DB}-${TS}.sql"
     ```
   - **SQLite** (`<target>` host path, `<safety>` sibling path):
     ```sh
     if command -v sqlite3 >/dev/null 2>&1; then
       sqlite3 "$TARGET" ".backup '$SAFETY'"
       sqlite3 "$SAFETY" 'PRAGMA integrity_check;'
     else
       # Use the pinned sqlite helper image with a bind mount of the target directory:
       docker run --rm --mount type=bind,source="$(dirname "$TARGET")",target=/data "<helper_image>" \
         sh -c "sqlite3 '/data/$(basename "$TARGET")' \".backup '/data/$(basename "$SAFETY")'\" && sqlite3 '/data/$(basename "$SAFETY")' 'PRAGMA integrity_check;'"
     fi
     ```
     The safety copy must be on the same filesystem as the target; run on the target host as root after stopping writers.
   - **Volume / path** (`<target>` mountpoint or configured path):
     ```sh
     SAFETY="${TARGET}.fudge-safety-manual-${TS}"
     cp -a --reflink=auto "$TARGET" "$SAFETY"   # or: mv "$TARGET" "$SAFETY" if restoring into a fresh target
     ```
4. **Stage the restic restore; never extract directly over a live target.** Run the restic commands on the coordinator (`/usr/local/bin/restic` with write credentials) or a host/workstation that has restic and repository access; stage under `$WORKDIR` on the target host before any swap (copy the staged files to the target host if restic runs on the coordinator). Snapshot tags identify the project/env/host/run/component (`project=<name>`, `env=<env>`, `host=<machine>`, `run=<run-id>`, `component=<component>`, `type=<driver>`). Inspect snapshots and stage into `$WORKDIR`:
   ```sh
   export AWS_ACCESS_KEY_ID="<coordinator-write-access-key-id>"
   export AWS_SECRET_ACCESS_KEY="<coordinator-write-secret-access-key>"
   export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
   export RESTIC_REPOSITORY="s3:${S3_ENDPOINT}/${S3_BUCKET}/${PROJECT}/${ENV}/restic"
   read -rsp 'Restic repository password: ' RESTIC_PASSWORD; echo; export RESTIC_PASSWORD

   restic --no-lock snapshots --json
   restic --no-lock dump <snapshot-id> /db.sqlite > "$WORKDIR/db.sqlite"
   # or restore a volume/path tree (check `paths` in `restic snapshots --json` first):
   restic --no-lock restore <snapshot-id> --target "$WORKDIR/restore"
   ```
   Artifact paths inside snapshots:

   | Driver | Snapshot path | Notes |
   |---|---|---|
   | `postgres` (`globals = "iac"`) | `/db.dump` | `pg_dump -Fc` custom-format dump (restore with `pg_restore`) |
   | `postgres` (`globals = "tar"`) | `/component.tar` | tar containing database dump plus globals/tar entries |
   | `mysql` | `/db.sql` | SQL dump |
   | `sqlite` | `/db.sqlite` | SQLite database file (WAL/journal already merged by `.backup`) |
   | `volume` / `path` | absolute source path | `BackupPath` snapshots the absolute source path (`volume.Mountpoint` or configured `path`); `restic restore --target <dir>` places files under `<dir>/<absolute source path>` |

   For volume/path snapshots, read the snapshot's `paths` field from `restic snapshots --json` to find the absolute source path (for example `/var/lib/docker/volumes/.../_data` or `/srv/nextcloud/config`), then verify and move/copy the restored subtree `<target>/<source path>` into place while writers are stopped. For databases, restore into a new staging database/name, run integrity/manifest checks, then swap with the safety copy retained.
5. **Verify, start, and re-attest.** Verify restored data with driver checks and app-level checks (for SQLite `PRAGMA integrity_check`, for Postgres `pg_restore --list`/queries, for MySQL dump replay/table checks, for volume/path file counts/ownership and app health), start the exact services you stopped, and confirm application health. Configure/rotate a signing key per [Lost private key](#lost-private-key) or [Normal rotation with overlap](#normal-rotation-with-overlap), then create a new attested baseline with a fresh backup (`backup run`) and offline/live drill. Do not hand-edit signatures; preserve the old restic repository and run records until the new baseline is proven.
