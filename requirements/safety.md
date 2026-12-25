# Safety requirements

This file owns S3 lease fencing, quiesce stop/start behavior, persisted quiesce state, failure, crash, and timeout handling, detached cleanup, and restore/live-drill failure semantics. Restore staging and swap mechanics belong to [restore.md](restore.md); driver checks to [drivers.md](drivers.md); config schema to [config.md](config.md); backup and retention flow to [backup.md](backup.md); CLI surface to [cli.md](cli.md).

### SAF-001 — Conditional-create S3 lease
**EARS:** The lease holder shall acquire the project lease using conditional create (`If-None-Match: *`) with owner, run ID, monotonic generation, and configurable TTL, failing fast on contention; production backup, restore, recover, and prune use `<project>/<env>/locks/lease.json`, while the live drill context's coordinator uses the live control lease `<project>/<env>/live/<target-env>/locks/lease.json` and verifies the production lease is not active before starting; `fudgectl` holds the production lease for offline drill. Lease acquisition for production/live mutual exclusion shall be two-phase: acquire the caller's lease, re-read the peer namespace lease (live control for production runs, production for live drills), and if the peer is active apply a deterministic tie-break using acquisition timestamps (earlier acquisition wins; equal timestamps favor production over live). The loser releases its own lease and fails with lease-held; the winner re-verifies its own lease (owner, run ID, ETag) and fails closed if it was expired or taken over. Hosts persist the operator-resolved `[drill].live_target_env` in merged config and fail closed when `live_context` is configured but unresolved.
**Verify:** unit, contract
**Stories:** US-004, US-016
**Decision:** ADR-0019

### SAF-002 — Lease heartbeat and expired takeover
**EARS:** While an operation holds the lease, the lease holder shall renew it with a conditional write (`If-Match` current lease ETag) at an interval of at most TTL/3 (default TTL 15m, default heartbeat 5m; minimum configured TTL 2m), updating `heartbeat_at`/`expires_at` (RFC3339Nano timestamps) and retaining the new ETag; an expired lease may be taken over using a conditional write against the observed expired lease ETag, incrementing the persisted lease generation. Lease TTL comparisons shall be anchored to the S3 endpoint `Date` header so host clock skew cannot extend or shorten expiry. Precondition/lease-loss errors shall immediately cancel the operation context and surface the lease error so the operation aborts to cleanup; transient transport or 5xx errors shall be retried with bounded exponential backoff until the remaining lease lifetime reaches the TTL/3 safety margin, and only then cancel and surface the last error. Detached cleanup shall adopt the lease by owner/run ID and heartbeat it during cleanup, stopping heartbeat before the final state write and release; stopping heartbeat shall also release the derived operation context canceler.
**Verify:** unit, contract
**Stories:** US-016
**Decision:** ADR-0019

### SAF-003 — Lease ownership fencing
**EARS:** The lease holder shall verify lease ownership and current ETag before quiesce stop/start, peer dispatch, repository mutation (including restic init/ensure and prune), target mutation, every quiesce-state read-modify-write, commit, cleanup state write, and release, and shall abort to cleanup when ownership is lost. Cleanup shall require a non-empty lease owner and run ID and an available S3 store, fail closed when the handle is missing, and re-read the current lease before each state write and release; cleanup release shall verify owner/run ID and delete with the freshly re-read current ETag (allowing release of its own expired lease; a takeover changes the ETag and fails the precondition). Quiesce start during cleanup or stale recovery shall fail closed when re-reading `locks/lease.json` shows the lease is absent, expired, owned by a different owner/run ID, or has a changed generation; services shall not be started in that case and lease loss shall be reported. Quiesce stop shall verify that all targeted non-hook service containers are stopped before any target mutation begins. Post-mutation failure cleanup shall stop services only after verifying current lease ownership; if ownership cannot be verified, it shall skip the stop, report lease loss, and leave the failure lifecycle recorded. Stop requests shall use the configured `[quiesce].stop_grace` and treat containers stuck in `Restarting` as fail-fast errors rather than silently ignoring them. Lease release shall verify owner/run ID and generation and delete only with the snapshot ETag obtained when the lease was acquired or last heartbeated, so a stale handle cannot delete a taken-over lease. Lease objects carry a monotonic generation token incremented on takeover; persisted quiesce state, pending live-drill results, and peer dispatch requests record `lease_generation` and verify it before acting. A residual check-then-act window remains for target mutations between verification and mutation and is documented in [risks.md](../risks.md).
**Verify:** unit, contract
**Stories:** US-016
**Decision:** ADR-0019

