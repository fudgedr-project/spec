# ADR-0026 — Streaming subprocess I/O and enforceable deadlines

- **Status:** accepted
- **Supplements:** ADR-0001, ADR-0006

## Context

Database dumps/restores buffered entire payloads in memory, adhoc backup logs were buffered until completion, and SSH calls had no command timeout.

## Decision

- Stream database dumps from Docker into restic stdin and stream restic dump output into restore pipelines; check both ends of every pipeline and remove partial snapshots on producer failure.
- Stream adhoc backup logs incrementally with redaction while reading the structured result from a result file.
- Enforce SSH per-command timeouts (default 30m), whole-run deadlines (30m backup phase, 30m offline drill, 45m restore/recover/live), and bounded cleanup (5m in-process retry; systemd 6m); the backup unit and post-commit prune budget are amended by ADR-0029 (65m unit, 30m prune phase, 70m adhoc wait); propagate cancellation to peers.

## Consequences

- Multi-GB dumps do not require equivalent RAM.
- Hung peers/network calls abort within bounded time and trigger cleanup.

## Alternatives considered

- Buffering in memory — rejected for OOM risk.
- Relying only on systemd timeouts — rejected because peer/adhoc calls need deadlines too.
