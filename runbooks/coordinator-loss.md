# Coordinator loss or change runbook

Use when the production coordinator host is replaced, lost, or compromised, or when `[project].coordinator` changes.

The coordinator owns the production timer, cluster-mutating orchestration, S3 lease, coordinator-to-peer SSH key, and the shared credentials rendered per STO-022. `fudgectl sync` moves the timer to the new coordinator and rotates the coordinator-to-peer SSH key when `[project].coordinator` differs from the coordinator recorded in sync state. Operator-local sync state in `.fudgectl-state/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>.json` tracks `pending_cleanup` and `coordinator_rotation_from`; never hand-edit it.

## Planned coordinator change

1. Ensure the replacement host is declared in `[hosts.<new-coordinator>]`, exists in the declared uncloud context, and is reachable by the operator over SSH.
2. Set `FUDGE_SIGNING_PRIVATE_KEY` in the operator-local `env.<env>.sh` to the signing key matching `[signing].public_key`; `fudgectl sync` renders it into the coordinator's `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/fudge.env` with mode 0600. If the key cannot be copied securely or is compromised, rotate it first per [key-loss.md](key-loss.md).
3. Update `[project].coordinator` to the new machine name in `fudge.toml` (or the environment overlay).
4. Run `fudgectl --env <env> sync` and require exit code 0 before relying on the new coordinator.
   - Sync installs the timer on the new coordinator and removes it from the old coordinator when the old host remains declared and reachable.
   - Sync generates a fresh EnvKey-derived coordinator-to-peer SSH key on the new coordinator without destroying the old key first, installs the new restricted key alongside existing peer `authorized_keys` entries, verifies coordinator-to-peer reachability, then removes prior fudge coordinator key entries (including legacy `fudge-<project>-<env>`) from every peer.
   - Sync reuses existing pinned peer host keys on the new coordinator and uses `ssh-keyscan` only when no pin exists, unless `--repin-host-keys` or a configured `[hosts.<peer>].host_key` requests replacement. If the new coordinator has no pinned peer host keys and `[hosts.<peer>].host_key` is unset, configure the keys before changing coordinator to avoid unauthenticated TOFU pinning.
   - Sync preserves the S3 lease, run records, and restic repository; no state is copied between coordinators. Sync persists the new coordinator in sync state only after key rotation succeeds; if sync fails partway, rerun `fudgectl --env <env> sync` to resume the rotation idempotently.
5. Run `fudgectl --env <env> doctor` and `fudgectl --env <env> status`; then run a fresh backup (`fudgectl --env <env> backup run`) and an offline drill (`fudgectl --env <env> drill offline`) to confirm the new coordinator can reach peers and mutate the repository under the project lease.
6. Decommission the old coordinator. Its old peer key is no longer authorized on peers; remove `/root/.ssh/fudge_<EnvKey>_ed25519` and `/root/.ssh/fudge_<EnvKey>_ed25519.pub` (or legacy `fudge_<project>-<env>_ed25519{,.pub}`) from the old host if it will be reused or returned to service.

## Unplanned coordinator loss

1. Choose a surviving production host that is present in the declared uncloud context and reachable by the operator.
2. Set `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh` to the signing key for the new coordinator:
   - If the prior coordinator signing key is available from secure backup, restore it there and confirm it matches `[signing].public_key`.
   - If it is lost or compromised, follow [key-loss.md](key-loss.md); keep the old public key in `historical_public_keys` only when historical records must remain verifiable.
