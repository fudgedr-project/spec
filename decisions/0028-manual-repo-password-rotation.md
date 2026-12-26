# ADR-0028 — Manual restic repository password rotation in v1

- **Status:** superseded by ADR-0032
- **Supersedes:** —

## Context

The shared restic repository password is distributed to coordinator, peers, and the drill host through rendered env files. Automatic rotation would require coordinated key changes and repository re-keying across hosts under the project lease; v1 keeps rotation manual. The consequence was previously recorded in superseded ADR-0002, and ADR-0024 does not cover it.

## Decision

- Automatic restic repository password rotation is out of scope for v1.
- Operators rotate manually by running `restic key passwd` on the coordinator, updating the env file (`RESTIC_PASSWORD`), and re-running `fudgectl sync` to rewrite rendered env files.
- `fudgectl sync` performs no repository password rotation and does not validate password-key state beyond repository access per PROV-008.

## Consequences

- Rotation is manual and error-prone; operators must ensure all hosts and the env source are updated together.
- No new accepted risk is introduced beyond STO-016 shared repository credentials.

## Alternatives considered

- Automated `restic key add`/`restic key remove` orchestration under the project lease — deferred for v1 complexity and partial-rotation failure modes.
