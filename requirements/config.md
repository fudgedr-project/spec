# Configuration requirements

Owns configuration layers, merge and schema rules, environment selection, quiesce and driver declarations, compose validation, and the canonical example config. Shipping and host layout belong to [provisioning.md](provisioning.md); S3, signing, and secret semantics to [storage.md](storage.md); lease and quiesce runtime to [safety.md](safety.md); coordinator and peer resolution to [coordination.md](coordination.md); driver behavior to [drivers.md](drivers.md).

### CFG-001 — Compose configuration from three layers
**EARS:** The fudgectl configuration loader shall compose configuration from the schema-1 base `fudge.toml`, an optional environment overlay `fudge.<env>.toml` (absence is treated as an empty overlay), and an environment secret source: by default `<config-dir>/env.<env>.sh`, an explicit `--env-file <path>` or `FUDGE_ENV_FILE`, or the process environment when `--env-from-process` or `FUDGE_SECRETS_FROM_ENV=1` is set. On-disk secret files shall remain regular non-symlink files owned by the exact effective user (or uid 0 when running as root) with mode 0600 and declarative `KEY=VALUE` syntax, `op://` references shall be rejected when containing `{{`, `}}`, or any C0/DEL control character before invoking `op`, and shall be resolved locally (batched through a single `op inject` call when multiple references are present, with `op read` for a single reference or when `op inject` is unavailable). Process-environment mode shall collect only keys in `KnownEnvKeys`, register all collected secret values for redaction immediately, and never copy ambient environment variables into rendered host environments. `--env-file` and `--env-from-process` shall be mutually exclusive and fail closed with a usage error.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0015

### CFG-002 — Require schema version 1
**EARS:** The configuration loader shall require `schema = 1` in the base TOML layer and reject any other schema version.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0015

### CFG-003 — Reject unknown keys fail-closed
**EARS:** The configuration loader shall reject unknown keys in the base and in any present environment TOML layer.
**Verify:** unit, contract
**Stories:** US-001
**Decision:** ADR-0015

### CFG-004 — Select environment by flag or environment variable
**EARS:** The fudgectl configuration loader shall select the environment from `--env <name>`, falling back to `FUDGE_ENV`; when both are set, `--env` takes precedence.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0015

### CFG-005 — Apply merge rules for base and overlay
**EARS:** The configuration loader shall replace scalars and arrays; for `[hosts.<name>]`, it shall merge by key and then field-level merge nested host keys: an overlay `ssh` or `host_key` replaces only that field while unset fields are inherited from the base entry (so an overlay `ssh` change preserves a base `host_key`), and arrays replace as a whole. For `[drivers.<name>]`, it shall merge by key and then field-level merge nested driver keys: a field present in the overlay replaces only that field while unset fields (including `type`, `host`, `service`, `database`, `globals`, `aliases`, `volume`, `path`, `primary`, `image`, and driver-specific keys) are inherited from the base entry; arrays replace as a whole. The environment overlay may set overlay-only top-level booleans `replace_hosts = true` or `replace_drivers = true` to clear the inherited base map before applying overlay entries; both keys are rejected in the base config and discarded from canonical merged output. In an environment overlay, setting a string scalar to the empty string clears the inherited value (the key is removed before defaults are applied), while the base layer continues to reject empty strings for scalar keys except `[metrics].textfile`.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0015

### CFG-006 — Express quiesce as one project-wide service array
**EARS:** The configuration shall express quiesce as a single `[quiesce] services` array of uncloud service names for the entire project. `[quiesce]` may declare optional `stop_grace` as a duration (default `30s`, minimum `1s`, maximum `10m`), normalized into the effective merged config and used as the Docker stop grace for quiesce stops.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0008

### CFG-007 — Disallow custom quiesce scripts
**EARS:** The configuration schema shall not accept custom quiesce scripts as a configuration mechanism.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0008

