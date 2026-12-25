# ADR-0014 — Single S3 bucket per env, no replica (accepted risk)

- **Status:** accepted
- **Supersedes:** —
- **Amended by:** 2026-12-25 — OPS-021, STO-012 (single-copy informational advisory)

## Context

One bucket per environment is simple and matches env-specific endpoints/credentials. Replication adds cost and operational complexity for v1.

## Decision

- One S3 bucket per env, holding the restic repo and control prefixes.
- No replica or second bucket in v1; the single-copy risk is documented and doctor reports a single-copy warning.
- Enable S3 bucket versioning/Object Lock where available; no S3 lifecycle rules on the restic repo.

## Consequences

- Bucket or provider loss is total backup loss.
- Operators can mitigate externally with provider replication/versioning.

## Amendment (2026-12-25)

OPS-021 and STO-012 standardize the single-copy risk check as an informational advisory rather than a warning; the Decision bullet is amended to that extent.

## Alternatives considered

- Cross-region replication — rejected for v1 complexity; can be enabled at the bucket layer.
- Second provider/copy — rejected for v1 scope.
