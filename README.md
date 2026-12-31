# fudgedr Specification

Authoritative specification for fudgedr — disaster recovery for applications deployed with uncloud.

## Document map

| File | Purpose | Normative |
|---|---|---|
| [MISSION.md](MISSION.md) | Problem, operator persona, goals, non-goals, scope | No |
| [ARCH.md](ARCH.md) | Topology, binary roles, trust boundaries, data flow | No |
| [SPEC.md](SPEC.md) | Actors, conformance language, requirement index | Conventions |
| [GLOSSARY.md](GLOSSARY.md) | Canonical terms and retired aliases | Terminology |
| [stories.md](stories.md) | GWT user stories (`US-xxx`) traced to requirements | No |
| [requirements/](requirements/) | EARS system requirements by domain (`CFG`, `DRV`, `CLI`, ...) | Yes |
| [decisions/](decisions/) | Architecture decision records (`ADR-xxxx`) | No |
| [risks.md](risks.md) | Accepted residual risks and mitigations | No |
| [DEFAULTS.md](DEFAULTS.md) | Non-normative defaults, timings, and buffer sizes appendix | No |
| [runbooks/](runbooks/) | Operator procedures for coordinator/key loss, restore failure, peer replacement, disk full, and storage outage | No |
| [traceability.md](traceability.md) | Generated requirement-to-test traceability matrix | No |
| [AGENTS.md](AGENTS.md) | Spec editing workflow | Process |

## Reading order

1. [MISSION.md](MISSION.md) — why fudgedr exists and what it does not do.
2. [SPEC.md](SPEC.md) — actors, conformance rules, and requirement index.
3. [ARCH.md](ARCH.md) — topology and trust boundaries.
4. `requirements/` — normative behavior, by domain.
5. [stories.md](stories.md) — user-visible flows traced to requirements.
6. [decisions/](decisions/) and [risks.md](risks.md) — rationale and accepted tradeoffs.

## Runbooks

- [runbooks/coordinator-loss.md](runbooks/coordinator-loss.md) — coordinator change/loss/compromise and canonical coordinator restic key rotation
- [runbooks/key-loss.md](runbooks/key-loss.md) — signing key loss/compromise/rotation, `RESTIC_PASSWORD` escrow, break-glass raw restic restore
- [runbooks/restore-failure.md](runbooks/restore-failure.md) — mid-mutation restore/recover failure, per-driver safety-copy recovery, and safe `state/quiesce.json` removal
- [runbooks/peer-replacement.md](runbooks/peer-replacement.md) — peer replacement and Uncloud WireGuard re-IP
- [runbooks/disk-full.md](runbooks/disk-full.md) — disk full/ENOSPC cleanup for coordinator cache, peer/drill scratch, and S3 quota
- [runbooks/storage-outage.md](runbooks/storage-outage.md) — S3 bucket/provider outage recovery and verification

## Requirement IDs

- Format `<PREFIX>-<NNN>`, one prefix per domain; IDs are permanent — never renumber or reuse.
- Withdrawn requirements remain in place marked `Status: withdrawn`.
- Cite requirements by ID, never by line number.

## Contributing

Follow [AGENTS.md](AGENTS.md). Update this map and the index in [SPEC.md](SPEC.md) in the same commit as any file add/rename. Normative text has one owner; link instead of duplicating.

## Repository governance evaluation

Wave 6 evaluated two cross-repo friction points:

- **Collapsing `spec/` into `fudgedr/spec/`.** A monorepo layout would make spec and code changes atomic, remove the manual 40-character `FUDGE_SPEC_REF` bump in `.github/workflows/ci.yml`, and simplify local paths. Tradeoffs: it rewrites repository history/ownership boundaries, breaks external links and clones of the standalone spec repository, and requires migrating CI checkouts and tooling assumptions. **Chosen path:** keep the sibling `spec/` repository and pinned `FUDGE_SPEC_REF` for now; `fudgedr/scripts/verify.sh` fails closed when `../spec` is absent unless `--no-spec` is passed, and CI runs the docs/defaults drift checker against the pinned checkout. Automating the SHA bump (submodule or bot) is the lower-risk follow-up if the manual step remains painful.
- **Generating `traceability.md` only as a CI artifact.** CI already renders and uploads `spec/traceability.md`, but the committed matrix also lets local `check_traceability.py` detect stale annotations before push and is exercised by `spec/test_check_traceability.py`. **Chosen path:** keep the committed matrix plus the CI artifact and enforce freshness (`check_traceability.py` without `--write`). Moving to an artifact-only workflow would require switching local/CI checks to `--check-only` and dropping the committed-file diff, which is a deliberate later change rather than a Wave 6 restructure.