### CFG-008 — Declare drivers as stable named components
**EARS:** The configuration shall declare each driver under `[drivers.<name>]`, where the table key `<name>` is the stable component ID unique per project/env, with a `type`, a `host` naming an uncloud machine, optional `aliases`, and optional driver-specific keys including `primary` for multi-replica selection, `globals` (`iac` or `tar`) for postgres, and `volume`, `host_path`, `helper_image`, `owner`, and `mode` for sqlite per DRV-022/DRV-023. A driver `host` may be omitted: in a single-host environment it defaults to the sole host, and in a multi-host environment it is inferred from the compose service's single `x-machines` entry when present; the inferred host shall be persisted in the canonical merged configuration. An omitted host that cannot be resolved shall fail validation. A driver entry may declare optional `image` as an expected container image reference (when set, validated as a non-empty image reference, rejecting leading `-`, control/whitespace characters, and invalid syntax). When set, preflight, backup, restore, and live drill fail closed if the resolved container image differs; for offline drills, the signed run record image is authoritative per DRV-020 and the exact current-config image match does not apply. When omitted, the canonical merged config may populate `image` from the operator-local compose service image; for `postgres`, `mysql`, and `sqlite` drivers the resolved image after compose population must be non-empty and valid, and validation fails before any quiesce or mutation (raw layer loading permits omission when compose supplies the image). A `name` key inside a driver entry is unknown and rejected per CFG-003.
**Verify:** unit
**Stories:** US-001, US-018
**Decision:** ADR-0018

### CFG-009 — Validate driver host assignment at sync and run
**EARS:** `fudgectl` shall validate every driver's assigned host and quiesce service statically during `init`, `sync`, and config validation against the uncloud context machine list and operator-local compose declarations (service/volume/path existence and compose placement declarations). `fudge` shall validate live placement at run time per DRV-006 (service deployed and running on the assigned host and container resolution succeeds); `fudgectl sync` shall not inspect running Docker state.
**Verify:** contract
**Stories:** US-001, US-003
**Decision:** ADR-0018

### CFG-010 — Declare uncloud context and host SSH targets
**EARS:** The environment configuration shall declare `uncloud_context` and one `[hosts.<uncloud-machine-name>] ssh` target per host, including the coordinator declared in `[project].coordinator`. SSH targets shall accept `user@host` and `user@host:port`, with bracketed IPv6 (`user@[addr]` or `user@[addr]:port`) accepted; ports shall be 1–65535 and host identity comparisons ignore user and port. Each host entry may declare optional `host_key` containing operator-pinned OpenSSH `known_hosts` lines (`<key-type> <base64-key> [comment]`, optionally prefixed by a host token: hostname, IPv4, IPv6, or `[host]:port`; wildcards, negation, hashed hosts, `@` markers, control characters, and invalid ports are rejected) used for coordinator-to-peer and operator-to-host host-key verification per COORD-007 and ADR-0025; non-22 ports are formatted as `[host]:port`, and when a configured line names a different host (for example a WireGuard IPv4) than the operator SSH target, pinned known_hosts contains entries for both the configured host and the port-qualified operator SSH host. `[drill].live_target_env` is derived from sibling overlays and shall be rejected when declared in input config files.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0025

### CFG-011 — Validate machine names through the operator uc CLI
**EARS:** The fudgectl configuration validator shall validate declared machine names and metadata using the operator's `uc machine ls -o json --context <ctx>` output.
**Verify:** contract
**Stories:** US-001, US-012
**Decision:** ADR-0025

### CFG-012 — Resolve compose paths on the operator
**EARS:** The configuration shall declare compose path(s) under `[project].compose`, resolved on the operator, and compose files shall not be shipped to hosts.
**Verify:** unit
**Stories:** US-001, US-003
**Decision:** ADR-0007

