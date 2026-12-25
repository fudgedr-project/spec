# ADR-0001 — Two binaries: operator `fudgectl` and one-shot host `fudge`

- **Status:** accepted
- **Supersedes:** —

## Context

The operator needs a CLI on their machine; hosts need privileged operations using the uncloud unix socket and Docker socket. A resident daemon on hosts would add lifecycle, state, and upgrade complexity.

## Decision

- `fudgectl` runs on the operator machine and owns operator workflows.
- `fudge` runs on hosts as a one-shot binary under systemd: a timer on the coordinator only, invoked over SSH on peers and the drill host. No resident daemon.
- Coordinator `fudge` owns cluster-mutating orchestration; peer `fudge` executes only its assigned steps; `fudgectl` invokes the coordinator over SSH and orchestrates offline drills directly.

## Consequences

- No persistent host state beyond config/env, timer/unit files, and S3 control objects.
- Adhoc backups run detached on the coordinator (for example a transient systemd unit) so operator SSH loss cannot abort mid-quiesce.
- Peers and drill hosts get no timer.

## Alternatives considered

- Single binary deployed everywhere with role flags — rejected because operator and host privilege/credential surfaces differ.
- Resident daemon with a job queue/API — rejected for lifecycle and state complexity; systemd timer plus one-shot process is sufficient.
