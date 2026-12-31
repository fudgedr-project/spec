# Provisioning requirements

Owns environment initialization, idempotent host reconciliation (`fudgectl init`, `fudgectl sync`), host namespace and systemd timer/unit installation, canonical schedule derivation, restic repo initialization, and Uncloud proto pinning. Config schema and merge rules live in [config.md](config.md); coordinator/peer SSH and firewall prerequisites in [coordination.md](coordination.md); secret rendering in [storage.md](storage.md); command flags in [cli.md](cli.md); Healthchecks checks in [operations.md](operations.md); backup execution in [backup.md](backup.md).

### PROV-001 — Validate prerequisites before initialization
**EARS:** When `fudgectl init` or `fudgectl sync` runs, the system shall perform a read-only preflight across all declared hosts before mutating any host: validate merged config/env (including the signing public key, trusted verification keys, compose declarations, and single-host live-target rules), verify the Linux kernel and operational systemd (PID 1 with `systemctl`) on every host including the drill host and live-target host, verify SSH root/passwordless sudo, verify architecture is amd64 or arm64, verify each production host's local uncloud machine name read from `/var/lib/uncloud/machine.json` equals its `[hosts.<name>]` key, verify uncloudd/socket, verify drill-host standalone isolation per DRL-001, verify live-target host isolation from production and drill hosts per CFG-024/DRL-001, and verify Docker presence/consent; any unmet prerequisite shall fail without mutating any host. After preflight passes, the mutation phase installs binaries, config, env, keys, Docker (with consent), and initializes restic; a mutation failure reports partial state and is resumable via init/sync.
**Verify:** unit, contract
**Stories:** US-001, US-002
**Decision:** ADR-0015, ADR-0025

### PROV-002 — Require root or passwordless sudo for host SSH
**EARS:** The system shall require each host SSH target to be root or to provide documented passwordless sudo.
**Verify:** contract
**Stories:** US-002
**Decision:** ADR-0025

### PROV-003 — Access Uncloud and Docker locally without `uc`
**EARS:** The fudge host binary shall run as root and access the Uncloud API over `/run/uncloud/api/uncloud.sock` and Docker over `/var/run/docker.sock`, without requiring the `uc` CLI on hosts.
**Verify:** contract
**Stories:** US-004, US-012
**Decision:** ADR-0001

### PROV-004 — Install fudge, restic, and config on production hosts during init
**EARS:** When `fudgectl init` runs, the system shall install pinned fudge and restic binaries and write the merged config and 0600 env file under `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/` on every production host.
**Verify:** contract
**Stories:** US-002
**Decision:** ADR-0001, ADR-0015

### PROV-005 — Bootstrap the drill host during init
**EARS:** When `fudgectl init` runs, the system shall bootstrap the drill host by verifying the Linux kernel and operational systemd (PID 1 with `systemctl`) and standalone isolation per DRL-001, installing pinned fudge and restic, and writing the merged config and 0600 env file under `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/`.
**Verify:** unit, contract
**Stories:** US-002, US-010
**Decision:** ADR-0023

### PROV-006 — Reject drill-host Docker install consent; require IaC-provisioned Docker
**EARS:** `[drill].install_docker = true` is deprecated and rejected by configuration validation; the rolling `get.docker.com` installer is not used. When Docker is absent on the drill host during `fudgectl init`, the system shall fail closed with the missing prerequisite and require operators to provision Docker via IaC.
**Verify:** unit, contract
**Stories:** US-002
**Decision:** ADR-0023

### PROV-007 — Reconcile drill host prerequisites during sync
**EARS:** When `fudgectl sync` reconciles the drill host, the system shall verify the Linux kernel and operational systemd (PID 1 with `systemctl`), standalone isolation per DRL-001, and Docker presence, and fail closed with the missing prerequisite; Docker installation is not performed by fudgedr per PROV-006.
**Verify:** unit, contract
**Stories:** US-003, US-010
**Decision:** ADR-0023

