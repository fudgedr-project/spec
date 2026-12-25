# ADR-0002 — restic as backup engine; one shared repo per project/env

- **Status:** superseded by ADR-0024
- **Supersedes:** —

## Context

Project data spans multiple host servers. The system needs deduplicated, encrypted, verifiable backups and restores without building a custom storage format.

## Decision

- Use restic as the backup engine.
- One shared restic repository per project/env at `<project>/<env>/restic` in the env's S3 bucket.
- All production hosts in the env write to the repository; coordinator and peers run backup/restore; drill hosts get read-only repository access.

## Consequences

- Built-in encryption, snapshot tags, `restic check`, and locking.
- Concurrent backups from multiple hosts rely on restic shared locks; prune/forget requires an exclusive lock and is coordinator-only.
- Repository password rotation is manual in v1 (`restic key passwd` on coordinator + env update + sync).

## Alternatives considered

- Per-host repositories — rejected: complicates cross-host restore mapping and evidence.
- Database-only dump to S3 without restic — rejected: loses volume/path support and deduplication.
- Custom tar/upload format — rejected: reinvents encryption, indexing, and verification.
