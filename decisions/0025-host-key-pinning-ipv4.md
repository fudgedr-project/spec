# ADR-0025 — Host-key pinning, IPv4-only peer transport, restricted coordinator key

- **Status:** accepted
- **Supersedes:** ADR-0005, ADR-0011
- **Amended by:** 2026-12-25 — COORD-007, COORD-014 (coordinator-change coordinator-to-peer key rotation automated in sync); COORD-006, COORD-008, PROV-001 (capability-based host checks and Uncloud WireGuard IPv4 management address discovery); 2026-12-28 — COORD-007, PROV-011/015/018 (SSH transport hardening, key-type allowlist, strict host-key checking, agent-socket stripping, TOFU/repin fingerprinting, unreachable classification, hardened systemd units)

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

## Amendment (2026-12-27) — drill pins, ports, and fallback hosts

`[drill].host_key` may pin the standalone drill host with the same OpenSSH `known_hosts` syntax as `[hosts.*].host_key` and is included in `--allow-tofu` checks; live-target overlays shall not declare it and it is never used for live-target hosts. Host tokens accept hostnames, IPv4, IPv6, and `[host]:port`; wildcards, negation, hashed hosts, `@` markers, control characters, and invalid ports are rejected. Non-22 ports are written as `[host]:port`. When a configured line names a different host than the operator SSH target (for example a WireGuard IPv4 pin while the operator connects over a public hostname), pinned `known_hosts` emits entries for both the configured host and the port-qualified operator target.

## Amendment (2026-12-28) — SSH hardening and strict pinning

Every SSH invocation enforces `StrictHostKeyChecking=yes`, `ForwardAgent=no`, `ClearAllForwardings=yes`, and `ControlMaster=no`; `FUDGE_SSH_STRICT` no longer weakens strict host-key checking, and `SSH_AUTH_SOCK` is stripped unless `FUDGE_SSH_ALLOW_AGENT=1` is explicitly set. Host keys are restricted to `ssh-ed25519`, `ecdsa-sha2-nistp256`, and `rsa-sha2-512` (`ssh-rsa`/`ssh-dss` rejected). `fudgectl sync` fails closed on unpinned peer host keys unless `--allow-tofu` or `--repin-host-keys` is passed, in which case `ssh-keyscan` pins are accepted with SHA-256 fingerprint display. Coordinator key files and peer `authorized_keys` reject symlinks, with the coordinator private key and `authorized_keys` root-owned `root:root` mode `0600`; shared `/usr/local/bin` and `/etc/systemd/system` directories must be root-owned, non-symlink, and not group- or world-writable. `--forget-unreachable-host` treats only network, DNS, and timeout failures as unreachable; host-key and authentication failures fail closed.

## Alternatives considered

- Embedded SSH client with a trust store — rejected for v1 scope.
- Appending new host keys without removing old — rejected because rotation would leave stale trust.