3. Update `[project].coordinator` to the new host in `fudge.toml`. If the old coordinator is permanently lost or being decommissioned, remove `[hosts.<old-coordinator>]`; otherwise sync preflight fails on the unreachable declared host.
4. Run `fudgectl --env <env> sync`.
   - Sync reconciles surviving declared hosts and finalizes repository and Healthchecks state even if cleanup of a removed host fails, but exits nonzero and persists the failed target in `PendingCleanup`.
   - If the old coordinator is not permanently destroyed, remove it from `[hosts]` (if not already removed), restore SSH reachability, and rerun `fudgectl --env <env> sync` until cleanup removes its project timer, `/etc/fudge/<project>-<env>-<hash>/` (which holds rendered secrets), legacy project units, and peer trust entries. Never edit sync state or treat manual file deletion as confirmed cleanup.
   - If the old host is permanently destroyed and has been removed from config, clear the pending target with the explicit audited escape hatch:
     ```sh
     fudgectl --env <env> sync --forget-unreachable-host <old-coordinator>
     ```
     Add `--yes` in non-interactive automation; otherwise confirm at the interactive prompt. The command prints the mandatory credential-rotation checklist, attempts cleanup first, refuses to forget a declared host or a reachable host whose cleanup failed, and records an audit note in the sync output only when the pending target remains unreachable. After it succeeds, `fudgectl --env <env> sync` must exit 0 and no longer list `<old-coordinator>` in `PendingCleanup`.
   - If the forgotten host was a peer and its coordinator `known_hosts` pin was not cleaned because the host was unreachable, remove the stale pin on the new coordinator after forgetting: `ssh root@<new-coordinator> "ssh-keygen -R '<old-peer-ip>' -f /root/.ssh/fudge_<EnvKey>_known_hosts"`.
5. Rotate credentials that were rendered to the old coordinator before relying on the new one:
   - **Restic coordinator key:** on the new coordinator, derive the repository URL and rotate the key with a 0600 new-password file. Do not `source` the rendered `fudge.env` (it contains `FUDGE_SIGNING_PRIVATE_KEY` and other secrets that must not enter the restic environment); enter only the values prompted below:
     ```sh
     ssh root@<new-coordinator>
     PROJECT=<project>
     ENV=<env>
     S3_ENDPOINT='<configured-s3-endpoint>'   # full [s3].endpoint value, including https://
     S3_BUCKET=<bucket>
     read -rsp 'AWS access key ID: ' AWS_ACCESS_KEY_ID; echo; export AWS_ACCESS_KEY_ID
     read -rsp 'AWS secret access key: ' AWS_SECRET_ACCESS_KEY; echo; export AWS_SECRET_ACCESS_KEY
     export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
     read -rsp 'Current coordinator restic password: ' RESTIC_PASSWORD; echo; export RESTIC_PASSWORD
     export RESTIC_REPOSITORY="s3:${S3_ENDPOINT}/${S3_BUCKET}/${PROJECT}/${ENV}/restic"
     umask 077
     read -rsp 'New coordinator restic password: ' NEW_PASSWORD; echo
     printf '%s\n' "$NEW_PASSWORD" > /root/fudge-restic-new.pass
     unset NEW_PASSWORD
     /usr/local/bin/restic key list
     /usr/local/bin/restic key passwd --new-password-file /root/fudge-restic-new.pass
     rm -f /root/fudge-restic-new.pass
     unset RESTIC_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
     ```
     Update `RESTIC_PASSWORD` in operator `env.<env>.sh` to the same new password and run `fudgectl --env <env> sync` so the coordinator host environment carries the new key before rotating role keys.
   - **Restic role keys:** when `RESTIC_PASSWORD_PEER` / `RESTIC_PASSWORD_DRILL` are configured, rotate them from the operator workstation with `fudgectl --env <env> repo rotate-key --role peer --yes` and `fudgectl --env <env> repo rotate-key --role drill --yes` (each command adds, syncs, and removes prior role-tagged keys). Coordinator and live-target keys use `--role coordinator` (with `RESTIC_PASSWORD_COORDINATOR`) and `--role live-target` (with `RESTIC_PASSWORD_LIVE_TARGET`), then update the relevant env source and sync.
   - **Live-target restic key:** if the live-target environment uses its own `RESTIC_PASSWORD` (not the shared coordinator key), rotate that repository key on the new coordinator using coordinator S3 write credentials and the current live-target password. Do not `source` `fudge.env`; enter only the prompted values:
     ```sh
     ssh root@<new-coordinator>
     PROJECT=<project>
     ENV=<env>
     S3_ENDPOINT='<configured-s3-endpoint>'   # full [s3].endpoint value, including https://
     S3_BUCKET=<bucket>
     read -rsp 'AWS access key ID: ' AWS_ACCESS_KEY_ID; echo; export AWS_ACCESS_KEY_ID
     read -rsp 'AWS secret access key: ' AWS_SECRET_ACCESS_KEY; echo; export AWS_SECRET_ACCESS_KEY
     export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
     read -rsp 'Current live-target restic password: ' RESTIC_PASSWORD; echo; export RESTIC_PASSWORD
     export RESTIC_REPOSITORY="s3:${S3_ENDPOINT}/${S3_BUCKET}/${PROJECT}/${ENV}/restic"
     umask 077
     read -rsp 'New live-target restic password: ' NEW_PASSWORD; echo
     printf '%s\n' "$NEW_PASSWORD" > /root/fudge-live-restic-new.pass
     unset NEW_PASSWORD
     /usr/local/bin/restic key list
     /usr/local/bin/restic key passwd --new-password-file /root/fudge-live-restic-new.pass
     rm -f /root/fudge-live-restic-new.pass
     unset RESTIC_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
     ```
     Update `RESTIC_PASSWORD` in operator `env.<live-env>.sh` and run `fudgectl --env <live-env> sync`. If the live target shares the coordinator key, updating both env files and syncing both envs is sufficient after the coordinator key rotation.
   - **Healthchecks ping key:** in the Healthchecks UI, open the project settings and rotate/regenerate the Ping Key (or create new ping URLs for the backup, offline-drill, and live-drill checks). Update `HEALTHCHECKS_PING_KEY` (or `HEALTHCHECKS_PING_URL_BACKUP`, `HEALTHCHECKS_PING_URL_OFFLINE_DRILL`, `HEALTHCHECKS_PING_URL_LIVE_DRILL`) in operator `env.<env>.sh`; rotate `HEALTHCHECKS_API_KEY` too if it was exposed. Run `fudgectl --env <env> sync` and confirm the coordinator host `fudge.env` carries the new ping key/URLs; checks are reconciled by slug and ownership tag, so do not delete or re-tag them manually.
   - **S3 credentials:** rotate the coordinator, peer, drill, and live-target S3 access keys out of band per STO-020/STO-022, update `env.<env>.sh` (and `env.<live-env>.sh`), and run `fudgectl --env <env> sync` and `fudgectl --env <live-env> sync` so every host receives the new role-scoped credentials.
