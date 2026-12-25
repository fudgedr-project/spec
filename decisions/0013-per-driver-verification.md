# ADR-0013 — Verification is per-driver only; app-level behavior is operator/IaC responsibility

- **Status:** superseded by ADR-0030
- **Supersedes:** —

## Context

Restored data can be structurally valid while the application still fails to boot or migrate. Verifying full application behavior would require app-specific hooks and deployment.

## Decision

- Per-driver checks fail closed: postgres/mysql query/table/row-count/canary; volume/path marker/file/canary.
- App boot, migrations, and ingress are not automatically verified by live drill or recover; they remain operator/IaC responsibility.
- No app-level verify hook.

## Consequences

- Checks are generic and testable per driver type.
- Operators must verify app-level behavior after live drill/recover.

## Alternatives considered

- App-level verify hook — rejected: scope creep, unbounded behavior, requires app deployment in drills.
- HTTP smoke checks — rejected: app-specific and unreliable across environments.