### SAF-004 — Lease covers all mutating operations
**EARS:** The system shall acquire the lease before any quiesce and hold it for backup (scheduled and adhoc), restore, recover, live drill, prune, and offline drill. Lease acquisition, expiry, takeover, heartbeat verification, and release anchor TTL comparisons to the S3 `Date` header; hosts shall still run NTP or chrony for timestamp ordering, and doctor and preflight shall fail closed on clock skew greater than 30 seconds against the S3 `Date` header and warn when NTP is unavailable.
**Verify:** contract
**Stories:** US-004, US-007, US-008, US-010, US-011, US-015
**Decision:** ADR-0019

### SAF-005 — Quiesce stops only named services
**EARS:** Quiesce shall stop only the non-hook containers of services named in the quiesce array, leaving unnamed datastores running so drivers can dump them. Hook/pre-deploy/init containers shall never be started, stopped, waited on, or treated as service replicas by quiesce, container resolution, or volume quiesce checks.
**Verify:** contract, e2e
**Stories:** US-004
**Decision:** ADR-0008, ADR-0027

### SAF-006 — No custom quiesce scripts at runtime
**EARS:** The coordinator shall perform quiesce solely by stopping and starting services named in the quiesce array through the uncloud API and shall not execute custom quiesce scripts.
**Verify:** contract
**Stories:** US-001
**Decision:** ADR-0008

### SAF-007 — Bounded quiesce stop convergence
**EARS:** Quiesce stop shall wait for convergence with a bounded timeout of 10 minutes derived from the caller's context deadline; no shorter fixed per-container wait cap shall cause premature failure. Quiesce stop shall use the configured `[quiesce].stop_grace` (default 30s, maximum 10m) as the per-container Docker stop grace, while retaining the 10-minute bounded convergence deadline.
**Verify:** unit, contract, e2e
**Stories:** US-004
**Decision:** ADR-0008

### SAF-008 — Idempotent quiesce start
**EARS:** Quiesce start shall be idempotent, shall ignore hook containers, and shall verify the final state of non-hook service containers. Quiesce start shall fail fast when a non-hook container of a targeted service is in `Restarting` state, reporting its state and exit code rather than treating it as stopped or starting other replicas. Normal backup, restore, and live-drill quiesce start shall retry transient errors with up to three attempts, a 2-minute per-attempt timeout, and 500ms then 1s backoff between attempts, except that the `Restarting` fail-fast condition shall not be retried; detached-cleanup quiesce start remains bounded by SAF-010.
**Verify:** unit, contract, e2e
**Stories:** US-004, US-016
**Decision:** ADR-0008

### SAF-009 — Persisted quiesce state
**EARS:** The lease holder shall persist production quiesce state to `<project>/<env>/state/quiesce.json` and live-drill quiesce state to the live control namespace `<project>/<env>/live/<target-env>/state/quiesce.json` per STO-003/DRL-009, containing schema, project, env, run ID, operation, operation ID, target context, services, prior-running services and recorded flag, phase, mutated flag, mutated components, safety resources, retained safety copies, scratch resources, coordinator/owner, lease generation, lifecycle, error, and timestamp, using conditional writes (`If-None-Match: *` for initial create, `If-Match: <current ETag>` for updates); precondition failure is lease loss and aborts. Persisted quiesce state shall record `prior_running_services` and `prior_running_recorded` captured before quiesce stop, so cleanup and stale recovery restart only services that were running before the operation; legacy state lacking `prior_running_recorded` shall fall back to restarting all recorded `services`. Production quiesce state written by the coordinator shall be signed with the signing key under the dedicated `quiesce_state` Ed25519 domain and verified fail-closed before classification; unsigned or wrong-key state is rejected. It shall persist `prepared` before stopping services, persist phase `staging` with operation ID and scratch resources before staging temporary/scratch resources, persist and confirm `mutated=true`, the current phase, mutated components, and safety-copy locations before executing the first writable mutation (write-ahead), and update the state after starting services. The first writable mutation is the first modification of a live target (database swap, volume/path rename); staging and temporary database/scratch writes are pre-mutation and must be cleaned on failure and recorded in state for operator recovery after a crash. Persisted quiesce state is untrusted input: before classifying or acting on it the lease holder shall validate schema, phase, operation, non-empty run ID, and mutated/mutated-components invariants, rejecting malformed or inconsistent state fail-closed. Scratch and safety resources read from persisted state are untrusted for cleanup: cleanup shall validate each resource against the exact deterministic operation-ID/component naming, expected parent directory, container/engine, and database prefix (`fudge_tmp_`/`fudge_scratch_`/`fudge_safety_`) for the recorded operation; scratch paths shall be clean absolute paths under the scratch root or with `.fudge-staging-` basenames, shall reject symlinks, non-directories, path traversal, or mismatched names, and shall retain and report unrecognized resources instead of deleting them.
**Verify:** contract, unit
**Stories:** US-016
**Decision:** ADR-0019

