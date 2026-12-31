# Coordination requirements

Owns coordinator and peer roles, the `fudgectl`-to-coordinator invocation path, explicit coordinator selection, wireguard-mesh SSH reachability, firewall prerequisites, machine-name resolution, config distribution semantics, cluster resizing, coordinator change, and restore destination host authority. Host sync mechanics and timer installation live in [provisioning.md](provisioning.md); lease and quiesce in [safety.md](safety.md); backup flow in [backup.md](backup.md); restore flow in [restore.md](restore.md); doctor checks in [operations.md](operations.md).

### COORD-001 — Select the coordinator explicitly from config
**EARS:** The system shall select the coordinator exclusively from the explicit `[project] coordinator` uncloud machine name in env config, validated against the cluster and declared in `[hosts.<coordinator>]`, with no implicit first-host default; every production `[hosts.*]` host must exist in the declared uncloud context. The standalone drill host and live-target hosts are validated per their own config/context per DRL-001 and CFG-014/CFG-024.
**Verify:** unit, contract
**Stories:** US-001, US-002
**Decision:** ADR-0025

### COORD-002 — Give the coordinator ownership of cluster-mutating orchestration
**EARS:** The production coordinator fudge shall own cluster-mutating production orchestration: backup, restore/recover, quiesce, validation, S3 lease, signed run records, and crash cleanup; the live drill context's coordinator owns live drill orchestration per [drills.md](drills.md).
**Verify:** contract
**Stories:** US-004, US-007, US-011, US-016
**Decision:** ADR-0025

### COORD-003 — Restrict peers to assigned steps over SSH
**EARS:** A peer fudge shall execute only its assigned dump/restore steps over SSH from the coordinator, shall not coordinate cluster operations, and shall have no timer.
**Verify:** contract
**Stories:** US-004, US-007
**Decision:** ADR-0025

### COORD-004 — Invoke the coordinator for mutating commands
**EARS:** `fudgectl` shall invoke the target environment's coordinator fudge over SSH for backup, restore, recover, prune, and `repo rotate-key` repository key add/remove operations (passing any transient role restic password only on SSH stdin, never argv), invoke the live drill context's coordinator fudge over SSH for live drill, and orchestrate offline drills directly against the standalone drill host.
**Verify:** contract
**Stories:** US-004, US-005, US-007, US-008, US-009, US-010, US-011, US-019
**Decision:** ADR-0025, ADR-0032

### COORD-005 — Verify coordinator identity before mutating
**EARS:** When a coordinator fudge starts a mutating operation, it shall verify its local uncloud machine name equals the configured coordinator, and a peer shall refuse standalone mutating runs.
**Verify:** contract
**Stories:** US-004, US-016
**Decision:** ADR-0025

### COORD-006 — Reach peers over the Uncloud wireguard mesh
**EARS:** The coordinator shall reach peers over the Uncloud wireguard mesh using each peer's Uncloud WireGuard IPv4 management address — the first host address of the machine's IPv4 /24 subnet — only in v1, requiring no public ports; IPv6 `fdcc::` fallback is unsupported, and missing, malformed, non-IPv4, or non-/24 subnets fail closed.
**Verify:** unit, contract, e2e
**Stories:** US-002, US-003, US-018
**Decision:** ADR-0025

