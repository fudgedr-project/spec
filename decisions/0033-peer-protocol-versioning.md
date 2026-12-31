# ADR-0033 — Coordinator-to-peer protocol versioning and fail-closed mixed-version upgrades

- **Status:** accepted
- **Supersedes:** —
- **Amended by:** —

## Context

`fudgectl sync` reconciles hosts sequentially: it uploads the pinned `fudge` binary, then config/env, then installs or updates systemd state per host (PROV-009, PROV-010). A sync that fails partway can leave the coordinator and some peers on different `fudge` versions, or leave a new coordinator talking to old peers after a coordinator change. The coordinator-to-peer transport is `fudge ... peer-dispatch` over SSH with either argv flags (`backup-peer`) or JSON request payloads (`preflight-peer`, `restore-peer`, `cleanup-safety-peer`, `cleanup-scratch-peer`). Without an explicit protocol version, a mixed-version cluster can silently misinterpret a request or mutate a target before failing, which is unacceptable during a 3 AM incident or upgrade.

## Decision

- `fudge` compiles a single integer coordinator-to-peer protocol version (`protocol_version`, initially `1`) alongside its binary version.
- Every coordinator-to-peer invocation carries the version as `--protocol-version <integer>` in the peer subcommand argument list of the `peer-dispatch` SSH command. For JSON-payload subcommands (`preflight-peer`, `restore-peer`, `cleanup-safety-peer`, `cleanup-scratch-peer`), the payload also carries a top-level `protocol_version` field. `backup-peer` carries it as the argv flag.
- `peer-dispatch` and each peer handler validate the version before reading or executing a request and before any state, repository, or target mutation. Missing, malformed, duplicate, or unsupported versions fail closed with exit code 2 and an actionable error naming the coordinator and peer versions and instructing the operator to rerun `fudgectl sync`. JSON peer responses echo `protocol_version`; the coordinator validates it before relying on a response.
- Compatibility rule: exact protocol-version equality in v1. There is no silent fallback and no N/N-1 compatibility window. Additive fields within the same version are allowed; any change to request/response semantics or required fields increments `protocol_version`.
- Upgrade ordering: `fudgectl sync` remains the single upgrade mechanism; upload the new `fudge` binary to every host and rerun `fudgectl sync` until exit 0 before relying on mutating operations. A partial sync leaves mixed versions, but every peer request then fails closed at the protocol boundary before mutation rather than executing an incompatible operation. Operators must not hand-edit binaries or rendered host files to force compatibility.
- Because old peers already reject unknown argv flags/arguments and new peers reject missing protocol versions, the flag on the peer-dispatch command provides fail-closed protection even before the JSON payload is parsed; the payload field is defense in depth and supports future request/response evolution.

## Consequences

- Mixed-version partial syncs fail closed cleanly with a clear remediation instead of silently misinterpreting requests or mutating targets.
- Operators must converge all hosts (`fudgectl sync` exit 0) before the next mutating backup/restore/prune/drill; rolling upgrades cannot run mixed-version mutating operations.
- Protocol bumps require an explicit code change and a coordinated sync; there is no compatibility shim to maintain.
- Peer-dispatch tests and contract tests can assert old-peer rejection (unknown flag) and new-peer rejection (missing/mismatched version) without needing to support cross-version behavior.

## Alternatives considered

- No protocol version field: rejected because mixed-version partial syncs could misparse payloads or mutate targets before failing.
- Semantic versioning with N/N-1 compatibility negotiation: rejected for v1 because it adds compatibility shims and test matrices for a single-binary sync mechanism; exact-match fail-closed is simpler and safer.
- A separate read-only version-handshake subcommand before every mutating peer call: rejected because adding `--protocol-version` to the existing peer-dispatch command already fails closed on old peers (unknown flag) and avoids an extra SSH round trip and subcommand surface.
- JSON-only version field without the argv flag: rejected because old peers ignore unknown JSON fields, so they would not fail closed before executing a request.
