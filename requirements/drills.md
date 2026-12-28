# Drills requirements

This file owns offline drill, live drill, drill markers, and drill SLA behavior. Drill host provisioning and systemd setup belong to [provisioning.md](provisioning.md); lease and failure semantics to [safety.md](safety.md); marker storage layout, run-record eligibility, and signing to [storage.md](storage.md); driver checks to [drivers.md](drivers.md); CLI surface to [cli.md](cli.md).

### DRL-001 — Dedicated standalone drill host
**EARS:** The drill host shall be a dedicated standalone host outside the production uncloud cluster, declared by a direct SSH target (`[drill].host`) that is distinct from every production `[hosts.*]` SSH target and every live drill context host SSH target and validated with the same SSH-target syntax rules as CFG-010, with optional operator-pinned `[drill].host_key` using CFG-010 `known_hosts` syntax and included in `--allow-tofu` checks, with no uncloud API socket (`/run/uncloud/api/uncloud.sock`) and no production machine name (`/var/lib/uncloud/machine.json` absent or not matching any production machine). `fudgectl` shall validate this isolation during init/sync preflight (PROV-001, PROV-005, PROV-007) and doctor host checks (OPS-012), failing closed when the drill host is unreachable, duplicates a production or live-target SSH target, or exposes an uncloud socket or production machine identity.
**Verify:** unit, contract
**Stories:** US-010
**Decision:** ADR-0023

### DRL-002 — Offline drill acquires lease and invokes offline mode
**EARS:** When `fudgectl drill offline` runs, `fudgectl` shall acquire and heartbeat the S3 project lease per [safety.md](safety.md), invoke the drill host's fudge offline-drill mode over SSH, and release the lease on all paths.
**Verify:** contract, e2e
**Stories:** US-010
**Decision:** ADR-0023

### DRL-003 — Offline mode restores into scratch resources without uncloud
**EARS:** While running in offline-drill mode, fudge shall not call the uncloud API or quiesce, and shall restore the selected or latest committed, verified run read-only without repository writes (all read-only restic operations pass `--no-lock`) using recorded metadata and verification manifests into invocation-scoped resources: Docker labels `fudge.drill=<invocation-id>`, `fudge.drill.invocation=<invocation-id>`, `fudge.drill.owner=fudgedr`, and `fudge.drill.created=<RFC3339>`, scratch directory `<scratch-root>/<invocation-id>/` with a `.fudge-drill-owner` marker, and throwaway containers/volumes named with the invocation ID. It shall never use unscoped labels or shared paths.
**Verify:** contract, e2e
**Stories:** US-010
**Decision:** ADR-0023

### DRL-004 — Offline drill runs per-driver checks
**EARS:** The offline drill shall run per-driver checks covering restore exit status and verification-manifest comparison per [drivers.md](drivers.md) (tables, row counts, and objects for databases; file count, bytes, and tree hash for volumes and paths).
**Verify:** e2e
**Stories:** US-010
**Decision:** ADR-0020, ADR-0030

### DRL-005 — Offline drill cleans up scratch resources on all paths
**EARS:** The offline drill shall clean up only resources labeled with its invocation ID and its own invocation directory on success, failure, and signal. Stale cleanup may remove only resources whose invocation ID is older than 24 hours and whose ownership is proven by a fudgedr marker/label recorded under `<scratch-root>/<invocation-id>/`; cleanup shall validate paths as direct children of the scratch root, reject symlinks, non-directories, path traversal, and mismatched invocation/run IDs, and shall never remove the scratch root or unowned/ambiguous entries, and concurrent drills shall not delete each other's resources.
**Verify:** contract, e2e
**Stories:** US-010
**Decision:** ADR-0023

### DRL-006 — Offline drill leaves production untouched
**EARS:** The offline drill shall perform a data-only restore with driver checks and no app deployment on the drill host, leaving production untouched.
**Verify:** e2e
**Stories:** US-010
**Decision:** ADR-0023

