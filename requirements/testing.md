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
**EARS:** The test suite shall provide a Tier 3 live e2e tier that completes in under 15 minutes per Tier 3 suite invocation — defined as one live profile run including dirty-host detection, cleanup, and clean-baseline verification per TST-018, TST-019, TST-020, and TST-021 and application bootstrap/API verification per TST-024, excluding outer-fixture proof runs in TST-022 and TST-023 — on a dedicated, isolated, non-production Debian 13 multi-host Uncloud cluster that is reusable across suite invocations and disposed of when no longer needed, with a 4-host suite group providing distinct coordinator, peer, standalone drill host, and live-target/staging host roles (DRL-001), and a fresh disposable logical bucket namespace/prefix over the shared e2e upstream bucket per suite invocation, exercising application bootstrap and API-level verification per TST-024, backup, verify, offline drill, live drill in a non-production context, two-phase recover on new hosts, and prune. Two- and three-host inventories remain supported for outer/unit proofs only and shall fail closed before a live Tier 3 run. The suite shall enforce the 15-minute budget with a hard deadline that aborts active commands and reports the active phase, and the live test shall assert the budget after the run.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001, ADR-0023

### TST-004 — CI fails on skipped required tests
**EARS:** The repository CI workflow shall run parallel Tier 1/Tier 2 timing jobs, race tests, quality checks, and the stub/Python unit tests on every pull request, enforcing exact required-test manifests for the Go and Python tiers and failing when any required test is skipped, missing, or fails; local verification may allow newly added unmanifested Go tests while still failing stale, skipped, or failed required tests, and CI shall verify `make update-manifests` produces no manifest diff. CI tooling/actions/spec checkout commit shall be pinned and script-test coverage checked. Tier 3 live e2e and outer proofs run on a dedicated scheduled runner with real-host credentials and likewise enforce required-test manifests and fail on skips, missing tests, or failures; the live workflow shall fail closed when its SSH key secret is missing and always remove materialized keys.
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
**EARS:** The test suite shall prove that live drills verify the production lease is inactive without writing or deleting it, acquire and heartbeat the live control lease `<project>/<env>/live/<target-env>/locks/lease.json`, write/delete only the live control namespace including live probes (never production `locks/lease.json`, `state/`, or other production locks), do not mutate production, reject multi-host live targets in config validation, and use explicit read-only/no-lock peer restores.
**Verify:** contract, e2e
**Stories:** US-011
**Decision:** ADR-0023

