# ADR-0010 — Shared S3/repo credentials on production hosts (accepted risk)

- **Status:** superseded by ADR-0022
- **Supersedes:** —

## Context

Coordinator and peer hosts must write to one shared restic repository. Per-host scoped credentials or coordinator-proxied writes add significant complexity.

## Decision

- Production hosts (coordinator + peers) share S3 write/delete credentials and the restic repo password, rendered into `/etc/fudge/<project>-<env>/fudge.env` (0600).
- Drill host gets read-only S3 credentials, repo read access, and the public verification key only; no signing private key and no Healthchecks management key.
- Accepted risk with mitigations: S3 bucket versioning/Object Lock where available, signed run records, documented blast radius.

## Consequences

- A compromised production host can delete backups unless Object Lock/versioning prevents it.
- Credential rotation is re-running `fudgectl sync`; repo password rotation is manual in v1.

## Alternatives considered

- Per-host scoped S3 credentials — rejected for v1 complexity; S3 policy per host is operationally heavy.
- Coordinator-proxied writes for peers — rejected: coordinator becomes a data bottleneck and single point of failure.
- Per-host repositories — rejected (see ADR-0002).
