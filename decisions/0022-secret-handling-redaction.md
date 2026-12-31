# ADR-0022 — Secret handling, minimal environments, and centralized redaction

- **Status:** accepted
- **Supersedes:** ADR-0010
- **Amended by:** 2026-12-26 — ADR-0032, STO-016/017/020/022 (per-role peer/drill restic keys and automated role key rotation); 2026-12-28 — STO-016/022, CLI-014 (peer-scoped `FUDGE_S3_PEER_*` S3 credentials required; shared coordinator write fallback opt-in and warned)

## Context

Secrets leaked to child processes and unredacted error paths; shared production credentials remain an accepted risk.

## Decision

- Build minimal environments for restic, docker, and ssh children (PATH, HOME, locale, and only required credentials/control variables); never inherit signing private keys, Healthchecks management keys, S3 write secrets, or unrelated process secrets.
- Pass database passwords only via container/process environment or stdin, never argv or host environment.
- Apply centralized redaction at every CLI, fudge, SSH, restic, and Docker output boundary, covering registered secrets (raw, multiline, and URL-encoded) and bounded log/ping bodies; preserve raw stdout only in internal result fields needed for parsing (for example Docker container IDs) and redact all display/error paths, with interactive exec exposing raw lines only to internal control parsing.
- Verify the signing private key's public half matches the pinned primary public key at startup; require `RESTIC_PASSWORD` for host runtimes.

## Consequences

- Child processes see only what they need.
- Secret rotation and pre-commit scanning remain operator responsibilities.

## Alternatives considered

- Denylist environment filtering — rejected because unknown secrets could leak.
- Redaction only at logs — rejected because errors and JSON output also leak.
