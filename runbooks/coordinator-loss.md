# Coordinator loss or change runbook

Use when the production coordinator host is replaced, lost, or compromised, or when `[project].coordinator` changes.

The coordinator owns the production timer, cluster-mutating orchestration, S3 lease, coordinator-to-peer SSH key, and the shared credentials rendered per STO-022. `fudgectl sync` moves the timer to the new coordinator and rotates the coordinator-to-peer SSH key when `[project].coordinator` differs from the coordinator recorded in sync state. Operator-local sync state in `.fudgectl-state/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>.json` tracks `pending_cleanup` and `coordinator_rotation_from`; never hand-edit it.

## Parameters

Set these once in the operator shell before running any block below. Do not put secrets in this block; `fudgectl` resolves the operator `env.<env>.sh` (mode 0600) itself. For break-glass blocks that need restic/S3 CLI credentials, the block prompts for them without echoing.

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
export OLD_COORDINATOR="<old-coordinator-machine>"
export NEW_COORDINATOR="<new-coordinator-machine>"
export OLD_COORDINATOR_SSH="root@<old-coordinator-ssh-host>"
export NEW_COORDINATOR_SSH="root@<new-coordinator-ssh-host>"

sha256_hex() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum | awk '{print $1}'; else shasum -a 256 | awk '{print $1}'; fi
}
export ENV_KEY="${PROJECT}-${ENV}-$(printf '%s\0%s' "$PROJECT" "$ENV" | sha256_hex | cut -c1-8)"
export HOST_DIR="/etc/fudge/${ENV_KEY}"
export PEER_KEY="/root/.ssh/fudge_${ENV_KEY}_ed25519"
export PEER_KNOWN_HOSTS="/root/.ssh/fudge_${ENV_KEY}_known_hosts"
```

## Canonical coordinator restic key rotation

Use this single procedure for every planned coordinator change, unplanned coordinator loss, and credential rotation. `fudgectl repo rotate-key --role coordinator --yes` (CLI-023, STO-020, ADR-0032) is the canonical path:

1. It authenticates to the repository with the current coordinator `RESTIC_PASSWORD` and adds a new restic key tagged `fudge:<project>:<env>:coordinator` using the new password from `RESTIC_PASSWORD_COORDINATOR` (passed on stdin, never a temp file or argv).
2. It runs a full `fudgectl sync`, rendering the new key as `RESTIC_PASSWORD` on coordinator hosts while `RESTIC_PASSWORD_COORDINATOR` is set.
3. Only after sync succeeds, it removes prior coordinator keys (previous tagged coordinator keys and the previous active coordinator key).
4. If sync fails after the key is added, prior keys are retained; fix the sync failure and rerun the rotation. Never remove keys manually.

`RESTIC_PASSWORD_COORDINATOR` must be at least 8 bytes, contain no leading/trailing whitespace or control characters, and differ from `RESTIC_PASSWORD`.

1. In the operator `env.<env>.sh` (mode 0600), keep the current `RESTIC_PASSWORD` and add the new coordinator password as `RESTIC_PASSWORD_COORDINATOR`. Prefer a value from the operator secret manager rather than shell history.
2. Run the read-only dry run and then the rotation from the operator workstation:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" repo rotate-key --role coordinator --dry-run
   fudgectl --config "$CONFIG" --env "$ENV" repo rotate-key --role coordinator --yes
   ```
   Require exit code 0 from both commands. The non-dry-run command acquires the project lease, adds the key on the coordinator, syncs all declared hosts, and removes prior coordinator keys.