6. Do not delete `locks/lease.json` or state objects manually. Wait for any old lease to expire (TTL, default 15m) or let the next operation take it over with the conditional-write lease protocol; `fudgectl status` and `fudgectl doctor` report active or stale lease state.
7. Run `fudgectl --env <env> doctor`, `fudgectl --env <env> status`, a fresh backup, and an offline drill. Confirm the backup record is signed by the configured signing key and that peers respond through the rotated key.

## Post-mutation stale-state recovery

If a coordinator change or credential rotation fails after mutating some hosts, repository state, or Healthchecks checks, do not delete or hand-edit `.fudgectl-state/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>.json`. Inspect `coordinator_rotation_from` and `pending_cleanup` in that file, then rerun `fudgectl --env <env> sync` (and `fudgectl --env <live-env> sync` if live-target config or credentials changed). A rerun resumes the pending coordinator rotation, re-attempts pending cleanup, and finalizes surviving hosts and Healthchecks even when an unreachable host remains pending; use `--forget-unreachable-host <machine> --yes` only for a permanently destroyed host that remains in `pending_cleanup`. Require sync exit 0 before relying on the new coordinator or rotated credentials.

### Stale `state/quiesce.json` fail-closed (`mutated=true`)

If a coordinator was lost mid-restore/recover, production `state/quiesce.json` may be `phase=failed` or an earlier phase with `mutated=true` (backup state cannot be `mutated=true`). `fudgectl doctor` reports `stale quiesce state requires operator action` and `fudgectl status` shows the stale phase/mutated state; backup, restore, and recover abort before writing state and there is no automatic cleanup for a mutated stale state. Do not start app services manually until the target data is assessed. Inspect the state's `mutated_components`, `safety_resources`, `retained_safety`, and `scratch_resources`, verify the affected databases/volumes/paths against the last committed run and any retained safety copies, and restore from the last verified backup or a safety copy when needed. After the targets are repaired or confirmed, and only while no active lease exists in `locks/lease.json`, remove the stale `state/quiesce.json` object with the coordinator's S3 credentials (for example via the provider console or `aws s3 rm` against the configured bucket/prefix); never hand-edit signed state. Confirm `fudgectl doctor` and `fudgectl status` no longer report stale state before running a fresh backup and relying on the cluster.