### SAF-010 — Failure cleanup with detached quiesce start
**EARS:** When a quiesce stop or backup driver step fails, or a restore, recover, or live-drill step fails before the first writable mutation, the coordinator or drill owner shall abort, persist pre-cleanup state under lease fencing, run a detached bounded quiesce start retrying a bounded number of times with short backoff and bounded per-attempt, in-process, systemd cleanup-unit, and client-wait deadlines independent of the caller's cleanup context, persist the cleanup outcome under lease fencing, and release the lease under ownership check; post-mutation failures follow SAF-017. Recover pre-mutation failures shall not quiesce-start app services and shall leave app services stopped per RST-013 while still cleaning scratch/safety resources. Detached cleanup shall survive parent SIGTERM/SIGINT/SIGHUP, adopt and heartbeat the lease during cleanup, stop heartbeat before the final state write and release, and applies to restore/live-drill pre-mutation failures as well as backups. Pre-mutation and stale cleanup quiesce start shall follow the fail-closed lease rules in SAF-003 (absent, expired, or taken-over lease refuses quiesce start); post-mutation failures follow SAF-017 and stop services only under verified lease ownership.
**Verify:** unit, contract, e2e
**Stories:** US-016
**Decision:** ADR-0021

### SAF-011 — Failed quiesce start reporting
**EARS:** If quiesce start still fails after retries, then the coordinator or drill owner shall exit nonzero and report services left stopped; for backup and drill operations the Healthchecks ping owner per [operations.md](operations.md) shall send a `/fail` ping.
**Verify:** contract, e2e
**Stories:** US-016
**Decision:** ADR-0021

### SAF-012 — Host failure during backup still restarts services
**EARS:** When one host fails during backup, the coordinator shall mark the run failed with a failed run record and still restart quiesced services.
**Verify:** contract, e2e
**Stories:** US-016
**Decision:** ADR-0003, ADR-0021

### SAF-013 — Run and step deadlines
**EARS:** The system shall enforce per-command SSH timeouts (default 30m), per-step deadlines, and a whole-run deadline per operation execution mechanism. Operation deadlines shall be operator-configurable via `[deadlines]` per CFG-025, including the CFG-025 backup floor (minimum `16m2s`), with defaults: the backup phase of a scheduled or adhoc backup 30m; post-commit prune within a backup 30m under the same lease and operation context/heartbeat, with the prune deadline capped at the earlier of now + the configured prune deadline and the configured unit/parent deadline minus a 5m finalization reserve; the scheduled backup timer service and adhoc backup transient systemd unit each 65m (`TimeoutStartSec=65min`) by default, derived as configured backup + configured prune + 5m finalization reserve, with the lease heartbeat and operation context held through prune and finalization and `fudgectl` adhoc wait/SSH timeout 70m by default (longer than the unit), derived as the unit plus 5m; finalization (state persistence and lease release) shall run under a fresh bounded context strictly capped to the remaining parent unit deadline, failing promptly rather than extending past the unit timeout; non-lease prune failure/timeout is a warning per BKP-011/OPS-025, while lease loss or finalization failure shall fail the backup nonzero and send `/fail` while preserving the committed run record; standalone `fudgectl prune` 30m; offline drill 30m; restore, recover, and live drill 45m executed over SSH or as a transient systemd unit (not the backup service); peer preflight 5m; and cleanup in-process retry 5m (systemd cleanup unit `TimeoutStartSec=6min`, client wait 6m30s), with SSH ConnectTimeout and keepalives; deadlines shall propagate to peers as remaining time and cancellation, and expiration shall abort to detached cleanup.
**Verify:** unit, contract
**Stories:** US-016
**Decision:** ADR-0021, ADR-0026, ADR-0029

### SAF-014 — Signal handling and detached cleanup
**EARS:** The system shall trap SIGTERM, SIGINT, and SIGHUP and perform detached bounded cleanup via setsid or a systemd transient unit with systemd `TimeoutStartSec=6min` and `KillMode=control-group`; detached cleanup shall be used for all pre-mutation failures including restore and live drill, the cleanup unit timeout shall exceed the bounded retry budget, and a canceled or timed-out client wait shall report cleanup as pending rather than killing or misclassifying a unit that may still be running.
**Verify:** contract, e2e
**Stories:** US-016
**Decision:** ADR-0021, ADR-0026

