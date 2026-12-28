# Signing key loss runbook

Use when the coordinator/operator Ed25519 signing private key is lost, compromised, or must be rotated.

`fudgectl` never reads a signing key from a file path on the coordinator or operator workstation. The operator stores the base64 private key in `FUDGE_SIGNING_PRIVATE_KEY` in the operator-local `env.<env>.sh` (mode `0600`), and `fudgectl sync` validates it against `[signing].public_key` before rendering it into the coordinator host's `fudge.env`. Drill and live-target hosts receive only `FUDGE_SIGNING_PUBLIC_KEY`; peers receive neither.

## Rotation with overlap (normal)

 1. Generate a new key pair and keep the private key file at mode `0600`:
    ```sh
    umask 077
    KEY_FILE="$HOME/.config/fudgedr/fudge-signing.new"
    mkdir -p "$(dirname "$KEY_FILE")"
    chmod 700 "$(dirname "$KEY_FILE")"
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
   KEY_SEED=$(tr -d '\n' < "$KEY_FILE")
   # Edit env.<env>.sh (mode 0600) and set:
   # FUDGE_SIGNING_PRIVATE_KEY="<base64-seed>"
   unset KEY_SEED
   # Do not remove "$KEY_FILE" until step 5 completes.
   ```
4. Sync both the production environment and any live-target environment so the coordinator receives the new private key and the live-target host receives the new public key:
   ```sh
   fudgectl --env <env> sync
   fudgectl --env <live-env> sync
   ```
   Production sync validates that the live-target config pins the same `[signing].public_key`; if a live-target overlay exists, sync it after updating that overlay.
 5. Verify with `fudgectl --env <env> doctor`, `fudgectl --env <env> verify`, and a fresh backup/drill. During the overlap window, records signed by either the primary or any trusted key verify. Remove the temporary private-key file only after sync and verification succeed:
   ```sh
   rm -f "$KEY_FILE"
   ```

## Revocation after overlap

1. Remove the retired public key from `[signing].trusted_public_keys`.
2. To keep historical backups restorable, add it to `[signing].historical_public_keys` as `<base64-public-key>@<RFC3339 revoked_at>` (for example `2026-12-26T15:00:00Z`).
3. Run `fudgectl --env <env> sync` and `fudgectl --env <live-env> sync` (when a live-target env exists) so the updated trust configuration is shipped.
4. Run `fudgectl --env <env> doctor` and `fudgectl --env <env> verify`; post-revocation records signed by the historical key fail closed.

## Loss or compromise

- **Lost private key, no compromise suspected:** rotate to a new primary key as above; keep the lost key's public key in `historical_public_keys` so older run records and markers remain verifiable. New backups and drills use the new key. Sync both production and live-target environments.
- **Compromised private key:** rotate immediately, do not keep the compromised key in `trusted_public_keys`, and record its `revoked_at` in `historical_public_keys` only if historical restorability is required. Update `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh` and sync both production and live-target environments before relying on the coordinator. Treat records or markers signed after `revoked_at` as untrusted and investigate S3 access logs. Re-run `fudgectl --env <env> verify`, `fudgectl --env <env> doctor`, and a fresh backup/drill under the new key. If the coordinator itself was compromised, also follow the credential-rotation steps in [coordinator-loss.md](coordinator-loss.md).
- **No backup of the old public key:** historical records signed only by the lost key cannot be verified; restore eligibility for those runs is lost. Preserve the restic repository and run records until a new backup and drill are proven.
- **Total loss / break-glass re-attestation:** restore the private key from secure backup if available; otherwise generate a new primary key as above, add any known old public key to `historical_public_keys` only with its actual revocation timestamp, and sync both production and live-target environments. If neither the private key nor the old public key is known, old records are unverifiable and not restore-eligible; preserve the restic repository and run records and establish a new attested baseline with a fresh backup and offline/live drill under the new key.

## Break-glass raw restic restore (no verifiable run records)

When both the production and signing keys are lost, `fudgectl` refuses unverifiable run records; do not hand-edit signatures. Restore directly from the restic repository with the repository URL, S3 credentials, and `RESTIC_PASSWORD` (read-only `--no-lock` operations), then re-attest with a fresh backup/drill once a signing key is configured. Snapshot tags identify the project/env/host/run/component (`project=<name>`, `env=<env>`, `host=<machine>`, `run=<run-id>`, `component=<component>`, `type=<driver>`). Artifact paths inside snapshots:

| Driver | Snapshot path | Notes |
|---|---|---|
| `postgres` (`globals = "iac"`) | `/db.dump` | `pg_dump -Fc` custom-format dump (restore with `pg_restore`) |
| `postgres` (`globals = "tar"`) | `/component.tar` | tar containing database dump plus globals/tar entries |
| `mysql` | `/db.sql` | SQL dump |
| `sqlite` | `/db.sqlite` | SQLite database file (WAL/journal already merged by `.backup`) |
| `volume` / `path` | absolute source path | `BackupPath` snapshots the absolute source path (`volume.Mountpoint` or configured `path`); `restic restore --target <dir>` places files under `<dir>/<absolute source path>` |

Example:
```sh
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=... AWS_DEFAULT_REGION=us-east-1
export RESTIC_REPOSITORY="s3:https://<s3-endpoint>/<bucket>/<project>/<env>/restic"
export RESTIC_PASSWORD=...
restic --no-lock snapshots --json
restic --no-lock dump <snapshot-id> /db.sqlite > /srv/restore/db.sqlite
# or restore a volume/path tree (check `paths` in `restic snapshots --json` first):
restic --no-lock restore <snapshot-id> --target /srv/restore/component
# restored files are under /srv/restore/component/<absolute source path>; move/copy that subtree into place
```
For volume/path snapshots, read the snapshot's `paths` field from `restic snapshots --json` to find the absolute source path (for example `/var/lib/docker/volumes/.../_data` or `/srv/nextcloud/config`), then copy the restored subtree `<target>/<source path>` into the configured target after stopping writers. Verify restored data with driver checks/app-level checks, then create a new attested baseline (fresh backup and offline/live drill) under a configured signing key.