3. Promote the new password in `env.<env>.sh`: set `RESTIC_PASSWORD` to the new coordinator password and **remove `RESTIC_PASSWORD_COORDINATOR`**. Then sync so the coordinator host env is rendered from the primary password and no rotation override remains:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" sync
   ```
   Require exit code 0. Leaving `RESTIC_PASSWORD_COORDINATOR` set would make future syncs and secret-drift checks depend on the rotation override.
4. If a live-target environment shares the coordinator password (it has no distinct `RESTIC_PASSWORD_LIVE_TARGET` and its env source `RESTIC_PASSWORD` equals the old coordinator password), update its `RESTIC_PASSWORD` to the new coordinator password and sync the live-target environment immediately after step 2:
   ```sh
   fudgectl --config "$CONFIG" --env "$LIVE_ENV" sync
   ```
   Otherwise the live-target host loses repository access when the previous coordinator key is removed. Prefer a distinct live-target key and rotate it with `fudgectl --config "$CONFIG" --env "$ENV" repo rotate-key --role live-target --yes`.
5. Rotate peer/drill role keys when those role passwords are configured and you need to revoke their prior keys:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" repo rotate-key --role peer --yes
   fudgectl --config "$CONFIG" --env "$ENV" repo rotate-key --role drill --yes
   ```
   Each command requires the matching role password in the operator env source and the current coordinator `RESTIC_PASSWORD`, and performs add → sync → remove under the project lease. For live-target, use `--role live-target --yes` and then update `RESTIC_PASSWORD_LIVE_TARGET` (or the live env `RESTIC_PASSWORD`) and sync the live-target env per ADR-0032.