### PROV-008 — Initialize the restic repo idempotently via probe
**EARS:** When `fudgectl init` or `fudgectl sync` runs, the system shall initialize the restic repo on the coordinator via a `restic cat config` probe that distinguishes a missing repo from auth/network errors, using restic uploaded to the host so the operator needs no local restic.
**Verify:** contract
**Stories:** US-002, US-003, US-019
**Decision:** ADR-0024

### PROV-009 — Reconcile all declared hosts on sync
**EARS:** When `fudgectl sync` runs, the system shall reconcile every declared host, including the drill host, newly added hosts, and hosts whose SSH target changed, and converge timer/unit state idempotently per PROV-014. SSH connection or transport failures shall fail reconciliation and shall never be treated as missing remote files or absent timers. On failure, `fudgectl sync` shall return and persist partial per-host results for hosts already processed so the next sync resumes; removed or retargeted hosts are cleaned per PROV-015. Sync state shall be persisted as a signed JSON object at `<project>/<env>/state/sync.json` using conditional create (`If-None-Match: *`) on first write and `If-Match` CAS on updates; conditional-write conflicts shall fail closed without overwriting concurrent operator state. When the S3 object is absent, a legacy local `.fudgectl-state` file may be migrated once; a clean workstation with no local state shall load the signed S3 state and resume partial reconciliation, pending cleanup, and coordinator-rotation state.
**Verify:** unit, contract
**Stories:** US-003, US-018
**Decision:** ADR-0025

### PROV-010 — Ship config, env, and pinned binaries for host architecture
**EARS:** When `fudgectl sync` runs, the system shall ship the merged `fudge.toml` with operator-only fields stripped (`[drill].live_verify_command`, `[project].compose`, and the top-level `[compose]` table), rendered 0600 `fudge.env` per [storage.md](storage.md), and pinned fudge and restic binaries for the detected architecture, rejecting any architecture other than amd64 or arm64, with end-to-end SHA-256 and binary-version verification on every upload (never skipped when version metadata is absent); builds with the `release` build tag shall embed compiled-in SHA-256 digests for fudge and restic; for externally supplied binaries, `FUDGE_FUDGE_SHA256_<ARCH>` / `FUDGE_RESTIC_SHA256_<ARCH>` may override the compiled-in digests with a visible warning surfaced in reconcile results/doctor/stderr (never stdout JSON), and externally supplied binaries shall fail closed when no compiled-in digest or environment pin is present unless an explicit `--allow-unpinned-binary` opt-in or e2e build tag is used (neither applies to embedded payloads); mismatches are always rejected, and compose files are never shipped to hosts. `fudgectl` binaries built with the `release` build tag shall embed gzip-compressed pinned `fudge` and `restic` binaries for `linux/amd64` and `linux/arm64`; builds without the `release` build tag shall omit the embedded payload. Binary resolution shall select an explicit `FUDGE_FUDGE_BINARY[_<ARCH>]` / `FUDGE_RESTIC_BINARY[_<ARCH>]` path first, then the embedded payload, then a `fudge-linux-<arch>` / `restic-linux-<arch>` file in the directory containing the running `fudgectl` executable; builds with the `release` build tag shall not allow sibling files to shadow embedded payloads. Embedded payload selection shall verify decompressed bytes against the compiled-in SHA-256 pin before any upload and before doctor reports binary health, and shall verify the installed binary's reported version on the host after upload against the compiled-in expected version (`buildinfo.Version` for `fudge`, `PinnedResticVersion` for `restic`, compared after version normalization), failing closed on corrupt payloads, missing pins, or version mismatch; corrupt or pin-missing embedded payloads shall not fall back to sibling files. `FUDGE_FUDGE_SHA256_<ARCH>` / `FUDGE_RESTIC_SHA256_<ARCH>` and `FUDGE_VERSION` / `FUDGE_RESTIC_VERSION` overrides apply to externally supplied binaries; when an embedded payload is selected, an override that conflicts with the embedded pin or version shall fail closed with remediation to set an explicit binary path or unset the override, while matching values are accepted without warning. Existing override warnings apply to externally supplied binaries. Release artifacts and documentation shall include restic's BSD-2-Clause license notice. Every coordinator-to-peer peer-dispatch invocation shall carry the compiled-in coordinator-to-peer protocol version (`protocol_version`, initially 1) as a `--protocol-version <integer>` argument in the peer subcommand argument list of the SSH command and, for JSON-payload subcommands (`preflight-peer`, `restore-peer`, `cleanup-safety-peer`, `cleanup-scratch-peer`), as a top-level `protocol_version` field in the request payload; peer-dispatch and each peer handler shall reject missing, malformed, or unsupported protocol versions before executing the subcommand or mutating any state or target, and JSON peer responses shall echo `protocol_version`; exact protocol-version equality is required with no silent fallback, so a mixed-version partial `sync` fails closed cleanly with an actionable error naming both versions and instructing the operator to rerun `fudgectl sync` until all hosts converge.
**Verify:** unit, contract
**Stories:** US-003
**Decision:** ADR-0015, ADR-0033, ADR-0034

