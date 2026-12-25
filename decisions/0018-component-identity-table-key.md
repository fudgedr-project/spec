# ADR-0018 — Component identity is the driver table key

- **Status:** accepted
- **Supersedes:** ADR-0016

## Context

The config schema declares drivers as `[drivers.<name>]`; the table key is already the stable component ID. An extra `name` field would duplicate identity and conflict with strict unknown-key validation.

## Decision

- The `[drivers.<name>]` table key is the stable component ID unique per project/env; no `name` key is accepted inside a driver entry.
- Aliases and restore mapping precedence remain direct name > declared alias > `--map`.
- Current config remains restore destination authority; unmatched snapshots are ignored/reported as warnings.

## Consequences

- One source of truth for component identity; strict config validation rejects `name`.
- Renames use aliases or `--map`.

## Alternatives considered

- Explicit `name` field — rejected as redundant and contradicting the table schema.