### COORD-007 — Install and pin a dedicated coordinator-to-peer SSH key
**EARS:** When `fudgectl init` runs, the system shall generate and install a dedicated coordinator-to-peer SSH key at `/root/.ssh/fudge_<EnvKey>_ed25519` with public key comment `fudge-<EnvKey>` and pin peer host keys at `/root/.ssh/fudge_<EnvKey>_known_hosts` over the wireguard mesh, where `<EnvKey>` is `config.EnvKey(project, env)`; when `[hosts.<peer>].host_key` or `[drill].host_key` is configured it shall pin exactly that key (validating OpenSSH `known_hosts` host tokens, formatting non-22 ports as `[host]:port`, and emitting fallback entries for the operator SSH host when the configured host differs, such as a WireGuard IPv4 pin) and replace prior fudge-managed `known_hosts` entries for that target. When any declared `[hosts.<name>].host_key` or a declared standalone drill host's `[drill].host_key` is unset, `fudgectl init` shall fail closed as a usage error unless `--allow-tofu` is passed; with `--allow-tofu`, absent peer pins may be established with `ssh-keyscan` (TOFU) and `fudgectl sync` shall emit a warning and doctor shall report the TOFU warning. `fudgectl sync` shall migrate legacy unscoped coordinator key paths `/root/.ssh/fudge_<project>-<env>_ed25519` and `/root/.ssh/fudge_<project>-<env>_known_hosts`, and legacy peer `authorized_keys` comments `fudge-<project>-<env>`, to the EnvKey-derived paths and comment without rotating key material or losing pinned host keys. The coordinator key in peer `authorized_keys` shall be restricted with `restrict,from="<coordinator IPv4>"`, where `<coordinator IPv4>` is the first host address of the coordinator machine's Uncloud IPv4 /24 subnet (failing closed when missing, malformed, non-IPv4, or non-/24), and old fudge coordinator keys for the project/env shall be removed. When `[project].coordinator` changes and `fudgectl sync` runs, sync shall generate a fresh coordinator-to-peer key on the new coordinator without destroying the old key first, install the new restricted key alongside existing peer entries, verify coordinator-to-peer reachability, then remove prior fudge coordinator key entries from every peer; sync shall preserve existing pinned peer host keys and use `ssh-keyscan` only when no pin exists (or when `--repin-host-keys` or configured `host_key` requests replacement). Rotation shall be idempotent and resumable after a partial sync failure, and the coordinator-loss runbook shall document the change. SSH transport shall always enforce `StrictHostKeyChecking=yes`, `ForwardAgent=no`, `ClearAllForwardings=yes`, and `ControlMaster=no`; `FUDGE_SSH_STRICT` shall not weaken strict host-key checking, and `SSH_AUTH_SOCK` shall be stripped from SSH child environments unless the operator explicitly sets `FUDGE_SSH_ALLOW_AGENT=1`. Pinned or scanned host keys shall be restricted to `ssh-ed25519`, `ecdsa-sha2-nistp256`, and `rsa-sha2-512` (rejecting `ssh-rsa`, `ssh-dss`, and other key types). `fudgectl sync` shall fail closed when a peer host key is unpinned unless `--allow-tofu` or `--repin-host-keys` is passed, in which case `ssh-keyscan` pins are accepted with SHA-256 fingerprint display. Coordinator key files shall reject symlinks and the private key shall be root-owned `root:root` mode `0600`; peer `authorized_keys` shall reject symlinks and be root-owned `root:root` mode `0600` when present, and sync shall verify that shared `/usr/local/bin` and `/etc/systemd/system` directories are root-owned, non-symlink, and not group- or world-writable.
**Verify:** unit, contract
**Stories:** US-002, US-019
**Decision:** ADR-0025

### COORD-008 — Resolve host identity by uncloud machine name
**EARS:** The system shall treat the uncloud machine name as host identity, and the coordinator shall resolve peer machine names to their Uncloud WireGuard IPv4 management address at runtime via local uncloud gRPC.
**Verify:** unit, contract
**Stories:** US-004, US-007
**Decision:** ADR-0025

### COORD-009 — Treat tcp/22 on the `uncloud` interface as a manual prerequisite
**EARS:** Where a host firewall is configured, it shall allow TCP/22 on the `uncloud` interface as a manual operator prerequisite, and fudge shall not alter firewall policy.
**Verify:** contract
**Stories:** US-002, US-019
**Decision:** ADR-0025

### COORD-010 — Verify coordinator-to-peer reachability before relying on it
**EARS:** The system shall verify coordinator-to-peer reachability during init and doctor before relying on it.
**Verify:** contract
**Stories:** US-002, US-003, US-012
**Decision:** ADR-0025

### COORD-011 — Restrict each host fudge to its assigned components
**EARS:** The coordinator shall use the full merged config for the peer list, and each host fudge shall execute only components assigned to its own machine name.
**Verify:** contract
**Stories:** US-003, US-004
**Decision:** ADR-0018

### COORD-012 — Perform no runtime auto-discovery of placement
**EARS:** The system shall not perform runtime auto-discovery of component placement; component host assignments shall come solely from config.
**Verify:** unit, contract
**Stories:** US-004, US-012
**Decision:** ADR-0018

### COORD-013 — Reconcile cluster resizing via config and sync
**EARS:** When the cluster is resized, the system shall reconcile updated env config (hosts, coordinator, component host assignments, aliases) via `fudgectl sync` and map restores via current config and aliases.
**Verify:** contract, e2e
**Stories:** US-003, US-007, US-018
**Decision:** ADR-0018

### COORD-014 — Move the timer and state handling on coordinator change
**EARS:** When the coordinator changes, `fudgectl sync` shall install the timer on the new coordinator and remove it from the old, rotate the coordinator-to-peer SSH key per COORD-007 idempotently, and preserve lease and run-record state; sync shall persist the new coordinator in sync state only after key rotation succeeds, so a failed rotation is resumed on the next sync. The coordinator-loss runbook shall cover planned and unplanned coordinator changes.
**Verify:** unit, contract
**Stories:** US-003, US-018
**Decision:** ADR-0025

### COORD-015 — Make current config the restore destination authority
**EARS:** The system shall treat current config as restore destination authority, where component host assignment decides the target host and the snapshot host tag is source metadata only, so host moves and cluster resizing require no host mapping.
**Verify:** unit, contract
**Stories:** US-007, US-009, US-018
**Decision:** ADR-0018

## Non-normative clarifications

The coordinator must appear in `[hosts.*]` and all production `[hosts.*]` hosts must exist in the declared uncloud context; the standalone drill host and live-target hosts are validated per their own config/context; unreachable coordinator/peer operations are bounded by SAF-013 deadlines and abort to cleanup.
