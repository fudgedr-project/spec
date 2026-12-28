# ADR-0007 — Explicit supported drivers only; no arbitrary scripts or hooks

- **Status:** accepted
- **Supersedes:** —
- **Amended by:** 2026-12-26 — DRV-001, DRV-019, DRV-020, DRV-022, DRV-023, STO-006, RST-001, CFG-013, CLI-021 (add first-class `sqlite` driver)
- **Amended by:** 2026-12-28 — DRV-020, DRV-022, DRV-023 (quiesced SQLite helper-container backup/restore/recover using pinned helper image; app image need not contain sqlite3)

## Context

Disaster recovery must be predictable and testable across supported datastores. Arbitrary scripts or hooks create unbounded failure modes and undermine verification.

## Decision

- Supported drivers: `postgres`, `mysql`, `sqlite`, `volume`, `path`.
- No arbitrary script or hook drivers.
- Unsupported datastores or bind mounts fail compose validation or doctor as non-optional warnings/failures.

## Consequences

- Dump, restore, and per-driver checks are well-defined per driver type.
- Operators with unsupported components must adapt them to a supported driver (for example a volume) or remain outside fudgedr scope.

## Alternatives considered

- Plugin/script drivers — rejected: unverifiable, security-sensitive, hard to test.
- Generic `docker exec` hooks — rejected: same risks and no per-driver checks.
