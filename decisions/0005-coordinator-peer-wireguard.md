# ADR-0005 — Coordinator orchestrates peers over uncloud WireGuard SSH; explicit coordinator

- **Status:** superseded by ADR-0025
- **Supersedes:** —

## Context

Project data can span host servers, and quiesce via the uncloud API is cluster-wide. Hosts must coordinate without exposing public ports or relying on implicit topology.

## Decision

- The coordinator is chosen explicitly by `[project].coordinator = "<machine>"` (an uncloud machine name) and validated against the cluster; no implicit first host.
- The coordinator reaches peers over the uncloud WireGuard mesh at `10.210.N.1` (or the `fdcc::` management IPv6) using SSH.
- `fudgectl init` installs a dedicated coordinator→peer SSH key and pins peer host keys; key rotation is manual.
- Allowing TCP/22 on the `uncloud` interface is a manual firewall prerequisite; doctor verifies reachability where possible.
- Coordinator resolves peer machine names to addresses at runtime via local uncloud gRPC; no runtime auto-discovery of component placement.

## Consequences

- No public SSH exposure for coordinator→peer traffic.
- Coordinator changes are handled by `fudgectl sync` moving the timer; SSH key/authorized_keys updates remain manual.
- Resizing the cluster requires updating env config and running sync.

## Alternatives considered

- Implicit first host as coordinator — rejected: fragile under resizing/failover.
- Central controller service — rejected: extra infrastructure.
- Remote execution through the uncloud API only — rejected: uncloud API does not provide host command execution.
