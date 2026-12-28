# ADR-0032 — Per-role restic repository keys and automated role key rotation

- **Status:** accepted
- **Supersedes:** ADR-0028
- **Amends:** ADR-0022 (role-scoped secret distribution), ADR-0023 (drill credential scope)

## Context

ADR-0028 kept one shared restic repository password across the coordinator, peers, the drill host, and live drill context hosts, with manual rotation via `restic key passwd`. A compromised drill host therefore exposed the same repository key used by production hosts, and revoking drill-host access required manual coordinated password changes across every host.

## Decision

- The coordinator uses the primary repository key from `RESTIC_PASSWORD`.
- Peers, the drill host, and the live-target role use dedicated role keys when configured: `RESTIC_PASSWORD_PEER`, `RESTIC_PASSWORD_DRILL`, and `RESTIC_PASSWORD_LIVE_TARGET` in the operator env source. When a peer/drill role password is unset, `fudgectl sync` falls back to `RESTIC_PASSWORD` for backward compatibility; live-target hosts render `RESTIC_PASSWORD_LIVE_TARGET` when set and otherwise their own env source `RESTIC_PASSWORD`. Coordinator hosts render `RESTIC_PASSWORD_COORDINATOR` when set (during coordinator rotation) and otherwise `RESTIC_PASSWORD`. Host env files always expose the selected key as `RESTIC_PASSWORD`.
- Role keys are tagged in restic with `userName = fudge:<project>:<env>:<role>` and `hostName = fudgedr` where `<role>` is `peer`, `drill`, `live-target`, or `coordinator`.
- `fudgectl repo rotate-key --role <peer|drill|live-target|coordinator>` rotates a role key using `restic key add` (authenticated with the coordinator `RESTIC_PASSWORD`, new password supplied via an inherited anonymous pipe on fd 3 with `--new-password-file /proc/self/fd/3`, never a temporary file, argv, or logs), then full `sync` reconciliation, then `restic key remove` of prior keys tagged for that role. Mutations run on the coordinator under project-lease exclusion; sync failure retains prior keys so the rotation is resumable. The command never removes the active role key (including when the configured role password already authenticated), the newly active coordinator key, untagged keys (except the previous coordinator key after coordinator sync succeeds), or keys tagged for another role.
- After coordinator rotation, the operator updates `RESTIC_PASSWORD` in the env source to the new coordinator password and removes `RESTIC_PASSWORD_COORDINATOR`; after live-target rotation, the live-target env source is updated to the new `RESTIC_PASSWORD_LIVE_TARGET`/`RESTIC_PASSWORD` and synced.

## Consequences

- Compromise of the drill host exposes only the drill key and read-only S3 credentials. To revoke it, remove the compromised drill host from config or disable its drill role first so sync cannot render the new key to it, then run `fudgectl repo rotate-key --role drill` to add the new drill key, sync remaining hosts, and remove the old drill key without changing production host keys.
- Peers share one peer-role key; per-host peer keys are out of scope.
- Rotation requires operator-supplied role passwords in the env source and coordinator SSH access; partial failures are safe and resumable.

## Alternatives considered

- Keep one shared password with manual `restic key passwd` rotation (ADR-0028) — rejected because drill-host compromise exposed production repository keys.
- Per-host keys for every peer — deferred for v1 operational complexity; role-scoped keys cover the drill-host isolation goal.