### DRL-007 — Live drill targets declared non-production context
**EARS:** The live drill shall restore only into the declared non-production uncloud context `[drill] live_context` and shall never restore into production; the live drill context env overlay declares `[drill] live_target = true` and has no fudgedr backup timer or service installed.
**Verify:** contract, e2e
**Stories:** US-011
**Decision:** ADR-0023

### DRL-008 — Coordinator refuses production live-drill target
**EARS:** If `[drill] live_context` equals the production `uncloud_context` or is unset, then `fudgectl drill live` shall refuse the drill; the target coordinator fudge shall refuse if its local context does not match the live context passed by `fudgectl`.
**Verify:** contract
**Stories:** US-011
**Decision:** ADR-0023

### DRL-009 — Live drill orchestration flow
**EARS:** The live drill shall use the live drill context's own env overlay and single host (multi-host live targets rejected per CFG-024): `fudgectl` shall invoke the live drill context's coordinator fudge over SSH and pass the production project/env and run ID; that coordinator shall fail closed immediately when the production lease `<project>/<env>/locks/lease.json` is active, acquire and heartbeat the live control lease `<project>/<env>/live/<target-env>/locks/lease.json` per [safety.md](safety.md), re-read the production lease after acquiring the live control lease, and release the live control lease and fail with lease-held on any active production lease (a production lease is active only when `expires_at` is later than S3 server time; malformed or unreadable production lease objects fail closed), then persist live-drill quiesce state and pending result under the live control namespace `<project>/<env>/live/<target-env>/` (never production `state/`), verify its local uncloud context matches `[drill] live_context`, quiesce-stop the target context, stage-and-swap restore the selected or latest committed, verified production run read-only without repository writes (all read-only restic operations pass `--no-lock`) using the target config and aliases, run per-driver checks, quiesce-start the target context per [safety.md](safety.md) on success or pre-mutation cleanup per SAF-010 on failure; peer restores receive explicit `--read-only` and use `--no-lock`; production remains untouched.
**Verify:** e2e
**Stories:** US-011
**Decision:** ADR-0023, ADR-0021

