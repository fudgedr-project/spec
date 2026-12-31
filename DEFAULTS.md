# Defaults and implementation constants

Non-normative reference appendix. Requirements remain the authority for behavior;
this table collects default durations, retry/backoff budgets, and buffer sizes
that implementations and operators commonly need in one place.

| Area | Constant | Value |
|---|---|---|
| Deadlines | `[deadlines].backup` default / min / max | `30m` / `1m` (or `16m2s` with quiesce services) / `24h` |
| Deadlines | `[deadlines].prune` default | `30m` |
| Deadlines | `[deadlines].restore` default | `45m` |
| Deadlines | `[deadlines].offline_drill` default | `30m` |
| Deadlines | `[deadlines].live_drill` default | `45m` |
| Deadlines | Derived backup unit / adhoc wait defaults | `65m` / `70m` |
| Deadlines | Backup prune finalization reserve | `5m` |
| Quiesce | `[quiesce].stop_grace` default / min / max | `30s` / `1s` / `10m` |
| Quiesce | Stop convergence budget | `10m` |
| Quiesce | Start retry attempts and backoff | `3` attempts, `2m` per-attempt timeout, `1.5s` total backoff (`500ms` then `1s`); combined quiesce floor `16m2s` |
| Quiesce | Normal quiesce start retry/backoff budget | `6m1.5s` (`3 × 2m` attempts plus `1.5s` backoff) |
| Lease | Default lease TTL | `15m` |
| Lease | Heartbeat interval | TTL/3 (default `5m`) |
| Lease | Production live-lease exclusion poll | `5s` |
| Drill | `[drill].offline_every` / `live_every` defaults | `30d` / `90d` |
| Drill | `[drill].grace` default | `24h` |
| Drill | Operator `live_verify_command` timeout | `90s` |
| Drill | Live-verify captured output bound | `4 KiB` |
| Drill | Offline stale scratch age | `24h` |
| Probe | Conditional-write cleanup context | `10s` |
| Probe | Live-target sentinel probe cleanup timeout | `10s` |
| SSH | Default per-command SSH timeout | `30m` |
| SSH | Connect timeout / keepalive interval / count | `10s` / `15s` / `3` |
| Health | Host clock skew tolerance | `30s` |
| Buffers | Backup remote stdout/stderr captured per stream | `4 MiB` |
| Buffers | Redacting writer line bound / live-drill stderr tail | `64 KiB` |
| Buffers | Healthchecks ping body bound | `4 KiB` |
| Buffers | Driver error output bound | `4096` bytes |
| Buffers | `pg_dumpall` globals capture bound | `16 MiB` |
| Buffers | Compose YAML expanded node cap | `10000` |
| Manifest | Current database manifest version | `3` for postgres/mysql, `2` for sqlite (`v1`/`v2` read-compatible) |
| Manifest | Current tree manifest version | `6` (`v2`/`v3`/`v4`/`v5` read-compatible) |
| SQLite | Default pinned helper image | `keinos/sqlite3@sha256:0138718854c2b65d4134b2f835e9feede6245f72064efbc86a0dc702f7850329` |
| Manifest | Manifest row-count `UNION ALL` batch size | `100` |
| Manifest | Manifest row-count parallel batch concurrency (postgres) | `4` |
| Credentials | EnvKey suffix length | first `8` hex chars of `sha256(project+"\x00"+env)` |
| Unit names | Unit hash length | first `16` hex chars of `sha256(project+"\x00"+env)` |
| Tests | Tier 1 / Tier 2 timing budgets in CI | `35s` / `30s` |
