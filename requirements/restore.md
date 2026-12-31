# Restore requirements

Owns restore and recover flows, preflight, component aliases and `--map`, restore ordering, stage-and-swap behavior, restore failure semantics, unmatched snapshots, and the two-phase IaC recovery contract. Restore destination host authority and config distribution live in [coordination.md](coordination.md); per-driver restore/check mechanics in [drivers.md](drivers.md); lease, quiesce, and crash rules in [safety.md](safety.md); run selection and record verification in [backup.md](backup.md) and [storage.md](storage.md); CLI flags and dry-run in [cli.md](cli.md); live drill in [drills.md](drills.md).

### RST-001 — Preflight before any writable mutation
**EARS:** Before any writable mutation, restore and recover shall verify the signed run record and verification manifest, confirm every current component has a source snapshot via direct name, alias, or `--map`, confirm each source component's type and media kind match the target driver type, confirm target host/service/volume/path existence and placement, confirm snapshots are readable, and confirm sufficient disk space. Required free space shall be computed per component from `snapshot_bytes` (the snapshot restore-size returned by `restic stats --mode restore-size`), `current_target_bytes` (the current live target size: database size for databases, tree size for volumes/paths, and for sqlite the sum of the database file and its `-wal` and `-journal` sidecars), and, for postgres/mysql/sqlite, the component record's `uncompressed_bytes`: postgres requires `ceil(uncompressed_bytes * 1.25) + max(1 GiB, ceil(uncompressed_bytes * 0.05))`, mysql requires `2 * uncompressed_bytes + max(100 MiB, ceil(uncompressed_bytes * 0.05))` to cover staging plus binary/redo logs unless the restore session disables binary logging for the staging restore, in which case mysql requires `ceil(uncompressed_bytes * 1.25) + max(100 MiB, ceil(uncompressed_bytes * 0.05))`, sqlite requires `2 * uncompressed_bytes + max(100 MiB, ceil(uncompressed_bytes * 0.05))` to cover the staged restore copy plus the online `.backup` safety copy, and volume/path requires `snapshot_bytes + max(100 MiB, ceil(snapshot_bytes * 0.05))`; rename-aside safety copies (volume/path) consume no additional space, while the sqlite online `.backup` safety copy consumes a full copy as accounted in the sqlite formula. For legacy postgres/mysql component records that omit `uncompressed_bytes`, preflight shall substitute the conservative heuristic `max(current_target_bytes, snapshot_bytes * 10)` as the uncompressed estimate; sqlite component records that omit `uncompressed_bytes` fail preflight closed; records that include `uncompressed_bytes` (including `0`) shall use the recorded value, and negative or non-integer values fail preflight closed. Percentages shall be applied with integer arithmetic and rounded up to whole bytes; snapshots are revalidated under the lease before any quiesce or mutation. Before its first writable mutation, restore staging shall persist the deterministic safety location for every current target component in quiesce state and fail closed if that location already exists; for volume/path targets the safety copy is created atomically by rename-aside during the live swap, for postgres/mysql it is the database safety copy created during staging/swap, and for sqlite it is an online `.backup` copy created and integrity-checked before in-place `.restore` per DRV-023; every safety copy is verified before or immediately after the swap against the pre-swap target fingerprint or database existence/contents and retained on any failure. A pre-existing safety location or safety-copy creation or verification failure fails closed, aborts pre-mutation when no live mutation occurred, and follows SAF-017 after mutation. For volume and path targets, preflight shall resolve roots without following a final symlink and reject symlinked roots, measure target size with the manifest rules, and verify target and staging parent share the same filesystem device. When `--allow-major-version-upgrade` is supplied to restore or recover, preflight and restore shall forward the override to local and peer targets and permit a differing parseable database major version (or sqlite major.minor version) while still failing closed when either version cannot be determined; manifest, stream-hash, and safety-copy checks remain mandatory.
**Verify:** unit, contract
**Stories:** US-007, US-008, US-009, US-016
**Decision:** ADR-0021