### CFG-013 — Validate configuration against local compose files
**EARS:** The configuration validator shall load `.env` beside each compose file (operator process environment values take precedence over operator env-file values, which take precedence over `.env` values), resolve bare `$VAR` and `${VAR}`/`${VAR:-default}`/`${VAR-default}`/`${VAR:+alt}`/`${VAR:?message}` interpolation (unresolved variables without defaults are configuration errors), support YAML anchors, aliases, and merge keys with a bounded expanded node count, and resolve relative bind-mount paths relative to the compose file directory, then validate declared drivers and quiesce settings against operator-local compose files for service names, volume names, quiesce coverage, and bind mounts. Missing compose files are configuration errors surfaced while loading the environment configuration. It shall reject duplicate volume or path driver targets (same resolved Docker volume or resolved host path), shall automatically exempt `tmpfs` mounts and read-only (`:ro`/`read_only: true`) bind mounts from undeclared-storage validation, shall not count read-only (`:ro`/`read_only: true`) mounts as writers for quiesce coverage, and shall exempt only the datastore volume (named or anonymous) mounted at the postgres/mysql data directory or at a non-root directory containing the sqlite database path by the service using that driver, rejecting other undeclared volumes unless their mount target is listed in `[compose].ignore_mounts`. It shall enforce the supported datastore image policy: official postgres and mysql/mariadb repositories require the matching driver type, known unsupported datastore repositories (such as redis, valkey, mongo, and mongodb) are rejected, and application images whose repository merely contains a datastore marker (for example an exporter) are not misclassified. Service-level `secrets:` and `configs:` declarations are permitted on long-running services and are not treated as unsupported storage keys. One-shot or job services explicitly marked `restart: "no"` are exempt from quiesce coverage for declared volume/path mounts while remaining subject to undeclared-storage and driver-target validation; services without an explicit `restart: "no"` remain subject to quiesce coverage. The configuration may declare optional `[compose].ephemeral_services` (list of valid, unique compose service names for short-lived non-driver services) and `[compose].ignore_mounts` (entries of an absolute target path or `service:/absolute/target` with a valid service name); `ephemeral_services` shall not include a `[drivers.*].service` or a service mounting a declared driver volume/path target, and listed services are exempt only from unsupported storage-key/mount validation and unsupported datastore-image policy checks (quiesce coverage remains required for any service that mounts or writes declared driver storage); `ignore_mounts` exempts matching mount targets — bind mounts, named volumes, and anonymous volumes — from undeclared-storage validation, and an `ignore_mounts` entry that matches no mount in the merged compose model fails configuration validation. Invalid names, duplicate entries, and malformed entries fail configuration validation.
**Verify:** unit, contract
**Stories:** US-001, US-012
**Decision:** ADR-0007, ADR-0018

### CFG-014 — Declare drill host and cadence
**EARS:** The production environment configuration shall declare `[drill]` with the drill host SSH target when `offline_every` is not `"off"`, the non-production `live_context` when `live_every` is not `"off"`, and the `offline_every`, `live_every`, and `grace` cadence values, where a cadence value of `off` explicitly disables that drill cadence; a live-target env overlay per CFG-024 is exempt from declaring `[drill].host` and cadences. When `live_every = "off"`, `live_context` is not required, resolved, or validated even when inherited, and no `live_target_env` is derived. Omitted drill cadence/grace values shall be normalized into the effective merged config before validation, doctor, sync, or check derivation for all environments: omitted `offline_every` defaults to `30d`, omitted `live_every` defaults to `90d` (non-zero automated drill cadences; explicit `off` disables a cadence and doctor warns per DRL-012), and omitted `grace` defaults to `24h`. Operators that require disabled drills declare explicit `off`. The drill host SSH target shall satisfy the same SSH-target syntax rules as CFG-010 and shall be distinct from every production host SSH target and every live-target host SSH target (DRL-001); the production `[drill].live_context` shall equal the live-target env's `uncloud_context` when resolved by init/sync/doctor/live drill. The production `[drill]` table shall also carry the operator-resolved canonical key `live_target_env`, persisted by config loading from the matching live-target overlay (`uncloud_context` equal to `live_context`) and shipped to hosts in merged config. A host runtime with a configured `live_context` but unresolved `live_target_env` (or an operator runtime that cannot resolve the sibling overlay) shall fail closed at runtime. The production `[drill]` table may optionally declare `live_verify_command` as a non-empty string; absence disables it, while empty, whitespace-only, or values containing NUL, CR, or LF fail configuration validation. A live-target env overlay per CFG-024 shall not declare `[drill].live_verify_command` (declaration is a configuration error); it may be declared in the base config or another env overlay, and the production operator's merged config supplies the command. The value is non-secret operator configuration and shall not contain credentials; host runtimes never execute it, and the live-target identity handoff or pending result shall never supply or override it. The production `[drill]` table may declare optional `host_key` with the same pinned `known_hosts` syntax as CFG-010 for the standalone drill host; a live-target overlay shall not declare `[drill].host_key`, and the production drill `host_key` is never used for live-target hosts.
**Verify:** unit, contract
**Stories:** US-001, US-010, US-011
**Decision:** ADR-0023, ADR-0031