### Pending `state/prune-intent.json`

If a prune was interrupted after writing `state/prune-intent.json` (for example `status` reports prune `in_progress` or an intent object is present), do not delete the intent manually. Re-run `fudgectl --env <env> prune --yes` under the lease: the resume path validates that at least one healthy, non-tombstoned, eligible committed run with all component snapshots remains outside the intent targets before forgetting/tombstoning, and fails closed otherwise. If it fails closed, restore/verify a healthy committed run or fix the missing snapshots/signing-key trust first; only after the resume succeeds and the intent is deleted may the old snapshots and tombstones be considered complete.

## Compromised coordinator

A compromised coordinator holds shared S3 write/delete credentials, the restic repository password, the signing private key, the coordinator-to-peer private key, and the Healthchecks ping key. Rotating only the SSH key is insufficient.

1. Treat the old coordinator's signing key, coordinator-to-peer private key, shared S3 credentials, restic password(s), live-target restic key, and Healthchecks ping key as compromised.
2. Prepare the signing-key rotation per [key-loss.md](key-loss.md): update `[signing].public_key` and `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh`, update the live-target `[signing].public_key` parity if needed, remove the compromised key from `trusted_public_keys`, and add it to `historical_public_keys` with a `revoked_at` timestamp only if historical restorability is required. Do not run `fudgectl sync` yet while the old coordinator is still declared, so the new signing key is never rendered to the compromised host.
3. Create replacement S3 credentials in the provider, update all applicable `FUDGE_S3_*` keys in `env.<env>.sh` / `env.<live-env>.sh`, and **revoke the old S3 access keys immediately** before running `fudgectl sync` or rotating keys, so the compromised coordinator cannot mutate, overwrite, or delete S3 objects or evidence during recovery. Rotate the Healthchecks ping key in the Healthchecks UI and update `HEALTHCHECKS_PING_KEY` (or the three ping URL overrides). Move `[project].coordinator` to a clean host and remove the old coordinator from `[hosts]` before syncing. If the old host is reachable, sync cleanup is best-effort only and the host must be decommissioned/destroyed; if it is permanently destroyed, complete cleanup with `--forget-unreachable-host <old-coordinator>` as in the unplanned-loss section.
4. Run `fudgectl --env <env> sync` and `fudgectl --env <live-env> sync` to install the new timer, rotate the coordinator-to-peer key, remove old peer `authorized_keys` entries, and ship the new public key and credentials. Require exit 0 before relying on the new coordinator.
5. Rotate the coordinator restic key on the new coordinator with `restic key passwd`, update `RESTIC_PASSWORD` in `env.<env>.sh`, and sync; rotate `RESTIC_PASSWORD_PEER`/`RESTIC_PASSWORD_DRILL` with `fudgectl repo rotate-key`; rotate the live-target restic key and sync `env.<live-env>.sh`. **Important:** `restic key passwd` and `fudgectl repo rotate-key` only re-wrap the unchanged repository master key; they do not make a compromised coordinator forget the master key. If the compromised coordinator could have extracted the master key (root compromise with access to a restic key and repository), treat all existing backups as decryptable by the attacker: create a fresh repository in a new bucket/prefix (or new environment), update `[s3]`/`env.<env>.sh` and sync (running `init` first for a new environment), then run a new backup and drill there, and retire the old repository. Revoke the old Healthchecks ping key, old restic keys, and old signing key so the old coordinator can no longer hold leases, write evidence, or authenticate to the new repository.
6. Recover from any partially mutated sync state using the stale-state recovery section above; rerun `fudgectl --env <env> sync` (and `fudgectl --env <live-env> sync` if live-target configuration or credentials changed) until exit 0 before relying on the new coordinator.
7. Wait for any old lease to expire before relying on the repository. Run `fudgectl --env <env> verify`, `fudgectl --env <env> doctor`, and a fresh backup/drill under the new keys and credentials. Treat records signed after the signing-key revocation time as untrusted and review S3 access logs before relying on the repository.