### PROV-011 — Replace only changed files during sync
**EARS:** `fudgectl sync` shall compare binary version/hash, config hash, and per-host rendered env hash and replace only changed files, and shall verify and repair root ownership and 0600/0700 modes on every sync even when content is unchanged. Before writing binaries or units it shall verify that shared `/usr/local/bin` and `/etc/systemd/system` directories exist or are created as root-owned `root:root` directories that are not symlinks and not group- or world-writable.
**Verify:** unit, contract
**Stories:** US-003
**Decision:** ADR-0001, ADR-0022

### PROV-012 — Use a per-project-env host namespace
**EARS:** The system shall use the collision-free host namespace `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/` and collision-free systemd units `fudge-<first16hex(sha256(project+"\x00"+env))>.service` and `fudge-<first16hex(sha256(project+"\x00"+env))>.timer`, supporting multiple projects and envs per host. Legacy unscoped units named `fudge-<project>-<env>.service`/`.timer` may be removed only when their unit contents reference this project/env's host namespace directory; unrelated units shall never be removed.
**Verify:** unit, contract
**Stories:** US-002, US-003, US-018
**Decision:** ADR-0001, ADR-0015

### PROV-013 — Install timer and unit on the coordinator only
**EARS:** `fudgectl sync` shall install the systemd timer and service only on the coordinator host of a production environment and install no timer on peers, the drill host, or a live drill context (`[drill] live_target = true`).
**Verify:** contract
**Stories:** US-003, US-004, US-018
**Decision:** ADR-0025, ADR-0017

### PROV-014 — Reconcile and reload systemd timer state
**EARS:** When a unit or schedule changes, `fudgectl sync` shall run `systemctl daemon-reload` and reload/enable/restart the timer; it shall also verify on every sync that the timer is enabled, loaded, and active and that no daemon reload is pending, and shall reload/enable/restart when that state is stale or a previous reload failed even when unit file contents are unchanged; when only config or binary content changes, it shall not restart the service because the timer invokes the binary each run.
**Verify:** unit, contract
**Stories:** US-003, US-004
**Decision:** ADR-0017

### PROV-015 — Remove project artifacts for removed hosts
**EARS:** When a host is removed from config, including when the drill host is replaced or a host's SSH target changes, `fudgectl sync` shall remove the prior target's current project timer/unit and `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/` directory, remove legacy unscoped project units only when their contents reference that host namespace directory, and remove peer SSH trust entries owned by this project/env, while leaving shared binaries and unrelated units in place. Cleanup shall use the root or passwordless-sudo capability resolved for that host, shall distinguish SSH connection/transport failures from missing files and fail closed rather than treating an unreachable host as cleaned, and shall persist the failed target in `PendingCleanup` if cleanup fails. A `PendingCleanup` failure shall not prevent `fudgectl sync` from reconciling surviving declared hosts or finalizing repository and Healthchecks state for them, but sync shall still exit nonzero until the pending target is cleaned or explicitly forgotten. Pending cleanup and coordinator-rotation state shall be persisted in signed `state/sync.json` so a subsequent sync from any operator workstation resumes cleanup and rotation. `fudgectl sync --forget-unreachable-host <machine>` (repeatable) shall require mutation confirmation (`--yes` or an interactive TTY), reject `--dry-run`, accept only a machine currently in `PendingCleanup` that is no longer declared in config, and attempt cleanup first: reachable hosts shall be cleaned normally and never recorded as forgotten, and a host whose cleanup fails for a non-transport reason shall remain pending and fail the sync. Only when a pending target remains unreachable — an SSH connection/transport failure including SSH exit 255 before the remote cleanup command runs, and not a remote command, sudo, unit, or peer-trust cleanup failure — may sync remove it from `PendingCleanup` under CAS on the signed sync state, emit an audit note in human and JSON sync output, and print a mandatory credential-rotation checklist; the audit note is emitted only when a pending entry is actually removed. Only network, DNS, and timeout failures count as unreachable; host-key verification and authentication failures are not transport failures and shall fail closed rather than forget the host.
**Verify:** unit, contract
**Stories:** US-003, US-018
**Decision:** ADR-0001