### CFG-015 — Declare project identity and canonical schedule
**EARS:** The configuration shall declare `[project]` with the project `name`, the `coordinator` uncloud machine name, and the canonical `schedule` expression. An omitted `coordinator` shall default to the sole host in a single-host environment and shall otherwise fail validation.
**Verify:** unit
**Stories:** US-001, US-004
**Decision:** ADR-0017

### CFG-016 — Declare retention policy keys
**EARS:** The configuration shall declare `[retention]` with `keep_last` and `keep_failed_days`.
**Verify:** unit
**Stories:** US-001, US-015
**Decision:** ADR-0024

### CFG-017 — Declare S3 endpoint and bucket
**EARS:** The configuration shall declare `[s3]` with the environment `endpoint` and `bucket`. The endpoint shall use `https://`; plain `http://` is accepted only for loopback hosts or when the explicit test opt-ins `FUDGE_ALLOW_INSECURE_S3=1` and `FUDGE_E2E_TEST_MODE=1` are both set, doctor fails on non-loopback plain HTTP without test mode, and doctor warns when loopback or test mode permits plain HTTP.
**Verify:** unit, contract
**Stories:** US-001
**Decision:** ADR-0024

### CFG-018 — Declare pinned signing public key
**EARS:** The configuration shall declare `[signing] public_key` with the base64 Ed25519 public key used as the primary verification key for signed run records, tombstones, drill markers, production quiesce state, prune state, and prune intent, and may declare `[signing] trusted_public_keys` as an array of additional base64 Ed25519 public keys accepted during rotation overlap and `[signing] historical_public_keys` as an array of `<base64-public-key>@<RFC3339 revoked_at>` entries accepted only per STO-007 for objects whose timestamp and S3 `Last-Modified` are at or before `revoked_at` and never used for new writes; validation shall parse and reject invalid, duplicate, or primary-duplicate keys as configuration errors. At startup, any host binary loading a signing private key shall verify its public half equals the pinned primary public key and fail closed on mismatch.
**Verify:** unit
**Stories:** US-001, US-019
**Decision:** ADR-0003

### CFG-019 — Accept canonical schedule forms
**EARS:** The configuration validator shall accept schedule forms `daily HH:MM` (24-hour coordinator local time; an unpadded hour such as `daily 2:00` is accepted and normalized to `daily 02:00`), `hourly` (every hour at :00), `every N h` where N is a positive divisor of 24 (1, 2, 3, 4, 6, 8, 12, 24), and `every N d` where N = 1 (equivalent to `daily 00:00`), and shall reject all other expressions including other `N` values. `every N h` fires at local times 00:00, 0N:00, … aligned to midnight with Healthchecks period N hours; expressions are evaluated in coordinator host local time and UTC is recommended.
**Verify:** unit, contract
**Stories:** US-001, US-004
**Decision:** ADR-0017

### CFG-020 — Declare optional lease TTL
**EARS:** The configuration shall accept an optional `[lease] ttl` duration used as the S3 project lease TTL per [safety.md](safety.md), defaulting to `15m` and enforcing a minimum of `2m` (cleanup handoff/heartbeat margin) and a maximum of `24h`.
**Verify:** unit
**Stories:** US-001, US-004
**Decision:** ADR-0019

### CFG-021 — Declare optional validation settings
**EARS:** The configuration shall accept optional `[validation] read_data_subset` and `dump_parse` settings used by backup validation per [backup.md](backup.md). Omitted `read_data_subset` defaults to `"5%"` and omitted `dump_parse` defaults to `false`, normalized into the effective merged config before validation; `read_data_subset` accepts a restic `--read-data-subset` value per BKP-008: a percentage `N%` with 0 < N ≤ 100, a positive integer byte count with an optional single-letter case-insensitive unit suffix `b`/`B`, `k`/`K`, `m`/`M`, `g`/`G`, or `t`/`T` (powers of 1024, for example `10M`, `10m`, or bare bytes), or a shard fraction `n/t` with positive integers 1 ≤ n ≤ t ≤ 256, and any other value fails configuration validation as a configuration error. It limits restic pack-file reads for `restic check`, not SQL rows.
**Verify:** unit
**Stories:** US-001, US-004
**Decision:** ADR-0024

