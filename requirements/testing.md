# Testing requirements

This file owns the three-tier test pyramid, CI gates, and required proofs. Behavioral contracts under test belong to [config.md](config.md), [drivers.md](drivers.md), [backup.md](backup.md), [restore.md](restore.md), [drills.md](drills.md), [provisioning.md](provisioning.md), [coordination.md](coordination.md), [storage.md](storage.md), [safety.md](safety.md), and [operations.md](operations.md).

### TST-001 — Tier 1 unit test tier
**EARS:** The test suite shall provide a Tier 1 Go unit tier (`go test ./internal/... ./cmd/... -count=1`) that completes in under 35 seconds, enforced by a dedicated parallel CI timing gate separate from the Tier 2 contract tier, and covers config, merge, and strict validation; signed run-record signing and verification; restore mapping, aliases, and `--map`; retention and selection; driver command construction; lease and lock logic; and preflight. The 35-second budget is enforced on cold-test-cache runs in CI; pre-built contract binaries are cached outside the Tier 2 timing budget.
**Verify:** unit
**Stories:** US-020
**Decision:** ADR-0001

### TST-002 — Tier 2 contract and integration test tier
**EARS:** The test suite shall provide a Tier 2 stub contract tier that completes in under 30 seconds using a fake S3 with conditional writes, a fake Uncloud gRPC server, and Docker, SSH, and restic stubs, with failure injection for dump failure (including mid-stream), quiesce stop and start failure, hook-container exclusion, peer failure, lease expiry/takeover/heartbeat cancellation, validation failure, prune failure, mid-restore staging failure, swap failure, post-swap check failure with safety-copy retention, stale quiesce recovery, app-not-started-before-data, corrupted snapshot hash failure, and offline drill cleanup; parallel subtests keep the suite within budget.
**Verify:** contract
**Stories:** US-020
**Decision:** ADR-0001, ADR-0019

### TST-003 — Tier 3 live end-to-end test tier
**EARS:** The test suite shall provide a Tier 3 live e2e tier that completes in under 15 minutes per Tier 3 suite invocation — defined as one live profile run including dirty-host detection, cleanup, and clean-baseline verification and application bootstrap/API verification per TST-024, excluding outer-fixture proof runs — on a dedicated, isolated, non-production Debian 13 multi-host Uncloud cluster that is reusable across suite invocations and disposed of when no longer needed, with a 4-host suite group providing distinct coordinator, peer, standalone drill host, and live-target/staging host roles (DRL-001), and a fresh disposable logical bucket namespace/prefix over the shared e2e upstream bucket per suite invocation, exercising application bootstrap and API-level verification per TST-024, backup, verify, offline drill, live drill in a non-production context, two-phase recover on new hosts, and prune. Two- and three-host inventories remain supported for outer/unit proofs only and shall fail closed before a live Tier 3 run. The suite shall enforce the 15-minute budget with a hard deadline that aborts active commands and reports the active phase, and the live test shall assert the budget after the run.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001, ADR-0023

### TST-004 — CI fails on skipped required tests
**EARS:** The repository CI workflow shall run parallel Tier 1/Tier 2 timing jobs, race tests, quality checks, and the stub/Python unit tests on every pull request, enforcing dynamic Go test discovery (every discovered Go test must run and pass with zero skips or failures) plus a small curated `required_proofs.json` of core safety proofs, and exact required-test manifests for the Python tiers, failing when any discovered or required test is skipped, missing, or fails; local default verification shall enforce the same dynamic Go test discovery and required proofs, while the fast pre-push gate may allow newly added unmanifested Go tests (still requiring all discovered Go tests in its report and all required proofs to pass), and CI shall verify `make update-manifests` produces no manifest diff. CI tooling/actions/spec checkout commit shall be pinned and script-test coverage checked. Tier 3 live e2e and outer proofs run on a dedicated scheduled runner with real-host credentials and likewise enforce required-test manifests and fail on skips, missing tests, or failures; the live workflow shall fail closed when its SSH key secret is missing and always remove materialized keys.
**Verify:** unit
**Stories:** US-020
**Decision:** ADR-0001

### TST-005 — Proof that failed or incomplete runs are never selected
**EARS:** The test suite shall prove that failed or incomplete runs are never selected for restore or drill, including committed runs with incomplete component sets or missing manifests, tombstoned runs, explicit `--run` rejection of ineligible runs, and status warnings for newer failed or invalid records.
**Verify:** contract, e2e
**Stories:** US-020
**Decision:** ADR-0003

### TST-006 — Proof that failed restore preserves live targets
**EARS:** The test suite shall prove that a failed restore never destroys the live target, including mid-restore staging failure, swap failure, and post-swap check failure with safety-copy retention and reporting.
**Verify:** contract, e2e
**Stories:** US-020
**Decision:** ADR-0021

### TST-007 — Proof of lease fencing and ownership
**EARS:** The test suite shall prove lease fencing and ownership enforcement, including conditional-write probe rejection of providers ignoring preconditions, state CAS conflict, heartbeat cancellation, and stale-lease takeover.
**Verify:** unit, contract, e2e
**Stories:** US-020
**Decision:** ADR-0019

### TST-008 — Proof that no app starts before data
**EARS:** The test suite shall prove that no application starts before data restoration completes, including success-path lifecycle/verification/start ordering for restore, recover, backup, and live drill, and that post-mutation failures start no app or quiesced service.
**Verify:** contract, e2e
**Stories:** US-020
**Decision:** ADR-0021

### TST-009 — Proof of retention edge cases
**EARS:** The test suite shall prove retention edge cases.
**Verify:** unit, contract
**Stories:** US-020
**Decision:** ADR-0024

