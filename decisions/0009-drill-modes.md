# ADR-0009 — Offline drill is data-only on a standalone host; live drill targets a non-production context

- **Status:** superseded by ADR-0023
- **Supersedes:** —

## Context

Proving restorability requires testing restores without endangering production. Restoring into production is recovery, not a drill.

## Decision

- Offline drill runs on a standalone drill host outside the uncloud cluster: data-only restore of a committed run into uniquely labeled scratch Docker volumes/temp dirs and throwaway DB containers, with per-driver checks and cleanup on all paths.
- Live drill restores into a declared non-production uncloud context (`[drill] live_context`); the target context's coordinator orchestrates quiesce, restore, checks, and restart inside that context only. The coordinator refuses a target equal to production `uncloud_context`.
- Production is untouched by drills; recovery is `recover`.
- Drill host gets read-only S3 credentials, repo read access, and the public verification key only.

## Consequences

- Offline drills prove data restorability without app deployment; live drills prove restoration into a real app context.
- App boot, migrations, and ingress remain operator/IaC responsibility (see ADR-0013).

## Alternatives considered

- Deploy the app on the drill host — rejected: heavyweight, drifts from real environment.
- Run drills against production — rejected: risks production data.
- Skip live drills — rejected: offline data-only restore does not exercise a real app context.