### CFG-022 — Declare optional Healthchecks period and grace
**EARS:** The configuration shall accept optional `[healthchecks] period` and `grace` values that override the backup check's period and grace derived from the canonical schedule; drill checks derive period and grace from `[drill]` cadence and grace per [operations.md](operations.md).
**Verify:** unit, contract
**Stories:** US-001, US-017
**Decision:** ADR-0017

### CFG-023 — Reject drill host Docker install consent; require IaC-provisioned Docker
**EARS:** The configuration shall accept `[drill] install_docker` (default `false`) for compatibility, but `install_docker = true` is deprecated and rejected by validation; operators provision Docker via IaC per [provisioning.md](provisioning.md).
**Verify:** unit
**Stories:** US-002, US-003
**Decision:** ADR-0023

### CFG-024 — Declare live drill target context
**EARS:** The live drill context env overlay shall declare `[drill] live_target = true` so `fudgectl sync` installs no backup timer or service on its coordinator per [provisioning.md](provisioning.md) and [drills.md](drills.md). A live-target environment shall declare exactly one `[hosts.*]` entry and assign all components to it; a multi-host live drill target (more than one host, or any component assigned to another host) shall be rejected during configuration validation with a configuration error. A live-target overlay over a base config that declares production hosts or drivers shall set `replace_hosts = true` and `replace_drivers = true` per CFG-005 so the merged live-target config contains only the live-target host and components; otherwise the inherited multi-host or foreign-component entries fail validation, and the validation error shall include the exact `replace_hosts = true` or `replace_drivers = true` remediation hint. A live-target overlay is exempt from CFG-014's `[drill].host` and cadence requirements, and the production env's `[drill].live_context` shall resolve to a live-target env whose `uncloud_context` equals that `live_context` and whose single host is distinct from all production hosts and the standalone drill host. `live_target_env` is derived by the operator from the matching overlay and is not required in user-authored overlays; a live-target overlay declaring it is validated as a name.
**Verify:** unit, contract
**Stories:** US-011, US-018
**Decision:** ADR-0023

### CFG-025 — Declare operation deadlines
**EARS:** The configuration shall accept an optional `[deadlines]` table with duration strings `backup`, `prune`, `restore`, `offline_drill`, and `live_drill` defaulting to `30m`, `30m`, `45m`, `30m`, and `45m` respectively, normalized into the effective merged config before validation. Each configured deadline shall be at least `1m` and at most `24h`. When `[quiesce].services` is empty, `[deadlines].backup` shall be at least `1m`; otherwise it shall be at least the greater of the SAF-007 10-minute quiesce stop convergence budget and configured `[quiesce].stop_grace`, plus the SAF-008 normal quiesce-start retry and backoff budgets, rounded up to the next whole second (`16m2s` under current bounds), and values below the required minimum shall fail configuration validation as configuration errors with an error stating that minimum. `[deadlines].backup + [deadlines].prune` shall be at most `23h50m` (leaving the 5-minute finalization reserve and 5-minute adhoc wait margin within `24h`), so the derived backup unit deadline (backup + prune + 5m finalization reserve) and adhoc backup wait deadline (unit + 5m) shall each be at most `24h`. Durations use integer `d`/`h`/`m`/`s` tokens. Unknown keys, non-string or empty values, invalid durations, out-of-bounds values, and derived overflows shall fail configuration validation as configuration errors. Derived systemd `TimeoutStartSec` values, adhoc wait/SSH timeouts, prune deadlines, and restore/drill deadlines shall use the configured values, with defaults preserving the SAF-013 deadlines.
**Verify:** unit, contract
**Stories:** US-016
**Decision:** ADR-0026, ADR-0029

### CFG-026 — Declare optional restic transfer limits
**EARS:** The configuration shall accept an optional `[restic]` table with non-negative integer `limit_upload` and `limit_download` values in KiB/s; omitted or zero values mean unlimited, negative values fail configuration validation as configuration errors, and positive values shall be passed to every restic invocation as `--limit-upload` and `--limit-download`.
**Verify:** unit
**Stories:** US-001, US-004, US-005
**Decision:** ADR-0015, ADR-0024

### CFG-027 — Declare optional Prometheus textfile metrics
**EARS:** The configuration shall accept an optional `[metrics]` table with a `textfile` path; omitted or empty disables metrics, and a non-absolute path fails configuration validation as a configuration error.
**Verify:** unit
**Stories:** US-001, US-004, US-005
**Decision:** ADR-0015