### TST-018 — E2E automatically detects and cleans dirty hosts before tests
**EARS:** After verifying target identity and exclusive ownership per TST-019, and at the start of each Tier 3 live e2e suite invocation before any test setup or mutation, the e2e suite shall automatically detect dirty hosts across every host in the e2e test environment, clean all residual test-owned state from those hosts, and verify the clean baseline before tests proceed; detection, cleanup, and verification shall require no operator intervention, be idempotent so repeated runs converge to the same clean baseline and already-clean hosts are a no-op, and complete within a bounded deadline counted toward TST-003's per-invocation 15-minute limit.
**Verify:** e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-019 — Dirty-host cleanup preconditions and ownership
**EARS:** Before detection or cleanup, the e2e suite shall verify the configured project/env and uncloud contexts (test cluster context and `[drill] live_context`) match those declared by the e2e fixture, verify every host against the host inventory declared by the e2e fixture (all hosts in the test Uncloud cluster and live drill context, the standalone drill host, and any recover target hosts), verify the configured S3 endpoint, bucket identity, and fresh empty disposable prefix against the shared e2e upstream bucket declared by the e2e fixture using read-only HeadBucket/listing and expected-bucket checks, verify config/gateway identity and host identities, and, when Healthchecks is enabled, verify check slugs match the test project/env and inventory hash declared by the e2e fixture and cannot collide with production checks, and acquire an exclusive e2e ownership lock with a unique invocation ID stored outside test-owned host state and renewed while active; lock probes shall use a per-run namespace under the upstream prefix and be cleaned in teardown; the lock shall be held through tests and teardown, verified before every cleanup or teardown mutation, released on termination, and taken over only when expired and the previous invocation is confirmed inactive; hosts provisioned during a test shall be verified clean against the clean baseline before any setup or mutation on them, failing the test before use if dirty, unreachable, or uninspectable.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-020 — Dirty-host cleanup scope and safety
**EARS:** Cleanup shall remove only test-owned state attributed to the fixture by ownership markers, run-ID patterns, unit contents, or fixture labels/names (including test-created SSH trust entries for keys owned by the e2e fixture identified by key fingerprint and restore staging or safety artifacts within paths, volumes, or database names owned by the e2e fixture, and product residue such as cleanup/adhoc units, scratch directories, and collision-free `fudge-<16hex>` units verified by unit contents), shall not invoke product mutating flows (`fudgectl init`, `sync`, `backup`, `restore`, `recover`, `drill`, or `prune`) or product quiesce, and shall not start app services, while stopping and removing only test-owned units, processes, containers, volumes, and Uncloud resources is permitted; cleanup shall preserve host prerequisites, shared fudge and restic binaries per PROV-015, operator SSH access, firewall rules per PROV-016, and unrelated project/env state, and shall never modify hosts or state outside the e2e test environment.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-021 — Dirty-host cleanup fails closed
**EARS:** If any host in the initial e2e test environment inventory is unreachable or cannot be inspected, the configured project/env or uncloud contexts, S3 endpoint, bucket identity/prefix scope, Healthchecks scope, or host inventory is not the declared e2e test environment, the e2e ownership lock is held by another active invocation or cannot be verified, detected residual state that could be test-owned is ambiguous or cannot be attributed to the test project/env or an unrelated project/env declared by the e2e fixture, the clean baseline cannot be established, or cleanup or clean-baseline verification fails or times out, then the e2e suite shall fail before tests execute and report every affected host and the observed residual state or failure reason; if the e2e ownership lock is lost or cannot be verified after tests start, the suite shall abort immediately without further cleanup or teardown mutation and report the failure; it shall modify no host or state when any TST-019 precondition is unverified (including target identity, host inventory, S3 endpoint/bucket/prefix scope, Healthchecks scope, and exclusive ownership), and shall never modify unmarked, ambiguous, or out-of-scope state. Clean-baseline verification shall compare content fingerprints (ETag/size and bounded SHA-256 for `runs/` and `restic/`) rather than only key names, and shall pass fixture SSH public-key blobs and hostname identity into every baseline check.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-022 — Proof of e2e dirty-host detection and cleanup
**EARS:** The test suite shall prove through an outer e2e fixture or wrapper that seeds residual test-owned state before invoking the Tier 3 suite that dirty hosts are detected and cleaned before any Tier 3 test executes, that cleanup preserves host prerequisites and unrelated project/env state and is a no-op on already-clean hosts, that repeated dirty runs converge, that realistic product residue (cleanup/adhoc units, scratch directories, collision-free units) is attributed and cleaned while mismatched and unrelated state and unmarked state that cannot be attributed to the test project/env are preserved, that content-only S3 mutations preserving the key set are detected by baseline content snapshots, that SSH trust entries for keys owned by the e2e fixture identified by key fingerprint and staging or safety artifacts within paths, volumes, or databases owned by the e2e fixture are cleaned, that hosts provisioned during tests are verified clean before use, and that tests proving product stale drill scratch, restore-artifact, or stale-state cleanup per TST-010, TST-014, TST-015, DRL-005, DRV-017, DRV-018, RST-009, and SAF-015 seed that state after the clean baseline; clean/no-op or repeated-run convergence proofs may use a cleanup-only mode without executing Tier 3 tests.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-023 — Proof of e2e dirty-host fail-closed and ownership behavior
**EARS:** The test suite shall prove through an outer e2e fixture or wrapper that target-context, S3-endpoint/bucket-identity/prefix-scope (including wrong bucket), Healthchecks, host-inventory, unreachable, uninspectable, ambiguous or unattributable residual-state, ownership-lock-held-by-another-active-invocation, unverifiable-ownership-lock, expired-lock-with-active-previous-invocation, expired-lock-with-confirmed-inactive-previous-invocation, lost-ownership, clean-baseline-unestablishable, cleanup-failure, clean-baseline-verification-failure, and timeout cases each fail closed per TST-021; that unmarked or ambiguous state that could be test-owned fails closed without modification while mismatched and unrelated state is preserved; that each pre-test failure case fails the run before Tier 3 tests execute and reports every affected host and observed state or failure reason; that the e2e ownership lock is released on termination and taken over only when expired and the previous invocation is confirmed inactive; and that ownership loss during tests or teardown aborts without further cleanup or teardown mutation.
**Verify:** unit, e2e
**Stories:** US-020
**Decision:** ADR-0001

### TST-024 — Tier 3 application bootstrap and API verification
**EARS:** The Tier 3 live e2e tier shall, as the operator/IaC check and counted toward TST-003's per-invocation 15-minute limit, run each application's IaC repository bootstrap path after its initial production deployment and before the first backup, create application data and then modify it through the application API, and verify those exact mutations and bootstrap-created state through the application API and read-only application state checks after backup, after a failed restore, after offline and live drills (for production preservation), after live-drill restore into the live drill context, and after the IaC app phase of two-phase recover on new hosts; the IaC app phase of two-phase recover shall deploy and start the restored application via `uc` without running application bootstrap after data restore, verification shall assert the restored mutations without invoking bootstrap, and the tier shall not expose secrets in argv or logs per TST-013.
**Verify:** e2e
**Stories:** US-020
**Decision:** ADR-0020, ADR-0023, ADR-0030

## Non-normative clarifications

Tier 3 live and outer proofs run on a dedicated scheduled runner (not pull requests). Tier 3 enables Healthchecks when the credentials provide keys and pre-test cleanup deletes only fixture-owned test check slugs after collision checks. Dirty-host detection, cleanup, and clean-baseline verification run inside the suite's hard 15-minute deadline with per-command timeouts (host inspection 120s, cleanup 300s). The reusable Tier 3 cluster is operator-owned and disposed of by the operator; each invocation's disposable logical bucket namespace/prefix over the shared e2e upstream bucket and test-owned Healthchecks checks are cleaned during teardown. Ownership uses an inter-process host-group file lock plus an S3 conditional-create lock object with TTL and heartbeat; lock probes use a per-run namespace under the upstream prefix, and the upstream bucket must match `fudge-e2e` unless explicitly overridden by `FUDGE_E2E_EXPECTED_UPSTREAM_BUCKET`.