6. Verify from the operator workstation:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" doctor
   fudgectl --config "$CONFIG" --env "$ENV" verify
   fudgectl --config "$CONFIG" --env "$ENV" backup run
   fudgectl --config "$CONFIG" --env "$ENV" drill offline
   ```
   Confirm the new backup record verifies and the drill marker is updated.

## Planned coordinator change

1. Ensure the replacement host is declared in `[hosts.<new-coordinator>]`, exists in the declared uncloud context, and is reachable by the operator over SSH.
2. Set `FUDGE_SIGNING_PRIVATE_KEY` in the operator-local `env.<env>.sh` to the signing key matching `[signing].public_key`; `fudgectl sync` renders it into the coordinator's `$HOST_DIR/fudge.env` with mode 0600. If the key cannot be copied securely or is compromised, rotate it first per [key-loss.md](key-loss.md).
3. Update `[project].coordinator` to the new machine name in `fudge.toml` (or the environment overlay).
4. Run `fudgectl --config "$CONFIG" --env "$ENV" sync` and require exit code 0 before relying on the new coordinator.
   - Sync installs the timer on the new coordinator and removes it from the old coordinator when the old host remains declared and reachable.
   - Sync generates a fresh EnvKey-derived coordinator-to-peer SSH key on the new coordinator without destroying the old key first, installs the new restricted key alongside existing peer `authorized_keys` entries, verifies coordinator-to-peer reachability, then removes prior fudge coordinator key entries (including legacy `fudge-<project>-<env>`) from every peer.
   - Sync reuses existing pinned peer host keys on the new coordinator and uses `ssh-keyscan` only when no pin exists, unless `--repin-host-keys` or a configured `[hosts.<peer>].host_key` requests replacement. If the new coordinator has no pinned peer host keys and `[hosts.<peer>].host_key` is unset, configure the keys before changing coordinator to avoid unauthenticated TOFU pinning.
   - Sync preserves the S3 lease, run records, and restic repository; no state is copied between coordinators. Sync persists the new coordinator in sync state only after key rotation succeeds; if sync fails partway, rerun `fudgectl --config "$CONFIG" --env "$ENV" sync` to resume the rotation idempotently.
5. Rotate the coordinator restic key with the canonical procedure above (`repo rotate-key --role coordinator --yes`, promote `RESTIC_PASSWORD`, remove `RESTIC_PASSWORD_COORDINATOR`, sync).
6. Run `fudgectl --config "$CONFIG" --env "$ENV" doctor`, `status`, a fresh backup (`backup run`), and an offline drill (`drill offline`) to confirm the new coordinator can reach peers and mutate the repository under the project lease.
7. Decommission the old coordinator. Its old peer key is no longer authorized on peers; remove `$PEER_KEY` and `$PEER_KEY.pub` (or legacy `fudge_<project>-<env>_ed25519{,.pub}`) from the old host if it will be reused or returned to service, and remove `$HOST_DIR` (which holds rendered secrets), the project timer/unit, and legacy project units if sync cleanup could not reach it.

## Unplanned coordinator loss

1. Choose a surviving production host that is present in the declared uncloud context and reachable by the operator.
2. Set `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh` to the signing key for the new coordinator:
   - If the prior coordinator signing key is available from secure backup, restore it there and confirm it matches `[signing].public_key`.
   - If it is lost or compromised, follow [key-loss.md](key-loss.md); a lost key goes directly to `historical_public_keys`, never remains in `trusted_public_keys`, and is retained only when historical records must remain verifiable.
3. Update `[project].coordinator` to the new host in `fudge.toml`. If the old coordinator is permanently lost or being decommissioned, remove `[hosts.<old-coordinator>]`; otherwise sync preflight fails on the unreachable declared host.
4. Run `fudgectl --config "$CONFIG" --env "$ENV" sync`.
   - Sync reconciles surviving declared hosts and finalizes repository and Healthchecks state even if cleanup of a removed host fails, but exits nonzero and persists the failed target in `PendingCleanup`.
   - If the old coordinator is not permanently destroyed, remove it from `[hosts]` (if not already removed), restore SSH reachability, and rerun `fudgectl --config "$CONFIG" --env "$ENV" sync` until cleanup removes its project timer, `$HOST_DIR` (which holds rendered secrets), legacy project units, and peer trust entries. Never edit sync state or treat manual file deletion as confirmed cleanup.
   - If the old host is permanently destroyed and has been removed from config, clear the pending target with the explicit audited escape hatch:
     ```sh
     fudgectl --config "$CONFIG" --env "$ENV" sync --forget-unreachable-host "$OLD_COORDINATOR" --yes
     ```
     The command prints the mandatory credential-rotation checklist, attempts cleanup first, refuses to forget a declared host or a reachable host whose cleanup failed, and records an audit note in the sync output only when the pending target remains unreachable. After it succeeds, `fudgectl --config "$CONFIG" --env "$ENV" sync` must exit 0 and no longer list `$OLD_COORDINATOR` in `PendingCleanup`.
   - If the forgotten host was a peer and its coordinator `known_hosts` pin was not cleaned because the host was unreachable, remove the stale pin on the new coordinator after forgetting:
     ```sh
     ssh "$NEW_COORDINATOR_SSH" "ssh-keygen -R '<old-peer-ip>' -f '$PEER_KNOWN_HOSTS'"
     ```
   - Require `fudgectl --config "$CONFIG" --env "$ENV" sync` exit 0 before rotating keys; `repo rotate-key` runs sync internally and fails if pending cleanup still blocks sync.
5. Rotate the coordinator restic key with the canonical procedure above (`repo rotate-key --role coordinator --yes`, promote `RESTIC_PASSWORD`, remove `RESTIC_PASSWORD_COORDINATOR`, sync). Then rotate peer/drill/live-target keys as required by the incident (see step 5 of the canonical procedure).
6. Rotate credentials that were rendered to the old coordinator before relying on the new one:
   - **Restic role keys:** use `fudgectl repo rotate-key --role <peer|drill|live-target> --yes` as described above; never use manual `restic key passwd` as the normal path.
   - **Healthchecks ping key:** in the Healthchecks UI, open the project settings and rotate/regenerate the Ping Key (or create new ping URLs for the backup, offline-drill, and live-drill checks). Update `HEALTHCHECKS_PING_KEY` (or `HEALTHCHECKS_PING_URL_BACKUP`, `HEALTHCHECKS_PING_URL_OFFLINE_DRILL`, `HEALTHCHECKS_PING_URL_LIVE_DRILL`) in operator `env.<env>.sh`; rotate `HEALTHCHECKS_API_KEY` too if it was exposed. Run `fudgectl --config "$CONFIG" --env "$ENV" sync` and confirm the coordinator host `fudge.env` carries the new ping key/URLs; checks are reconciled by slug and ownership tag, so do not delete or re-tag them manually.
   - **S3 credentials:** rotate the coordinator, peer, drill, and live-target S3 access keys out of band per STO-020/STO-022, update `env.<env>.sh` (and `env.<live-env>.sh`), and run `fudgectl --config "$CONFIG" --env "$ENV" sync` and `fudgectl --config "$CONFIG" --env "$LIVE_ENV" sync` so every host receives the new role-scoped credentials.
7. Do not delete `locks/lease.json` or state objects manually. Wait for any old lease to expire (TTL, default 15m) or let the next operation take it over with the conditional-write lease protocol; `fudgectl status` and `fudgectl doctor` report active or stale lease state. If `state/quiesce.json` is stale with `mutated=true` or the old coordinator was lost mid-restore/recover, follow [restore-failure.md](restore-failure.md) before starting services or deleting state.
8. Run `fudgectl --config "$CONFIG" --env "$ENV" doctor`, `status`, `verify`, a fresh backup, and an offline drill. Confirm the backup record is signed by the configured signing key and that peers respond through the rotated key.

## Post-mutation stale-state recovery

If a coordinator change or credential rotation fails after mutating some hosts, repository state, or Healthchecks checks, do not delete or hand-edit `.fudgectl-state/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>.json`. Inspect `coordinator_rotation_from` and `pending_cleanup` in that file, then rerun `fudgectl --config "$CONFIG" --env "$ENV" sync` (and `fudgectl --config "$CONFIG" --env "$LIVE_ENV" sync` if live-target config or credentials changed). A rerun resumes the pending coordinator rotation, re-attempts pending cleanup, and finalizes surviving hosts and Healthchecks even when an unreachable host remains pending; use `--forget-unreachable-host <machine> --yes` only for a permanently destroyed host that remains in `pending_cleanup`. Require sync exit 0 before relying on the new coordinator.

### Stale `state/quiesce.json` fail-closed (`mutated=true`)

If a coordinator was lost mid-restore/recover, production `state/quiesce.json` may be `phase=failed` or an earlier phase with `mutated=true` (backup state cannot be `mutated=true`). `fudgectl doctor` reports `stale quiesce state requires operator action` and `fudgectl status` shows the stale phase/mutated state; backup, restore, and recover abort before writing state and there is no automatic cleanup for a mutated stale state. Do not start app services manually until the target data is assessed. Follow [restore-failure.md](restore-failure.md) for state inspection, per-driver safety-copy recovery, verification, and safe removal of `state/quiesce.json`.

### Pending `state/prune-intent.json`

If a prune was interrupted after writing `state/prune-intent.json` (for example `status` reports prune `in_progress` or an intent object is present), do not delete the intent manually. Re-run `fudgectl --config "$CONFIG" --env "$ENV" prune --yes` under the lease: the resume path validates that at least one healthy, non-tombstoned, eligible committed run with all component snapshots remains outside the intent targets before forgetting/tombstoning, and fails closed otherwise. If it fails closed, restore/verify a healthy committed run or fix the missing snapshots/signing-key trust first; only after the resume succeeds and the intent is deleted may the old snapshots and tombstones be considered complete.

## Compromised coordinator

A compromised coordinator holds shared S3 write/delete credentials, the restic repository password, the signing private key, the coordinator-to-peer private key, and the Healthchecks ping key. Rotating only the SSH key is insufficient.

1. Treat the old coordinator's signing key, coordinator-to-peer private key, shared S3 credentials, restic password(s), live-target restic key, and Healthchecks ping key as compromised.
2. Prepare the signing-key rotation per [key-loss.md](key-loss.md): update `[signing].public_key` and `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh`, update the live-target `[signing].public_key` parity if needed, remove the compromised key from `trusted_public_keys`, and add it to `historical_public_keys` with a `revoked_at` timestamp only if historical restorability is required. Do not run `fudgectl sync` yet while the old coordinator is still declared, so the new signing key is never rendered to the compromised host.
3. Create replacement S3 credentials in the provider, update all applicable `FUDGE_S3_*` keys in `env.<env>.sh` / `env.<live-env>.sh`, and **revoke the old S3 access keys immediately** before running `fudgectl sync` or rotating keys, so the compromised coordinator cannot mutate, overwrite, or delete S3 objects or evidence during recovery. Rotate the Healthchecks ping key in the Healthchecks UI and update `HEALTHCHECKS_PING_KEY` (or the three ping URL overrides). Move `[project].coordinator` to a clean host and remove the old coordinator from `[hosts]` before syncing. If the old host is reachable, sync cleanup is best-effort only and the host must be decommissioned/destroyed; if it is permanently destroyed, complete cleanup with `--forget-unreachable-host <old-coordinator> --yes` only after confirming it is unreachable.
4. Run `fudgectl --config "$CONFIG" --env "$ENV" sync` and `fudgectl --config "$CONFIG" --env "$LIVE_ENV" sync` to install the new timer, rotate the coordinator-to-peer key, remove old peer `authorized_keys` entries, and ship the new public key and credentials. Require exit 0 before relying on the new coordinator.
5. Rotate the coordinator restic key with the canonical procedure above (`repo rotate-key --role coordinator --yes`; then promote `RESTIC_PASSWORD` and remove `RESTIC_PASSWORD_COORDINATOR`; sync). Rotate `RESTIC_PASSWORD_PEER`/`RESTIC_PASSWORD_DRILL` with `fudgectl repo rotate-key` and rotate the live-target key, syncing `env.<live-env>.sh` as needed. **Important:** `restic key add`/`key remove` and `fudgectl repo rotate-key` only re-wrap the unchanged repository master key; they do not make a compromised coordinator forget the master key. If the compromised coordinator could have extracted the master key (root compromise with access to a restic key and repository), treat all existing backups as decryptable by the attacker: create a fresh repository in a new bucket/prefix (or new environment), update `[s3]`/`env.<env>.sh` and sync, then take fresh backups and drills. Preserve the old repository and evidence for investigation until the new baseline is proven.
6. Recover from any partially mutated sync state using the stale-state recovery section above; rerun `fudgectl --config "$CONFIG" --env "$ENV" sync` (and `fudgectl --config "$CONFIG" --env "$LIVE_ENV" sync` if live-target configuration or credentials changed) until exit 0 before relying on the new coordinator.
7. Wait for any old lease to expire before relying on the repository. Run `fudgectl --config "$CONFIG" --env "$ENV" verify`, `doctor`, and a fresh backup/drill under the new keys and credentials. Treat records signed after the signing-key revocation time as untrusted and review S3 access logs before relying on the repository.

## Break-glass only: manual `restic key passwd`

Use this section **only** when `fudgectl repo rotate-key --role coordinator --yes` cannot run because the operator workstation cannot reach the coordinator or `fudgectl` is unavailable. It is not an alternative normal procedure; do not mix it with the canonical flow. It changes the active coordinator key's password in place and does not tag the key or remove prior keys per ADR-0032. Run on the coordinator as root; do not `source` the rendered `fudge.env` (it contains the signing key and other secrets that must not enter the restic environment).

```sh
set -euo pipefail
umask 077
PROJECT="<project>"
ENV="<env>"
S3_ENDPOINT="https://<s3-endpoint>"
S3_BUCKET="<bucket>"
TMP_PASS="$(mktemp /root/fudge-restic-new.XXXXXX)"
trap 'rm -f "$TMP_PASS"' EXIT

