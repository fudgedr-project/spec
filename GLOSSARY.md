# Glossary

Canonical terms used across the specification. Use these names exactly; do not introduce synonyms in requirements.

| Term | Definition |
|---|---|
| **fudgedr** | The project and specification as a whole. Not the name of a binary. |
| **fudgectl** | Operator-side CLI binary (`fudgectl <command>`), runs on the operator machine. |
| **fudge** | One-shot host binary installed by `fudgectl`; runs under systemd on the coordinator and over SSH on peers/drill host. |
| **operator** | Human or automation with the IaC repo, `uc` CLI, SSH access to hosts, and the secrets source. |
| **project / env** | An uncloud project and one environment (for example `prod`, `staging`); the namespace for config, host directories, S3 prefixes, and systemd units. |
| **base config** | `fudge.toml`, schema 1, strict (unknown keys rejected). |
| **env overlay** | `fudge.<env>.toml`, schema 1, strict; merged over the base config. |
| **env file** | `env.<env>.sh`, resolved locally on the operator (including `op read`); supplies secret/env values only, never config structure. |
| **merged config** | Result of base + env overlay merge, shipped to hosts as `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/fudge.toml`. |
| **rendered env** | Root-owned 0600 `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/fudge.env` written from the resolved env file. |
| **component** | A configured driver entry identified by its stable table key under `[drivers.<name>]`; unique per project/env. A `name` key inside the table is rejected; aliases do not change component identity (ADR-0018). |
| **driver** | A component type: `postgres`, `mysql`, `sqlite`, `volume`, or `path`. |
| **alias** | Optional previous component name listed in a driver entry, used for restore mapping. |
| **coordinator host** | The host selected by `[project].coordinator` that runs the systemd timer and owns cluster-mutating orchestration. |
| **peer host** | A non-coordinator host in the uncloud cluster; executes assigned steps over SSH from the coordinator. |
| **drill host** | Standalone Linux host with systemd outside the uncloud cluster that runs offline drills. |
| **live drill context** | Declared non-production uncloud context (`[drill] live_context`) used as the target of live drills. |
| **live-target env** | The environment overlay whose `[drill] live_target = true` and whose `uncloud_context` equals `[drill] live_context`; its single host is the live drill target and must be distinct from every production host and the standalone drill host. |
| **identity handoff** | Operator-to-live-target verification data passed in the live-drill host command: source project/env, production context, live context, production S3 endpoint/bucket, production signing public key, and production machine list. The target coordinator verifies these fields before acquiring the lease or touching the live context (DRL-013). |
| **media kind** | Component storage shape recorded in the run record and checked at restore: `stream` for postgres/mysql/sqlite, `volume` for Docker volume mounts, and `path` for host paths. |
| **scoped key** | Sanitized collision-free namespace prefix `<project>-<env>-<first8hex(sha256(project+"\x00"+env))>` used for Healthchecks check slugs and ownership tags. |
| **probe namespace** | Dedicated non-state S3 namespace for conditional-write probe objects: `<project>/<env>/probes/` for production probes and `<project>/<env>/live/<target-env>/probes/` for live-control probes. Production `state/` is never used for probes (OPS-016). |
| **live probe namespace** | Dedicated live control key prefix `<project>/<env>/live/<target-env>/probes/` used for OPS-016 and OPS-026 conditional write/delete probes; the exact production `locks/lease.json` object is only read, never mutated, by doctor. |
| **safety copy** | Deterministic per-operation target copy created by rename-aside during a live swap (volume/path), as a database safety copy (postgres/mysql), or as an online `.backup` copy before in-place `.restore` (sqlite), verified, recorded in quiesce state, and retained through checks and on failure per RST-001/RST-009. |
| **uncloud context** | The `uc` context name (`uncloud_context`) identifying the cluster; production and live-drill contexts are distinct. |
| **run ID** | UTC time-sortable identifier with a random suffix for one backup or drill attempt. |
| **run record** | Signed JSON record written under `<project>/<env>/runs/` with status `committed` or `failed`; the commit point for a backup. |
| **committed / failed** | Run record status: `committed` is validated and eligible for restore/retention; `failed` is retained for inspection and never selected. |
| **snapshot** | A restic snapshot tagged with project, env, host, run ID, and `component=<component-id>`; one per component per host per run. |
| **restic repo** | The shared repository at `<project>/<env>/restic` in the env's S3 bucket. |
| **control prefixes** | Non-repository S3 prefixes: `runs/`, `drills/`, exact `locks/lease.json`, `state/`, `probes/`, and live-drill control `<project>/<env>/live/<target-env>/` under `<project>/<env>/`. |
| **lease** | S3 conditional-write lock at `<project>/<env>/locks/lease.json` fencing all mutating operations. |
| **quiesce** | Stopping the configured app/writer services via the uncloud API before backup or restore, and starting them after. |
| **quiesce state** | Persisted JSON at `<project>/<env>/state/quiesce.json` for production operations or `<project>/<env>/live/<target-env>/state/quiesce.json` for live drills, recording schema, project/env, run ID, services, phase, mutated state, coordinator, timestamp, and cleanup resources. |
| **offline drill** | Data-only restore of a committed run on the drill host into scratch volumes/temp dirs and throwaway DB containers, with per-driver checks and cleanup. |
| **live drill** | Restore of a committed run into the declared non-production live drill context, with per-driver checks; production is untouched. |
| **restore** | Operator-initiated restore of the latest or a specific committed run into current hosts, with app services stopped/restarted around it. |
| **recover** | Recovery profile of the restore engine used between IaC data and app phases; leaves app services stopped/absent. |
| **prune** | Retention operation (`restic forget --prune`) run under the lease after a validated backup or via `fudgectl prune`. |
| **marker** | Signed drill result JSON at `<project>/<env>/drills/<offline|live>/latest.json` recording last attempt/result and last success. |
| **doctor** | `fudgectl doctor` health and preflight checks; non-zero exit on failures; informational advisories are reported without warnings. |
| **sync** | `fudgectl sync`, the idempotent reconciler for declared hosts, binaries, config, env, timers, and healthchecks. |
| **init** | `fudgectl init`, the one-time bootstrap for hosts, keys, binaries, config, drill host, and restic repository. |
| **dry-run** | Read-only validation/plan mode for mutating operation commands that support it (`init`, `sync`, `backup run`, `restore`, `recover`, `prune`, `drill offline`, `drill live`, `repo rotate-key`); never acquires the lease, calls quiesce, mutates targets or hosts, writes records/snapshots, or pings. `init --dry-run` and `sync --dry-run` run the read-only preflight and report planned hosts without changing host state. Commands that do not support `--dry-run` (`verify`, `status`, `backup list`, `doctor`, `extract`, `config validate`, `config get`, `iam policy`, `keygen`, `scaffold`, `help`) reject it with a usage error (exit 2) per CLI-004. |
| **canonical schedule** | Schedule expression in config (for example `daily 02:00`, `hourly`, `every N h/d`) from which systemd `OnCalendar=` and Healthchecks period/grace are derived. |
| **Healthchecks check** | healthchecks.io check provisioned per project/env: `<project>-<env>-<first8hex(sha256(project+"\x00"+env))>-backup`, `-offline-drill`, `-live-drill`. |
| **SLA (drill)** | Configured drill cadence and grace (`offline_every`, `live_every`, `grace`); doctor fails when a drill is overdue. |
| **e2e fixture** | The Tier 3 test harness and declared configuration that defines the e2e test environment host inventory, test project/env configs and contexts, fresh disposable logical bucket namespace/prefix over the shared e2e upstream bucket, and test-scoped Healthchecks checks. |
| **e2e test environment** | The dedicated Tier 3 fixture: every host declared by the e2e fixture for the test Uncloud cluster, live drill context, standalone drill host, and recover target hosts, plus the fresh disposable logical bucket namespace/prefix over the shared e2e upstream bucket and, when enabled, test-scoped Healthchecks checks; distinct from real production and unrelated project/envs. |
| **e2e ownership lock** | The exclusive lock acquired by the e2e suite for one invocation of the e2e test environment, with a unique invocation ID, stored outside test-owned host state, renewed while active, held through tests and teardown, verified before cleanup or teardown mutations, and released on termination. |
| **dirty host** | A host in the e2e test environment retaining residual test-owned state, including test project/env namespace files, systemd units, timers, or processes, test-labeled Docker or Uncloud resources, test scratch, staging, or safety artifacts within paths, volumes, or database names owned by the e2e fixture, or SSH trust entries for keys owned by the e2e fixture. |
| **clean baseline** | The e2e test host state with required host prerequisites present (Debian 13, operator SSH access, uncloud on test cluster and live drill context hosts, and Docker where required), no test project/env initialization state (`/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/` files for the test project/env and test project/env systemd units or timers), and no residual test-owned state; shared binaries, firewall rules, and unrelated project/env state are preserved. Baseline S3 checks compare content fingerprints (ETag/size and bounded SHA-256 for `runs/` and `restic/`), not only key names. |
| **test-owned state** | State in the e2e test environment attributable to the test project/env by its host namespace or systemd unit names per PROV-012, by labels or names assigned by the e2e fixture (including paths, volumes, and databases owned by the e2e fixture), or for SSH trust entries by a key fingerprint owned by the e2e fixture; unmarked or ambiguous state that could be test-owned fails closed per the e2e harness contract in `fudgedr/e2e/README.md`. |

## Retired or avoided terms

- **"fudge" for the project**: use **fudgedr**; reserve **fudge** for the host binary.
- **"backup manifest"**: not used; the signed **run record** is the commit point.
- **"drill container"**: use **throwaway DB container** in offline drill context.
