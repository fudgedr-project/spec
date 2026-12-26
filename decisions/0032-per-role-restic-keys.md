# ADR-0032 — Per-role restic repository keys and automated role key rotation

- **Status:** accepted
- **Supersedes:** ADR-0028
- **Amends:** ADR-0022 (role-scoped secret distribution), ADR-0023 (drill credential scope)

## Context

ADR-0028 kept one shared restic repository password across the coordinator, peers, the drill host, and live drill context hosts, with manual rotation via `restic key passwd`. A compromised drill host therefore exposed the same repository key used by production hosts, and revoking drill-host access required manual coordinated password changes across every host.

## Decision

- The coordinator uses the primary repository key from `RESTIC_PASSWORD`.
- Peers and the drill host each use a dedicated role key when configured: `RESTIC_PASSWORD_PEER` and `RESTIC_PASSWORD_DRILL` in the operator env source. When a role-specific password is unset, `fudgectl sync` falls back to `RESTIC_PASSWORD` for backward compatibility. Host env files always expose the selected key as `RESTIC_PASSWORD`. Live-target hosts continue to receive `RESTIC_PASSWORD` from their own env source; live-target and coordinator key rotation remain manual.
- Role keys are tagged in restic with `userName = fudge:<project>:<env>:<role>` and `hostName = fudgedr`.
- `fudgectl repo rotate-key --role <peer|drill>` rotates a role key using `restic key add` (authenticated with the coordinator key, new password supplied via a temporary 0600 `--new-password-file`), then full `sync` reconciliation, then `restic key remove` of prior keys tagged for that role. Mutations run on the coordinator under project-lease exclusion; sync failure retains prior keys so the rotation is resumable. The command never removes the current coordinator key, the active role key (including when the configured role password already authenticated), untagged keys, or keys tagged for another role.
- Coordinator and live-target key rotation remain manual via `restic key passwd`, updating `RESTIC_PASSWORD` in the relevant env source, and syncing.

## Consequences

- Compromise of the drill host exposes only the drill key and read-only S3 credentials. To revoke it, remove the compromised drill host from config or disable its drill role first so sync cannot render the new key to it, then run `fudgectl repo rotate-key --role drill` to add the new drill key, sync remaining hosts, and remove the old drill key without changing production host keys.
- Peers share one peer-role key; per-host peer keys are out of scope.
- Rotation requires operator-supplied role passwords in the env source and coordinator SSH access; partial failures are safe and resumable.

## Alternatives considered

- Keep one shared password with manual `restic key passwd` rotation (ADR-0028) — rejected because drill-host compromise exposed production repository keys.
- Per-host keys for every peer — deferred for v1 operational complexity; role-scoped keys cover the drill-host isolation goal.