### TST-010 — Proof of drill cleanup
**EARS:** The test suite shall prove that drills clean up their resources on all paths, including invocation-scoped cleanup, concurrent drills not deleting each other's resources, stale-resource ownership/age proof, symlink/path-traversal rejection, live-drill control/pending leftovers, and failure marker/error reporting.
**Verify:** contract, e2e
**Stories:** US-020
**Decision:** ADR-0023

### TST-011 — Proof that production stays untouched by live drills
**EARS:** The test suite shall prove that a live drill leaves production untouched.
**Verify:** e2e
**Stories:** US-020
**Decision:** ADR-0023

### TST-012 — Proof of no fallback operations
**EARS:** The test suite shall prove that failed operations do not fall back to alternate operations.
**Verify:** e2e
**Stories:** US-020
**Decision:** ADR-0019

### TST-013 — Proof of credential scoping and secret redaction
**EARS:** The test suite shall prove that rendered env files are scoped by host role and that secrets never appear in argv, child subprocess environments, logs, doctor output, errors, or ping bodies, using canary secrets including URL-encoded forms.
**Verify:** unit, contract
**Stories:** US-019
**Decision:** ADR-0022

### TST-014 — Proof of quiesce restart and stale-state safety
**EARS:** The test suite shall prove that failed quiesce restarts services with bounded retries, stale state is handled safely across production `state/` and live control namespaces, malformed state invariants fail closed, post-mutation stale state never starts services, and concurrent or stale live-drill attempts cannot delete or overwrite another attempt's resources.
**Verify:** unit, contract, e2e
**Stories:** US-016
**Decision:** ADR-0021

### TST-015 — Proof of post-mutation failure and lease release
**EARS:** The test suite shall prove that post-mutation failures never start the app, report mutated components and lifecycle state, release the lease under ownership check on all paths, stop any partially started services on quiesce-start failure, and never start app services on recover failure.
**Verify:** unit, contract, e2e
**Stories:** US-016
**Decision:** ADR-0021

### TST-016 — Proof of prune tombstone ordering
**EARS:** The test suite shall prove that run records are tombstoned only after their exact snapshots are pruned.
**Verify:** unit, contract
**Stories:** US-015
**Decision:** ADR-0024, ADR-0003

### TST-017 — Proof of live-drill isolation
**EARS:** The test suite shall prove that live drills verify the production lease is inactive without writing or deleting it, acquire and heartbeat the live control lease `<project>/<env>/live/<target-env>/locks/lease.json`, write/delete only the live control namespace including live probes (never production `locks/lease.json`, `state/`, or other production locks), do not mutate production, reject multi-host live targets in config validation, and use explicit read-only/no-lock restores on the single live-target host.
**Verify:** contract, e2e
**Stories:** US-011
**Decision:** ADR-0023

### TST-018 — E2E automatically detects and cleans dirty hosts before tests
**Status:** withdrawn
**EARS:** Withdrawn: moved to `fudgedr/e2e/README.md` as a non-normative e2e harness contract.
**Verify:** e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-019 — Dirty-host cleanup preconditions and ownership
**Status:** withdrawn
**EARS:** Withdrawn: moved to `fudgedr/e2e/README.md` as a non-normative e2e harness contract.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-020 — Dirty-host cleanup scope and safety
**Status:** withdrawn
**EARS:** Withdrawn: moved to `fudgedr/e2e/README.md` as a non-normative e2e harness contract.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-021 — Dirty-host cleanup fails closed
**Status:** withdrawn
**EARS:** Withdrawn: moved to `fudgedr/e2e/README.md` as a non-normative e2e harness contract.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-022 — Proof of e2e dirty-host detection and cleanup
**Status:** withdrawn
**EARS:** Withdrawn: moved to `fudgedr/e2e/README.md` as a non-normative e2e harness contract.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-023 — Proof of e2e dirty-host fail-closed and ownership behavior
**Status:** withdrawn
**EARS:** Withdrawn: moved to `fudgedr/e2e/README.md` as a non-normative e2e harness contract.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-024 — Tier 3 application bootstrap and API verification
**EARS:** The Tier 3 live e2e tier shall, as the operator/IaC check and counted toward TST-003's per-invocation 15-minute limit, run each application's IaC repository bootstrap path after its initial production deployment and before the first backup, create application data and then modify it through the application API, and verify those exact mutations and bootstrap-created state through the application API and read-only application state checks after backup, after a failed restore, after offline and live drills (for production preservation), after live-drill restore into the live drill context, and after the IaC app phase of two-phase recover on new hosts; the IaC app phase of two-phase recover shall deploy and start the restored application via `uc` without running application bootstrap after data restore, verification shall assert the restored mutations without invoking bootstrap, and the tier shall not expose secrets in argv or logs per TST-013.
**Verify:** e2e
**Stories:** US-020
**Decision:** ADR-0020, ADR-0023, ADR-0030

## Non-normative clarifications

Tier 3 live and outer proofs run on a dedicated scheduled runner (not pull requests). Tier 3 enables Healthchecks when the credentials provide keys and pre-test cleanup deletes only fixture-owned test check slugs after collision checks. The reusable Tier 3 cluster is operator-owned and disposed of by the operator; each invocation's disposable logical bucket namespace/prefix over the shared e2e upstream bucket and test-owned Healthchecks checks are cleaned during teardown. Dirty-host detection, cleanup, clean-baseline verification, ownership locking, lock probes, upstream-bucket checks, and per-command timeouts are harness details documented in `fudgedr/e2e/README.md`.
