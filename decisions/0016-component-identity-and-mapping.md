# ADR-0016 — Stable component names with aliases; current config is restore destination authority

- **Status:** superseded by ADR-0018
- **Supersedes:** —

## Context

Components get renamed, hosts move, and clusters resize. Restore must map old snapshots to current components without brittle host-based mapping.

## Decision

- Each driver entry has a stable explicit `name` (component ID), unique per project/env, plus optional `aliases` listing previous names.
- Snapshots are tagged `component=<name>`.
- Restore mapping precedence: direct component name > declared alias > `--map old=new`; mapping is 1:1, many-to-one rejected, ambiguity rejected.
- Current config is destination authority: component host assignment decides target host; snapshot host tag is source metadata only.
- Unmatched backup snapshots are ignored/reported.

## Consequences

- Host moves and cluster resizes work without host mapping; renames are handled via aliases or `--map`.
- Snapshot tags are evidence of origin, not placement instructions.

## Alternatives considered

- Map by snapshot host tag — rejected: breaks on host moves/resizing.
- Rename by rewriting config and snapshot tags — rejected: snapshots are immutable evidence.
- Many-to-one mapping — rejected: ambiguous restore semantics.
