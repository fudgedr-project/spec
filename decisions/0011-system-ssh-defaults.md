# ADR-0011 — System SSH defaults with manual firewall/key lifecycle (accepted risk)

- **Status:** superseded by ADR-0025
- **Supersedes:** —

## Context

The operator already manages SSH access and host firewalls. Embedding SSH configuration or managing firewall policy would duplicate existing operational tooling.

## Decision

- `fudgectl` uses system `ssh`/`scp` with the operator's config and agent.
- Host-key pinning and firewall rules are operator responsibilities; residual TOFU/MITM and firewall drift risks are documented, and doctor verifies reachability where possible.
- Coordinator→peer uses a dedicated key and pinned peer host keys installed by `fudgectl init`; key rotation is manual.

## Consequences

- No SSH library or key management layer in fudgectl.
- Reachability and host-key trust depend on operator configuration; doctor reports issues but does not enforce policy.

## Alternatives considered

- Embedded SSH client with pinned keys — rejected: duplicates system SSH and complicates agent/config handling.
- Automated firewall management — rejected: risks changing host policy silently.
