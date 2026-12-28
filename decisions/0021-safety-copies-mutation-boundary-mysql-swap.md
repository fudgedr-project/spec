# ADR-0021 — Safety-copy retention, mutation boundary, and MySQL swap

- **Status:** accepted
- **Supersedes:** ADR-0006
- **Amended by:** 2026-12-26 — DRV-023 (sqlite online restore uses an online `.backup` safety copy and in-place `.restore` instead of rename-aside swap)
- **Amended by:** 2026-12-28 — DRV-023 (sqlite helper-container restore; fresh-volume recover skips safety copy when target is absent)

## Context

Stage-and-swap restore needs an explicit mutation boundary, a safety-copy lifetime, and complete MySQL object handling.

## Decision

- Staging and temporary-database writes are pre-mutation scratch; `beginMutation` is called immediately before the first live swap. Pre-mutation failures clean scratch and run detached quiesce-start cleanup except for recover; post-mutation failures leave services stopped and never start the app.
- Every restore uses a unique operation ID for staging/safety names; deterministic safety locations are persisted write-ahead, and unexplained pre-existing staging/safety paths fail closed.
- Safety copies for volume/path targets use the rename-aside model: the live target is renamed to the deterministic safety location during the swap, the safety copy is verified immediately after the swap, retained through all per-driver checks and on failure, recorded in the restore result and quiesce state, and removed only after all checks pass. Postgres/mysql use database safety copies; sqlite uses an online `.backup` safety copy verified before in-place `.restore` per DRV-023.
- Postgres `tar` globals application mutates cluster roles before the database swap and is marked mutated before applying globals; the target database safety copy is still created by rename-aside during the swap and retained on failure.
- MySQL swaps base tables in one atomic multi-table `RENAME TABLE`, copies views/routines/events/triggers with an explicit rollback path from the safety database, verifies the manifest, and fails closed if any step fails.

## Consequences

- A failed post-swap check preserves a recovery copy.
- Operators may need to inspect/remove retained safety copies after a failure.

## Alternatives considered

- Dropping safety copies immediately after swap — rejected because a failed check would leave no local recovery copy.
- Non-atomic per-table renames — rejected because a partial swap leaves a half-restored target.
