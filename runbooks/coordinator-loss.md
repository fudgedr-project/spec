# Coordinator loss or change runbook

Use when the production coordinator host is replaced, lost, or compromised, or when `[project].coordinator` changes.

The coordinator owns the production timer, cluster-mutating orchestration, S3 lease, coordinator-to-peer SSH key, and the shared credentials rendered per STO-022. `fudgectl sync` moves the timer to the new coordinator and rotates the coordinator-to-peer SSH key when `[project].coordinator` differs from the coordinator recorded in sync state.

## Planned coordinator change

1. Ensure the replacement host is declared in `[hosts.<new-coordinator>]`, exists in the declared uncloud context, and is reachable by the operator over SSH.
2. Set `FUDGE_SIGNING_PRIVATE_KEY` in the operator-local `env.<env>.sh` to the signing key matching `[signing].public_key`; `fudgectl sync` renders it into the coordinator's `/etc/fudge/<project>-<env>-<hash>/fudge.env` with mode 0600. If the key cannot be copied securely, rotate it first per [key-loss.md](key-loss.md).
3. Update `[project].coordinator` to the new machine name in `fudge.toml`.
4. Run `fudgectl sync` and require exit code 0 before relying on the new coordinator.
   - Sync installs the timer on the new coordinator and removes it from the old coordinator when the old host remains declared and reachable.
   - Sync generates a fresh coordinator-to-peer SSH key on the new coordinator without destroying the old key first, installs the new restricted key alongside existing peer `authorized_keys` entries, verifies coordinator-to-peer reachability, then removes prior `fudge-<project>-<env>` coordinator key entries from every peer.
   - Sync reuses existing pinned peer host keys on the new coordinator and uses `ssh-keyscan` only when no pin exists, unless `--repin-host-keys` or a configured `[hosts.<peer>].host_key` requests replacement. If the new coordinator has no pinned peer host keys and `[hosts.<peer>].host_key` is unset, configure the keys before changing coordinator to avoid unauthenticated TOFU pinning.
   - Sync preserves the S3 lease, run records, and restic repository; no state is copied between coordinators. Sync persists the new coordinator in sync state only after key rotation succeeds; if sync fails partway, rerun `fudgectl sync` to resume the rotation idempotently.
5. Run `fudgectl doctor` and `fudgectl status`; then run a fresh backup (`fudgectl backup run`) and an offline drill (`fudgectl drill offline`) to confirm the new coordinator can reach peers and mutate the repository under the project lease.
6. Decommission the old coordinator. Its old peer key is no longer authorized on peers; remove `/root/.ssh/fudge_<project>-<env>_ed25519` and `/root/.ssh/fudge_<project>-<env>_ed25519.pub` from the old host if it will be reused or returned to service.

## Unplanned coordinator loss

1. Choose a surviving production host that is present in the declared uncloud context and reachable by the operator.
2. Set `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh` to the signing key for the new coordinator:
   - If the prior coordinator signing key is available from secure backup, restore it there and confirm it matches `[signing].public_key`.
   - If it is lost, follow [key-loss.md](key-loss.md); keep the old public key in `historical_public_keys` if historical records must remain verifiable.
3. Update `[project].coordinator` to the new host in `fudge.toml`. If the old coordinator is permanently lost or being decommissioned, remove `[hosts.<old-coordinator>]`; otherwise sync preflight fails on the unreachable declared host.
4. Run `fudgectl sync`.
   - Sync installs the timer on the new coordinator and rotates the coordinator-to-peer SSH key. If rotation fails partway, rerun `fudgectl sync`; pending rotation is resumed automatically.
   - Removing an unreachable host fails closed per PROV-015 with partial state for unconfirmed cleanup, so sync may exit nonzero after moving the timer and rotating the peer key. Do not rely on the new coordinator until sync exits 0. Restore SSH reachability to the old host and rerun `fudgectl sync` so PROV-015 cleanup can remove its project timer, `/etc/fudge/<project>-<env>-<hash>/` (which holds rendered secrets), legacy project units, and peer trust entries. If the old host is permanently unreachable, boot a recovery environment at the old SSH target and rerun `fudgectl sync`; do not edit sync state or treat manual file deletion as confirmed cleanup.
5. Do not delete `locks/lease.json` or state objects manually. Wait for any old lease to expire (TTL, default 15m) or let the next operation take it over with the conditional-write lease protocol; `fudgectl status` and `fudgectl doctor` report active or stale lease state.
6. Run `fudgectl doctor`, `fudgectl status`, a fresh backup, and an offline drill. Confirm the backup record is signed by the configured signing key and that peers respond through the rotated key.

## Compromised coordinator

A compromised coordinator holds shared S3 write/delete credentials, the restic repository password, the signing private key, the coordinator-to-peer private key, and the Healthchecks ping key. Rotating only the SSH key is insufficient.

1. Treat the old coordinator's signing key, coordinator-to-peer private key, shared S3 credentials, restic password, and Healthchecks ping key as compromised.
2. Rotate the signing key first per [key-loss.md](key-loss.md): update `[signing].public_key` and `FUDGE_SIGNING_PRIVATE_KEY` in `env.<env>.sh`, remove the compromised key from `trusted_public_keys`, and add it to `historical_public_keys` with a `revoked_at` timestamp only if historical restorability is required. Do this before running sync so sync does not render the compromised key onto the clean host.
3. Move `[project].coordinator` to a clean host and remove the old coordinator from `[hosts]` when it is decommissioned, then run `fudgectl sync` to rotate the coordinator-to-peer key, remove old peer `authorized_keys` entries, and install the new timer. If the old host is unreachable, complete PROV-015 cleanup per the unplanned-loss step (restore reachability or boot a recovery environment at the old SSH target) before treating sync as complete.
4. Rotate the shared S3 credentials, Healthchecks ping key, and restic repository keys per STO-020 and ADR-0032: rotate the coordinator key manually with `restic key passwd`, update `RESTIC_PASSWORD` in `env.<env>.sh`, and run `fudgectl sync` so the coordinator host env carries the new coordinator key before any role-key rotation; then update `RESTIC_PASSWORD_PEER`/`RESTIC_PASSWORD_DRILL` and run `fudgectl repo rotate-key --role peer` and `--role drill` when those role keys are configured (rotate-key runs add -> sync -> remove); finally revoke the old credentials so the old coordinator can no longer read, delete, or tamper with backups, hold leases, or decrypt the repository.
5. Wait for any old lease to expire before relying on the repository. Run `fudgectl verify`, `fudgectl doctor`, and a fresh backup/drill under the new keys and credentials. Treat records signed after the signing-key revocation time as untrusted and review S3 access logs before relying on the repository.
