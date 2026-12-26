# ADR-0025 — Host-key pinning, IPv4-only peer transport, restricted coordinator key

- **Status:** accepted
- **Supersedes:** ADR-0005, ADR-0011
- **Amended by:** 2026-12-25 — COORD-007, COORD-014 (coordinator-change coordinator-to-peer key rotation automated in sync); COORD-006, COORD-008, PROV-001 (capability-based host checks and Uncloud WireGuard IPv4 management address discovery)

## Context

Peer host keys were pinned via unauthenticated `ssh-keyscan` and stale keys were retained; IPv6 fallback was specified but not implemented; coordinator keys in `authorized_keys` were unrestricted.

## Decision

- Peer transport uses each machine's Uncloud WireGuard IPv4 management address (first host address of its IPv4 /24 subnet) only in v1; missing, malformed, non-IPv4, or non-/24 subnets fail closed.
- Operators may pin `[hosts.<peer>].host_key`; when set, sync pins exactly that key and replaces stale fudge-managed `known_hosts` entries for the peer. When unset, `ssh-keyscan` may be used with a doctor TOFU warning.
- Peer `authorized_keys` gets `restrict,from="<coordinator IPv4>"` and removes prior fudge coordinator keys for the project/env.
- Firewall prerequisites and manual operator-initiated key rotation remain documented; coordinator-change rotation is automated by sync per COORD-007 and COORD-014.

## Consequences

- Pinned deployments avoid TOFU for peers.
- IPv6-only clusters are unsupported in v1.

## Alternatives considered

- Embedded SSH client with a trust store — rejected for v1 scope.
- Appending new host keys without removing old — rejected because rotation would leave stale trust.