read -rsp 'AWS access key ID: ' AWS_ACCESS_KEY_ID; echo; export AWS_ACCESS_KEY_ID
read -rsp 'AWS secret access key: ' AWS_SECRET_ACCESS_KEY; echo; export AWS_SECRET_ACCESS_KEY
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
read -rsp 'Current coordinator restic password: ' RESTIC_PASSWORD; echo; export RESTIC_PASSWORD
export RESTIC_REPOSITORY="s3:${S3_ENDPOINT}/${S3_BUCKET}/${PROJECT}/${ENV}/restic"

read -rsp 'New coordinator restic password: ' NEW_PASSWORD; echo
printf '%s\n' "$NEW_PASSWORD" > "$TMP_PASS"
unset NEW_PASSWORD
/usr/local/bin/restic key list
/usr/local/bin/restic key passwd --new-password-file "$TMP_PASS"
rm -f "$TMP_PASS"
trap - EXIT
unset RESTIC_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
```

After the break-glass change, update `RESTIC_PASSWORD` in the operator `env.<env>.sh` to the new password, remove `RESTIC_PASSWORD_COORDINATOR` if set, run `fudgectl --config "$CONFIG" --env "$ENV" sync`, and verify with `doctor`, `verify`, a fresh backup, and an offline drill. Once `fudgectl` is available, use the canonical `repo rotate-key --role coordinator --yes` flow to restore the tagged coordinator key.