### SAF-015 — Stale quiesce state detection and cleanup
**EARS:** Doctor and the next run shall detect stale lease and stale quiesced state in production `state/` and the live control namespace `<project>/<env>/live/<target-env>/state/`. State is active, not stale, while a lease exists with non-empty matching owner/run ID and `expires_at` later than now; doctor shall report the active operation and not flag its state stale. State is stale when no matching active lease exists and phase is not `complete`; an empty or differing state owner is stale rather than active or fail-closed. Persisted state shall be validated per SAF-009 before classification or action, failing closed on malformed or inconsistent state. `phase=complete` is the terminal quiesce-lifecycle state meaning no quiesced-service restart or pre-mutation cleanup remains pending; it shall be written only after verified cleanup with no remaining scratch or safety resources, including successful backup, restore, or live-drill completion with services started and verified; recover completion with the app intentionally left stopped; a pre-mutation failure before any service stop with no pending cleanup (no-op lifecycle, never a stale `phase=failed`); and pre-mutation cleanup or backup-validation failure after quiesced services were restarted and verified, with the operation outcome recorded by lifecycle/run record/marker. Post-mutation failures remain `phase=failed` and never write `complete`. The next backup run shall classify and recover stale state immediately after lease acquisition before plan, repository, or volume checks; restore/recover shall revalidate under lease first and perform bounded stale cleanup under lease when stale cleanup is pending or revalidation fails (RST-002/RST-004 exception). The next run under lease may quiesce-start services only when the recorded target context matches the runner's context and the state is stale backup, pre-mutation restore, or pre-mutation live-drill state; it shall never start services for stale recover or stale post-mutation restore, recover, or live-drill state, and shall fail closed with an operator-action report on cross-context stale state. Stale recovery that restarts services shall restart only `prior_running_services` when `prior_running_recorded` is true, falling back to all recorded `services` for legacy state; it shall use the SAF-003 fail-closed lease and stop-verification rules. State/lease read errors during stale recovery are cleanup-unavailable failures, not absence of stale state.
**Verify:** unit, contract, e2e
**Stories:** US-016
**Decision:** ADR-0021, ADR-0019

### SAF-016 — Pre-mutation restore failure leaves targets untouched
**EARS:** If a restore, recover, or live drill fails before the first writable mutation, then the system shall persist state and run detached cleanup per SAF-010 by starting quiesced services (except recover, which leaves app services stopped per RST-013) and leaving targets untouched, while removing its own staging/temporary scratch resources; cleanup failure leaves state `phase=failed` with remaining resources per SAF-015.
**Verify:** unit, contract, e2e
**Stories:** US-007, US-011, US-016
**Decision:** ADR-0021

### SAF-017 — Post-mutation failure never starts app
**EARS:** If a restore, recover, or live drill fails after the first writable mutation, then the system shall not start the app or any quiesced service, shall leave services stopped (explicitly stopping any service started before a failure during quiesce start before persisting the failure lifecycle and reporting partial-stop failures accurately), shall report the union of persisted and result mutated components and lifecycle state, shall persist state before and after cleanup under lease fencing, shall exit nonzero, and shall release the lease under ownership check; safety copies are retained per RST-009/DRV-016. Post-mutation failure cleanup shall stop any started service only after verifying current lease ownership (owner, run ID, generation, ETag); if ownership is lost, it shall not stop services, shall report lease loss and partial-stop state accurately, and shall skip state writes and release that require ownership.
**Verify:** unit, contract, e2e
**Stories:** US-007, US-008, US-016
**Decision:** ADR-0021

## Non-normative clarifications

SAF-010 detached cleanup defaults implemented in v1: up to three quiesce-start
attempts with 500ms then 1s backoff, a 90s per-attempt timeout, a 5m in-process
retry deadline, a systemd cleanup unit with `TimeoutStartSec=6min` and
`KillMode=control-group`, and a client wait of at least 6m30s independent of
the caller's cleanup context.

Default lease TTL is 15m and heartbeat renewal runs at TTL/3 (5m default); both are documented in SAF-002. Lease objects carry a monotonic generation token verified on state writes, peer dispatch, and release; TTL comparisons use the S3 `Date` header, while a residual check-then-act window for target mutations remains documented in SAF-003 and [risks.md](../risks.md). Hosts still run NTP/chrony for timestamp ordering; doctor/preflight checks skew against the S3 `Date` header, and the accepted residual risk is recorded in [risks.md](../risks.md). Operation deadlines in SAF-013 are operator-configurable within the CFG-025 bounds (`1m` to `24h` per value, `backup` at least `16m2s` — exceeding the `16m1.5s` quiesce budget — and derived unit/adhoc wait at most `24h`) with the documented defaults; datasets that cannot finish within the configured or maximum deadline fail closed, recorded as an accepted risk in [risks.md](../risks.md).
