# fudgedr specification

Normative entry point. Detailed requirements live in [requirements/](requirements/); this file defines actors, conformance language, and the requirement index. Rationale lives in [decisions/](decisions/); user-visible flows in [stories.md](stories.md).

## Actors and system boundary

- **Operator**: owns the IaC repo, `uc` CLI, SSH access, config, and secrets source; runs `fudgectl`.
- **`fudgectl`**: operator CLI; validates config, provisions hosts, orchestrates backups/restores/drills, and writes drill markers.
- **`fudge`**: host binary; coordinator orchestrates cluster-mutating work, peers execute assigned steps, drill host runs offline-drill mode.
- **`fudge-s3gw`** (test-only): S3-compatible test gateway binary (`cmd/fudge-s3gw`, `internal/s3gw`) used only by e2e/contract/security tests; it is not part of the production two-binary architecture of [ADR-0001](decisions/0001-two-binaries.md) and is never deployed to hosts.
- **Uncloud cluster**: project hosts and services reachable via the local uncloud API socket; quiesce is cluster-wide.
- **Drill host / live drill context**: isolated targets for offline and live drills; production is never a drill target.
- **S3 bucket**: per-env storage for the restic repository and control prefixes (`runs/`, `drills/`, exact `locks/lease.json`, non-lease `locks/.fudge-doctor-probes/`, production `state/`, production conditional-write `probes/`, and live-drill control `live/<target-env>/` including live probes).
- **healthchecks.io**: optional dead-man's-switch checks provisioned by `fudgectl sync` and pinged by backup/drill flows.

## Conformance

- **shall** = mandatory, **should** = recommended, **may** = optional (RFC 2119 sense).
- Requirements are EARS statements with permanent IDs (`<PREFIX>-<NNN>`). Each has a `**Verify:**` tag naming the test tier (`unit`, `contract`, `e2e`).
- A conforming implementation satisfies every `shall` requirement in scope.
- `**Stories:**` trace to [stories.md](stories.md); `**Decision:**` traces to [decisions/](decisions/).
- Withdrawn requirements stay in place marked `Status: withdrawn`; IDs are never renumbered or reused.
- Terminology is defined in [GLOSSARY.md](GLOSSARY.md); do not introduce synonyms.

## Requirement index

| Domain | File | Prefix | Primary stories |
|---|---|---|---|
| Configuration and validation | [requirements/config.md](requirements/config.md) | `CFG` | US-001, US-018, US-019 |
| Drivers | [requirements/drivers.md](requirements/drivers.md) | `DRV` | US-004, US-007, US-010 |
| CLI | [requirements/cli.md](requirements/cli.md) | `CLI` | US-002 – US-015, US-020 |
| Provisioning and sync | [requirements/provisioning.md](requirements/provisioning.md) | `PROV` | US-002, US-003, US-018, US-019 |
| Coordination | [requirements/coordination.md](requirements/coordination.md) | `COORD` | US-009, US-011, US-018 |
| Backup | [requirements/backup.md](requirements/backup.md) | `BKP` | US-004, US-005, US-015 |
| Restore and recover | [requirements/restore.md](requirements/restore.md) | `RST` | US-007, US-008, US-009 |
| Drills | [requirements/drills.md](requirements/drills.md) | `DRL` | US-010, US-011 |
| Storage and evidence | [requirements/storage.md](requirements/storage.md) | `STO` | US-002, US-004, US-006, US-013, US-019 |
| Safety and locking | [requirements/safety.md](requirements/safety.md) | `SAF` | US-004, US-007, US-016 |
| Operations | [requirements/operations.md](requirements/operations.md) | `OPS` | US-003, US-012, US-013, US-014, US-017 |
| Testing and verification | [requirements/testing.md](requirements/testing.md) | `TST` | US-020 |

## Cross-cutting rules

- Normative text has one owner. Configuration example and schema: `config.md`. CLI surface: `cli.md`. S3 layout, run-record schema, signing, secrets: `storage.md`. Lease, quiesce, and crash/failure semantics: `safety.md`. Per-driver mechanics: `drivers.md`.
- Accepted residual risks and limits are recorded in [risks.md](risks.md); operator procedures in [runbooks/](runbooks/); rationale in [decisions/](decisions/).
- Open questions are listed at the end of the owning requirement file and consolidated below as they are resolved or accepted.
- Requirement-to-test mapping lives in [traceability.md](traceability.md) and is checked by `check_traceability.py` in CI.

## Open questions

Open questions are recorded at the end of the owning requirement file. Resolve them there; do not duplicate or renumber requirements when an answer changes behavior.