### RST-002 — Fail closed with no changes when preflight fails
**EARS:** If preflight fails before lease acquisition, the system shall make no changes and exit nonzero. Preflight revalidation under the lease may perform bounded stale-state cleanup under lease when stale cleanup is pending or revalidation fails (SAF-015); if it still fails after cleanup, the system shall make no target changes and exit nonzero.
**Verify:** contract
**Stories:** US-007, US-008, US-009, US-016
**Decision:** ADR-0021

### RST-003 — Allow unbacked components only with `--allow-unbacked`
**EARS:** Where `--allow-unbacked` is supplied, preflight shall allow targets with no source mapping, snapshot, or manifest; the system shall restore backed components while leaving each intentionally unbacked target empty and untouched and skipping per-driver checks for it, reporting it in `unmatched_target`. Other components still require manifests or explicit `empty=true` proof per DRV-019/STO-006; a target without `--allow-unbacked` fails closed.
**Verify:** contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021

### RST-004 — Execute the restore flow in order
**EARS:** Restore and recover shall execute preflight, lease acquisition, preflight revalidation under lease, quiesce stop, stage-and-swap restore, per-driver checks, quiesce start on success except for recover, and lease release in that order, following [safety.md](safety.md) and [drivers.md](drivers.md). Before the first target mutation, the engine shall persist the deterministic safety locations and record the mutation boundary write-ahead per RST-001; each volume/path safety copy is created by rename-aside during its swap, postgres/mysql use their database safety copies, and sqlite creates an online `.backup` safety copy before in-place `.restore` per DRV-023; every safety copy is verified and retained on failure. After mutation, a restore or recover failure shall follow SAF-017 and never start app or quiesced services.
**Verify:** contract
**Stories:** US-007, US-008, US-009, US-011
**Decision:** ADR-0021

### RST-005 — Resolve component mapping by precedence
**EARS:** Restore mapping shall use current config as destination authority per [coordination.md](coordination.md) and resolve component names by precedence: direct component name, then declared alias, then `--map`.
**Verify:** unit, contract
**Stories:** US-007, US-009, US-018
**Decision:** ADR-0018

### RST-006 — Enforce one-to-one component mapping
**EARS:** Component mapping shall be one-to-one, and the system shall reject many-to-one and ambiguous mappings.
**Verify:** unit, contract
**Stories:** US-007, US-009
**Decision:** ADR-0018

### RST-007 — Restore in deterministic order
**EARS:** Restore and recover shall restore databases (stream) then volumes then paths, with multi-host steps executed sequentially.
**Verify:** contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021

### RST-008 — Never replace a live target before staged restore is verified
**EARS:** The system shall stage-and-swap so that no live target is cleared or replaced until the staged restore is verified. Staging and temporary database writes are pre-mutation scratch; the mutation boundary is recorded immediately before the live swap.
**Verify:** unit, contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021

### RST-009 — Preserve safety copies and check pipelines and compatibility
**EARS:** Where a driver restore is non-atomic (for example MySQL), the system shall retain a safety copy through all per-driver checks, record its location in the restore result and persisted quiesce state, and remove it only after all checks pass; on failure it shall retain and report the safety copy for operator recovery. The system shall persist durable `phase=complete` quiesce state while safety copies remain intact before deleting any safety copy; each safety copy's record shall be cleared only after its deletion succeeds, and a post-completion safety-copy deletion failure shall be reported as a non-fatal warning that retains the remaining safety-copy records and leaves healthy restarted services running rather than routing into post-mutation failure handling. The system shall check both ends of every pipeline (source restic and destination restore exit statuses), verify dump/tree hashes, and enforce version compatibility per [drivers.md](drivers.md).
**Verify:** unit, contract
**Stories:** US-007, US-009
**Decision:** ADR-0021

### RST-010 — Run per-driver checks and fail closed
**EARS:** Restore and recover shall run per-driver checks after restore and fail closed per [drivers.md](drivers.md).
**Verify:** contract
**Stories:** US-007, US-008, US-009, US-011
**Decision:** ADR-0020, ADR-0030

