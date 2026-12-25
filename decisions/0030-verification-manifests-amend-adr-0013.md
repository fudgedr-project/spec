# ADR-0030 — Verification manifests amend ADR-0013 per-driver checks

- **Status:** accepted
- **Supplements:** ADR-0013, ADR-0020

## Context

ADR-0013 described per-driver verification as query/table/row-count/canary checks, while STO-006, DRV-019, and ADR-0020 require signed verification manifests with exact table row counts, listed objects, stream hashes, and tree hashes. The older wording is stale and must not be read as permitting canary-only checks.

## Decision

- Per-driver verification uses the verification-manifest rules in STO-006 and DRV-019: databases assert every listed table and object with exact row counts and stream hash; volumes and paths assert file count, total bytes, and tree hash over sorted relative entries.
- Legacy version-1 manifest encodings remain accepted for eligibility and verification as specified in STO-006.
- App boot, migrations, and ingress remain operator/IaC responsibility; no app-level verify hook is added.

## Consequences

- ADR-0013 is superseded by this ADR; its per-driver/no-app-hook decision remains historical context while manifest verification follows STO-006, DRV-019, ADR-0020, and this ADR.
- Requirements reference ADR-0020 and ADR-0030; ADR-0013 is retained only as superseded history.

## Alternatives considered

- Editing ADR-0013 in place — rejected because accepted ADRs are immutable.
- Keeping canary checks as an additional fallback — rejected because it would weaken fail-closed manifest verification.