### PROV-016 — Report manual host prerequisites without changing policy
**EARS:** `fudgectl sync` shall report manual operator SSH host-key and firewall prerequisites and shall never change firewall or sshd policy; fudge-managed coordinator key and pinned `known_hosts` updates are performed per COORD-007 and reported.
**Verify:** contract
**Stories:** US-003, US-019
**Decision:** ADR-0025

### PROV-017 — Derive timer cadence from the canonical schedule
**EARS:** The system shall derive systemd `OnCalendar=` from the canonical schedule expression per CFG-019/ADR-0017.
**Verify:** unit, contract
**Stories:** US-004, US-017
**Decision:** ADR-0017

### PROV-018 — Install the schedule as a root systemd timer
**EARS:** For production environments, the system shall install the schedule as a root systemd timer with `Persistent=true` gated by host readiness/min-uptime, `RandomizedDelaySec`, `TimeoutStartSec`, and `KillMode=control-group`, with the unit loading `EnvironmentFile=/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/fudge.env` and applying `UMask=0077`, `NoNewPrivileges=yes`, `PrivateTmp=yes`, `ProtectHome=read-only`, and a bounded `CapabilityBoundingSet=` (`CAP_CHOWN CAP_DAC_OVERRIDE CAP_DAC_READ_SEARCH CAP_FOWNER CAP_KILL CAP_SETGID CAP_SETUID CAP_SYS_CHROOT`); `ProtectHome=read-only` preserves read access to the coordinator-to-peer SSH key under `/root/.ssh`.
**Verify:** contract
**Stories:** US-004
**Decision:** ADR-0017

### PROV-019 — Pin and verify the Uncloud API proto/client version
**EARS:** The Uncloud API proto/client major.minor version shall be compiled into the `fudge` and `fudgectl` binaries; init and sync preflight and doctor shall verify compatibility with each host's `uncloudd` version and fail on missing or incompatible versions.
**Verify:** contract
**Stories:** US-002, US-003, US-012
**Decision:** ADR-0025

## Non-normative clarifications

The pinned Docker version and uncloudd major.minor pin are compiled constants; the timer service `ExecStartPre` gates on the uncloud socket and host uptime ≥120s; `fudgectl sync` validates config, compose, secrets, and all host preflights fail-closed the same way as `init`.

Coordinator-to-peer protocol versioning (PROV-010, ADR-0033): `fudge` compiles a single integer `protocol_version` (initially `1`). Every coordinator-to-peer peer-dispatch command carries `--protocol-version <n>` in the peer subcommand argument list; `backup-peer` carries it as an argv flag, and the JSON-payload subcommands (`preflight-peer`, `restore-peer`, `cleanup-safety-peer`, `cleanup-scratch-peer`) also carry a top-level `protocol_version` field in the request payload. `peer-dispatch` validates the flag and payload field before dispatch, peer handlers reject missing/malformed/mismatched versions before any state or target mutation, and JSON responses echo `protocol_version`. Exact equality is required in v1; there is no silent fallback or N/N-1 compatibility window. Because `fudgectl sync` uploads binaries per host, a partial sync can leave mixed versions; the protocol boundary makes those requests fail closed before mutation (old peers reject the unknown flag/argument, new peers reject the missing/mismatched version). Rerun `fudgectl --env <env> sync` until exit 0 before relying on mutating operations, and never hand-edit rendered binaries/config on a host to force compatibility.