### RST-011 — Share one engine between restore and recover
**EARS:** Restore and recover shall share one engine, where `recover` runs in recovery profile and leaves app services stopped or absent for the IaC app phase, while `restore` stops and restarts app services around a manual restore. Recover shall not quiesce-start app services after either success or failure; on pre-mutation failure it cleans scratch/safety resources and records completion with services still stopped (RST-013, SAF-010).
**Verify:** contract
**Stories:** US-007, US-008, US-009
**Decision:** ADR-0021

### RST-012 — Run recover between IaC phases without deploying
**EARS:** `fudgectl recover` shall run between the IaC data phase and app phase, shall not run `uc deploy`, and shall restore the latest committed run or the explicit `--run` target on each assigned host.
**Verify:** contract
**Stories:** US-008, US-009
**Decision:** ADR-0021

### RST-013 — Quiesce-stop only when needed and leave app stopped
**EARS:** `fudgectl recover` shall quiesce-stop only the services named in `[quiesce] services` that are currently running in the target context, verify convergence, skip stop when all are already stopped, and leave app services stopped or absent for the IaC app phase on both success and failure; it shall never start app services in recovery profile.
**Verify:** contract
**Stories:** US-008, US-009
**Decision:** ADR-0021, ADR-0008

### RST-014 — Enforce the two-phase IaC recovery contract on new hosts
**EARS:** The recovery contract shall forbid a full `uc deploy` of the app before data restore, require the IaC data phase to deploy data services and volumes only with app containers and init/schema/readiness hooks suppressed, and require the IaC app phase to deploy and start the full app via `uc`, owning readiness and ingress. The product enforcement point is that `fudgectl`/`fudge` never invoke `uc deploy` and recover leaves app services stopped or absent for the IaC app phase; the IaC data/app phase scripts are operator-owned and verified by the Tier 2/Tier 3 bootstrap and recover tests.
**Verify:** contract, e2e
**Stories:** US-008, US-009
**Decision:** ADR-0021

### RST-015 — Ignore and report unmatched backup snapshots
**EARS:** The system shall ignore and report as warnings (without changing exit status) backup snapshots that match no current component, supporting component removal and scale-down.
**Verify:** unit, contract
**Stories:** US-007, US-018
**Decision:** ADR-0018

### RST-016 — Show mapping, unmatched components, and preflight in the plan
**EARS:** The restore plan shall show the source-to-target component mapping, unmatched components, and preflight results, including during dry-run per [cli.md](cli.md).
**Verify:** unit, contract
**Stories:** US-007, US-009
**Decision:** ADR-0021

### RST-017 — Support component-scoped restore and read-only extraction
**EARS:** `fudgectl restore` and `fudgectl recover` shall accept repeatable or comma-separated `--component <name>` flags; when supplied, mapping, preflight, staging, and swap shall cover only the selected components, unknown component names shall fail closed, and the selected committed run record and component manifests shall still be fully verified. Quiesce service selection for component-scoped restore and recover shall use the full `[quiesce].services` array; component scoping shall not narrow the quiesced service set. Read-only single-component extraction shall be available via CLI-021 without lease acquisition or target mutation.
**Verify:** unit
**Stories:** US-007, US-008, US-018
**Decision:** ADR-0021

## Non-normative clarifications

`fudgectl recover` assumes host prerequisites were established by IaC/sync and validates only target data/service placement and snapshots; unmatched snapshots are reported as warnings without changing exit status; intentionally unbacked targets under `--allow-unbacked` have no source mapping/snapshot/manifest, are left empty and untouched, skip per-driver checks, and are reported in `unmatched_target`. Restore and drill use the recorded database name, charset, collation, image, and version; current config supplies only destination host/service/volume/path placement. When a volume driver service is absent, the declared volume is resolved across existing volumes/mounts and recovery fails closed with an actionable error when it cannot be resolved unambiguously.