## Canonical example configuration

This example is the canonical reference for all requirement files in `spec/requirements/`. It matches the layout generated by `fudgectl scaffold` (CLI-017): shared configuration lives in `fudge.toml`, and environment-specific values (`uncloud_context`, coordinator, S3, hosts, drill host/live context, quiesce, and drivers) live in `fudge.<env>.toml`.

Base `fudge.toml`:

```toml
schema = 1

[project]
name = "erpnext"
schedule = "daily 02:00"          # canonical schedule, not raw OnCalendar
compose = ["compose.yaml"]

[retention]
keep_last = 7
keep_failed_days = 7

[signing]
public_key = "base64-ed25519-public-key"   # private key stays on operator/coordinator (env.<env>.sh)

[lease]
ttl = "15m"

# Optional; scaffold omits this table and the defaults below apply (CFG-025).
[deadlines]
backup = "30m"
prune = "30m"
restore = "45m"
offline_drill = "30m"
live_drill = "45m"

[validation]
read_data_subset = "5%"
dump_parse = false

[healthchecks]
period = "24h"
grace = "1h"

[drill]
offline_every = "30d"
live_every = "90d"
grace = "24h"
```

Production overlay `fudge.production.toml`:

```toml
uncloud_context = "erpnext-prod"

[project]
coordinator = "host-a"
compose = ["compose.yaml"]

[s3]
endpoint = "https://s3.example.com"
bucket = "fudge-prod"

[hosts.host-a]
ssh = "root@10.0.0.10"
# host_key = "ssh-ed25519 AAAA... operator-pinned peer host key (optional)"

[hosts.host-b]
ssh = "root@10.0.0.11"

[drill]
host = "root@drill.example.com"   # standalone drill host, direct SSH (public IP/tailscale)
live_context = "erpnext-production-live"   # non-production uncloud context for live drills
install_docker = false

# [compose]
# ephemeral_services = ["migrate"]
# ignore_mounts = ["web:/var/cache/app"]

[quiesce]
services = ["web", "worker"]

[drivers.db]
type = "postgres"
host = "host-a"
service = "db"
database = "erpnext"
globals = "iac"
aliases = ["postgres"]

[drivers.data]
type = "volume"
host = "host-a"
service = "web"
volume = "app-data"

[drivers.config]
type = "path"
host = "host-b"
service = "worker"
path = "/etc/app/config"
```

Live-target overlay `fudge.production-live.toml`:

```toml
# Shares the production signing key (from fudge.toml) and S3 bucket.
uncloud_context = "erpnext-production-live"

[project]
coordinator = "erpnext-production-live-1"
compose = ["compose.yaml"]

[s3]
endpoint = "https://s3.example.com"
bucket = "fudge-prod"

[hosts.erpnext-production-live-1]
ssh = "root@10.0.0.20"

[drill]
offline_every = "off"
live_every = "off"
live_target = true

[quiesce]
services = ["web", "worker"]

[drivers.db]
type = "postgres"
host = "erpnext-production-live-1"
service = "db"
database = "erpnext"
globals = "iac"
aliases = ["postgres"]

[drivers.data]
type = "volume"
host = "erpnext-production-live-1"
service = "web"
volume = "app-data"

[drivers.config]
type = "path"
host = "erpnext-production-live-1"
service = "worker"
path = "/etc/app/config"
```

Because the base `fudge.toml` declares no hosts or drivers, the live-target overlay inherits none and does not need `replace_hosts`/`replace_drivers`; CFG-024 still requires those flags when a live-target overlay is applied over a base config that declares production hosts or drivers.

## Non-normative clarifications

The default config path is `fudge.toml` in the working directory; `--config` selects the base TOML file and the environment overlay is `fudge.<env>.toml` in the same directory. Live-target overlays are exempt from CFG-014 `[drill].host` and cadence declarations, and omitted drill cadences still normalize to the `30d`/`90d` defaults; when a cadence is explicitly `"off"`, its host or `live_context` may be omitted and doctor reports the disabled cadence as a warning. `[healthchecks]` overrides apply to the backup check only; the production `[drill].live_context`, when declared, must resolve to a live-target env whose `uncloud_context` equals it. The backup unit deadline (`backup + prune + 5m`) and adhoc wait (`unit + 5m`) are derived from `[deadlines]` and are not configured directly.