### DRL-010 — Live drill proves data restoration with optional operator verification
**EARS:** The live drill shall prove data restoration into a real application context and shall not verify app boot, migrations, or ingress by default; those remain operator or IaC responsibility. When the production `[drill].live_verify_command` is configured (CFG-014), after a successful live drill data restore and target quiesce start the operator shall execute it locally — never on the live-target host and never from live-target configuration — before writing the signed drill marker, with a 90-second timeout also bounded by the remaining live drill deadline and a minimal environment containing only the inherited allowlisted variables (`PATH`, `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `LC_CTYPE`, `XDG_*` when present) plus `FUDGE_PROJECT`, `FUDGE_ENV`, `FUDGE_LIVE_CONTEXT`, `FUDGE_LIVE_TARGET_HOST`, and `FUDGE_LIVE_RUN_ID`, with no other inherited variables (never signing private keys, S3 credentials, restic passwords, Healthchecks keys, or unrelated secrets). The command shall run in its own process group with captured output bounded to the last 4 KiB and redacted per STO-021; its process group shall be killed and reaped on both timeout and normal exit (without waiting on background children holding output pipes), and untrusted live-target result fields shall be bounded (counts, string sizes, run-ID format/length, total payload) before executing the hook or signing a marker while trusted operator hook output retains its 4 KiB tail. A zero exit status shall append a passing check result for component `live-verify` and driver `command` with bounded redacted output detail; a non-zero exit, execution error, or timeout shall mark verification failed, append an error, fail the attempt with a failure marker, and exit nonzero without sending a rejection ack that triggers target post-mutation cleanup or stopping restored target services. The target finalize-ack wait shall cover the 90-second hook timeout plus a 2-minute marker-write margin. When recovering a matching pending live drill result after a lost finalize handshake, the operator shall execute `live_verify_command` again before writing the recovered marker; operators must ensure the command is idempotent or side-effect-safe because recovery can re-execute it. The operator shall reject a target-reported run ID that is empty or differs from a concrete operator-resolved run ID before executing the hook or writing the marker. A finalize-ack timeout remains a target post-mutation failure per SAF-017. Absent `live_verify_command` preserves data-only live drill behavior; offline drills and recover are unaffected.
**Verify:** unit, contract, e2e
**Stories:** US-011
**Decision:** ADR-0020, ADR-0030, ADR-0031

### DRL-011 — Signed drill marker after every attempt
**EARS:** When any non-dry-run offline or live drill attempt completes or fails — including lease contention, target-context verification failure, SSH/preflight failure, and pre- or post-mutation failure — `fudgectl` shall write a signed drill marker to `<project>/<env>/drills/offline/latest.json` or `<project>/<env>/drills/live/latest.json` recording a non-empty run ID (the requested run, the resolved latest eligible run, or the placeholder `unknown` when no run can be resolved), timestamp, result, error reason, target host, verification summary, last attempt and result, and last success. Marker signatures shall verify against the configured primary or trusted verification keys per STO-007. Marker-write failures shall be surfaced to the operator instead of discarded. Existing malformed or signature-invalid markers shall fail closed without replacing `latest.json` or resetting `last_success` unless `--repair-marker` is passed; with `--repair-marker`, the invalid marker shall be archived under `drills/<kind>/archive/<id>.json` before ETag-CAS replacement, with a warning and `Repaired` indication; a valid prior marker may be replaced by ETag-CAS while preserving last-success history. A failure overwrite for the same live attempt ID shall clear `last_success` when it pointed at that attempt. When the signing private key is unavailable, no marker shall be written (never an unsigned marker); the attempt shall still exit nonzero, send a `/fail` ping per [operations.md](operations.md), and doctor shall report the missing or overdue marker per DRL-012. Dry-run attempts write no marker. When `live_verify_command` executed for a live drill attempt (DRL-010), the verification summary shall include the `live-verify` check result; a hook failure shall produce a failure marker with verification marked failed, error detail, and shall not update `last_success` to the failed attempt (clearing it only when it pointed at that attempt per the existing failure-overwrite rule), and hook output in the check detail and error shall be redacted and bounded to at most 4 KiB. Markers shall bound copied untrusted live-target fields and total size so a compromised live-target cannot create an unreadable marker; existing valid markers remain readable without new load-time caps, and oversized/invalid untrusted results produce a bounded signed failure marker.
**Verify:** unit, contract, e2e
**Stories:** US-010, US-011
**Decision:** ADR-0003, ADR-0031

### DRL-012 — Doctor enforces drill SLA
**EARS:** `fudgectl doctor` shall verify drill marker signatures against the configured primary or trusted verification keys per [storage.md](storage.md), report malformed/invalid markers and archives, compare the last successful offline and live drill timestamps against the configured drill cadence and grace, fail when a drill is overdue or when a required marker is missing because the signing key was unavailable (per DRL-011), and warn when a cadence is disabled.
**Verify:** contract, e2e
**Stories:** US-012
**Decision:** ADR-0017

### DRL-013 — Live drill context pins the production verification key
**EARS:** The live drill context configuration shall pin the same `[signing] public_key` and `[s3]` endpoint/bucket as production and reference the production restic repo read-only; its credentials shall conform to STO-022 and shall not grant production state, production probe-namespace, or production lock writes/deletes; they may read the exact production lease object for mutual exclusion and write/delete the live control namespace including its own lease and live probes. The live drill target coordinator shall verify the identity handoff fields (source project/env, production context, live context, S3 endpoint/bucket, signing public key, and production machine list) at run time before touching the target context.
**Verify:** contract
**Stories:** US-011
**Decision:** ADR-0023, ADR-0003

## Non-normative clarifications

Drill markers include an explicit error reason field and a non-empty run ID (`unknown` placeholder when no run can be resolved). When the signing key is unavailable, no marker is written (never unsigned); the attempt exits nonzero, sends `/fail`, and doctor reports the missing/overdue marker. Drill host isolation requires a distinct standalone drill host and live-target host; Tier 3 live requires a 4-host group (TST-003). Live-drill control state, pending results, and the live control lease live only under `<project>/<env>/live/<target-env>/`; the live target coordinator checks the production lease for exclusion without writing or deleting it, and replaying tombstones/markers is accepted residual risk documented in [risks.md](../risks.md).
