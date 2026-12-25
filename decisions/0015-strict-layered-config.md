# ADR-0015 — Strict layered config: base + env overlay + operator-local env file

- **Status:** accepted
- **Supersedes:** —

## Context

Configuration is shared across environments (base), varies per environment (overlay), and carries secrets that must not live in the IaC repo (env file).

## Decision

- Schema 1, strict: base `fudge.toml` + env overlay `fudge.<env>.toml`; unknown keys are rejected fail-closed in both TOML layers.
- Env selected with `--env <name>` or `FUDGE_ENV`.
- `env.<env>.sh` is resolved locally on the operator (including `op read`) and supplies secret/env values only, never config structure.
- Merge rules: scalars and arrays replace; maps (`[hosts.*]`, `[drivers.*]`) merge by key; env overlay wins over base.

## Consequences

- Misconfiguration fails fast; secrets stay out of config structure.
- Schema evolution requires a schema version bump.
- Merged config and rendered env are shipped to all hosts; compose files remain operator-local.

## Alternatives considered

- Single config file per env — rejected: duplication across environments.
- Lenient parsing with warnings — rejected: silent misconfiguration risk.
- Secrets in TOML — rejected: secret leakage in the IaC repo.
