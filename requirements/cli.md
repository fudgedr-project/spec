# CLI requirements

Owns the `fudgectl` command surface, flags, exit codes, dry-run contract, JSON output, `--map` precedence, and operator-facing invocation behavior. Configuration rules live in [config.md](config.md); workflow behavior in [backup.md](backup.md), [restore.md](restore.md), [drills.md](drills.md), [provisioning.md](provisioning.md), and [operations.md](operations.md); lease and failure rules in [safety.md](safety.md).

### CLI-001 — Expose the fudgectl command set
**EARS:** The `fudgectl` binary shall expose the commands `init`, `sync`, `doctor`, `backup run`, `backup list`, `restore`, `recover`, `extract`, `drill offline`, `drill live`, `verify`, `status`, `prune`, `repo rotate-key`, `config validate`, `config get`, `iam policy`, `keygen`, `scaffold`, and `help`.
**Verify:** unit
**Stories:** US-002, US-003, US-004, US-005, US-006, US-007, US-008, US-009, US-010, US-011, US-012, US-013, US-014, US-015
**Decision:** ADR-0001

### CLI-002 — Accept global environment and config flags
**EARS:** Every `fudgectl` command shall accept `--env` (or `FUDGE_ENV`), `--config`, `--env-file <path>` (or `FUDGE_ENV_FILE`), `--env-from-process` (or `FUDGE_SECRETS_FROM_ENV=1`), and `--json`. `--env-file` and `--env-from-process` shall be mutually exclusive and rejected with a usage error. `--version` shall be recognized only in the leading global position and shall not be matched inside command arguments or flag values. `--help`/`-h` shall print top-level help in the leading global position and per-command help after a command (CLI-018).
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0015

### CLI-003 — Use defined exit codes
**EARS:** The `fudgectl` binary shall exit 0 on success, 1 on operation or verification failure, and 2 on usage or configuration errors, including configuration and compose validation errors from `recover --plan` and machine-name validation errors from `uc`.
**Verify:** unit, contract
**Stories:** US-020
**Decision:** ADR-0001

### CLI-004 — Keep dry-run read-only
**EARS:** When `--dry-run` is passed to a mutating operation command that supports it (`init`, `sync`, `backup run`, `restore`, `recover`, `prune`, `drill offline`, `drill live`, `repo rotate-key`), `fudgectl` shall perform read-only validation and planning without acquiring the lease, calling quiesce, mutating targets or hosts, writing snapshots or records, or sending pings. `init --dry-run` and `sync --dry-run` shall run the read-only preflight and report planned hosts without installing or changing host state; `init` shall accept `--allow-tofu` and fail closed as a usage error without it when any declared host omits `[hosts.<name>].host_key` or when a declared standalone drill host omits `[drill].host_key`; `sync --dry-run` shall reject `--forget-unreachable-host` with a usage error (exit 2). Commands that do not support `--dry-run` — all read-only and utility commands (`verify`, `status`, `backup list`, `doctor`, `extract`, `config validate`, `config get`, `iam policy`, `keygen`, `scaffold`, `help`) — shall reject `--dry-run` with a usage error (exit 2) without performing their operation. Read-only restic operations (verify, preflight, prune dry-run, drill dry-run) shall pass `--no-lock` and create no repository objects; prune dry-run shall not require a signing key.
**Verify:** contract
**Stories:** US-004, US-007, US-010, US-011, US-019
**Decision:** ADR-0001

### CLI-005 — Support backup run flags
**EARS:** The `fudgectl backup run` command shall accept `--dry-run` and `--json`.
**Verify:** unit
**Stories:** US-005
**Decision:** ADR-0001

### CLI-006 — Support backup list over committed and failed records
**EARS:** The `fudgectl backup list` command shall list both committed and failed run records and shall accept optional `--limit <n>` (non-negative maximum), `--status <committed|failed>`, and `--since <RFC3339-time|duration>` filters; invalid filter values are usage errors (exit 2).
**Verify:** contract
**Stories:** US-006
**Decision:** ADR-0003

### CLI-007 — Support restore flags
**EARS:** The `fudgectl restore` command shall accept `--run`, `--map`, `--component`, `--allow-unbacked`, `--allow-major-version-upgrade`, `--dry-run`, `--yes`, and `--json`.
**Verify:** unit
**Stories:** US-007
**Decision:** ADR-0001

### CLI-008 — Support recover flags
**EARS:** The `fudgectl recover` command shall accept `--run`, `--map`, `--component`, `--allow-unbacked`, `--allow-major-version-upgrade`, `--dry-run`, `--plan`, `--skip-preflight`, `--yes`, and `--json`. `--skip-preflight` shall be accepted only with `recover --dry-run`; it validates run selection, component mapping, and stale-state blockers without target preflight so the two-phase IaC wrapper can validate arguments before phase-1 data-service deployment, while remaining read-only per CLI-004. `recover --plan --json` shall run offline without contacting hosts, S3, or acquiring a lease and emit `compose_files`, `phase1_services` (database driver services), effective compose volume `volumes` (`name` and `machine`), and `path_dirs` (`machine`, `ssh`, `path`, and optional configured `owner`/`mode`) derived from merged config and compose.
**Verify:** unit
**Stories:** US-008, US-009
**Decision:** ADR-0001

### CLI-009 — Support offline drill flags
**EARS:** The `fudgectl drill offline` command shall accept `--run`, `--dry-run`, `--repair-marker`, and `--json`; without `--repair-marker`, an invalid existing drill marker shall fail closed without resetting `last_success`.
**Verify:** unit
**Stories:** US-010
**Decision:** ADR-0023

### CLI-010 — Support live drill flags
**EARS:** The `fudgectl drill live` command shall accept `--run`, `--map`, `--allow-unbacked`, `--dry-run`, `--repair-marker`, `--yes`, and `--json`; without `--repair-marker`, an invalid existing drill marker shall fail closed without resetting `last_success`.
**Verify:** unit
**Stories:** US-011
**Decision:** ADR-0023

### CLI-011 — Require non-production live drill target
**EARS:** If the live drill target is the production context or is not the declared non-production `[drill] live_context`, then `fudgectl drill live` shall refuse the run.
**Verify:** contract
**Stories:** US-011
**Decision:** ADR-0023

### CLI-012 — Support prune flags
**EARS:** The `fudgectl prune` command shall accept `--dry-run`, `--yes`, and `--json`.
**Verify:** unit
**Stories:** US-015
**Decision:** ADR-0024

### CLI-013 — Emit JSON when requested
**EARS:** When `--json` is passed, `fudgectl` shall emit one JSON envelope `{"schema":"fudge/v1","command":<string>,"ok":<bool>,"data":<object|null>,"error":{"code":<string>,"message":<string>}|null}` with exit code per CLI-003 and error text redacted per STO-021.
**Verify:** unit
**Stories:** US-020
**Decision:** ADR-0001

### CLI-014 — Validate configuration offline
**EARS:** The `fudgectl config validate` command shall perform offline validation without contacting hosts, S3, or the restic repository: merged config layers and schema, compose files, the configured secret source (`env.<env>.sh` mode and declarative parsing, an explicit `--env-file`, or the `--env-from-process` allowlist), role secret completeness and signing-key parity for the coordinator (and peers, drill host, and live target when configured), and live-target isolation. Role secret checks shall cover only roles required by the effective config: the drill role is required only when `[drill].offline_every` is not `"off"` or `[drill].host` is set; the live-target role is checked only when `[drill].live_context` resolves to a live-target env; peer credentials are required for peer hosts. When a configured peer or drill role would fall back to `RESTIC_PASSWORD` because its role-specific restic password is unset or equal to `RESTIC_PASSWORD`, or when configured peer and drill role passwords are equal to each other, it shall report a non-fatal advisory warning naming the role and key; fallback or equality alone shall not fail validation. It shall exit 0 only when every check passes, print a checklist in text mode, and include `valid`, `project`, `env`, `config_path`, and `checks` in JSON data. Any failed check shall exit 2 with a usage error.
**Verify:** unit
**Stories:** US-002
**Decision:** ADR-0001, ADR-0032

### CLI-015 — Print merged canonical configuration
**EARS:** The `fudgectl config get` command shall load and validate the merged configuration for `--env` without requiring target access or a signing private key, print the canonical TOML in text mode, and include both the parsed `config` object and `canonical_toml` string in JSON data. It shall accept an optional dot path and `--raw`/`--lines`: `--raw` prints the merged config JSON (or the unquoted path value), `--lines` prints list items or sorted map keys one per line and requires a dot path, and both flags are mutually exclusive.
**Verify:** unit
**Stories:** US-002
**Decision:** ADR-0015

### CLI-016 — Generate signing keys safely
**EARS:** The `fudgectl keygen` command shall require no environment and shall accept `--out <path>` and `--print-private-key`; at least one of the two shall be required. With `--out`, it shall create a new private-key file with mode 0600 and fail if the path already exists. The private key shall never appear on stdout or in JSON data unless `--print-private-key` is explicitly passed. JSON data shall include `public_key` and, when written, `private_key_file`; `private_key` shall be present only when explicitly printed.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0015

### CLI-017 — Scaffold starter configuration and keys
**EARS:** The `fudgectl scaffold` command shall accept `--env` (CLI-002), defaulting to `production` when neither `--env` nor `FUDGE_ENV` is set, and shall accept `--dir <path>` (default `.`), `--project <name>` (default `example`), `--with-live-target`, `--only-env`, `--only-live-target`, and `--json`. `--only-env` and `--only-live-target` shall be mutually exclusive; `--only-live-target` implies `--with-live-target`, and `--only-env` with `--with-live-target` generates both env files. It shall validate project and environment names before writing. In normal mode it shall generate `fudge.toml` with the shared base configuration (schema, project name/schedule/compose, retention, and signing public key), omitting optional defaults that would override schedule-derived behavior (lease, validation, healthchecks, and drill cadence/grace defaults), `fudge.<env>.toml` with environment-specific values (`uncloud_context`, coordinator, S3 endpoint/bucket, hosts, drill host and live context/cadence, quiesce services, and drivers), `env.<env>.sh` with mode 0600 embedding the generated signing private key as `FUDGE_SIGNING_PRIVATE_KEY`, `fudge.<env>.signing.pub` with mode 0644, `compose.yaml`, and `.gitignore`, embedding the public key in `fudge.toml`; no separate private-key file shall be written. Existing `compose.yaml` and `.gitignore` files shall be kept unchanged rather than failing, and an existing `.gitignore` that does not ignore `env.*.sh` shall produce a warning in the result; any other existing target file shall fail with a usage error (exit 2) without overwriting or leaving partial files. `env.<env>.sh` shall include distinct `RESTIC_PASSWORD_PEER` and `RESTIC_PASSWORD_DRILL` placeholders. With `--only-env`, only the env file(s) shall be generated; if `fudge.toml` already exists, its `[signing].public_key` shall be reported and `FUDGE_SIGNING_PRIVATE_KEY` left empty for the operator to fill, otherwise a keypair shall be generated and embedded as in normal mode. With `--only-live-target`, only `fudge.<env>-live.toml` and `env.<env>-live.sh` (0600) shall be generated. Generated templates shall contain no other secret values and the private key shall never be printed to stdout or JSON. With `--with-live-target` in normal or only-env mode, `env.<env>-live.sh` (0600) shall also be generated. Success shall return a structured result containing `dir`, `project`, `env`, `public_key` when known, the generated file paths, `files` (created paths), warnings when applicable, and `next_steps`; next steps for normal and `--only-env` modes shall cover `config validate`, `iam policy`, `init`, `sync`, `doctor`, `backup run`, and `drill` in that order, while `--only-live-target` next steps shall cover `config validate`, `iam policy --role live-target`, `sync`, `doctor`, and `drill live`.
**Verify:** unit
**Stories:** US-001
**Decision:** ADR-0015

### CLI-018 — Provide per-command help
**EARS:** `fudgectl --help`/`-h` in the leading global position shall print top-level usage, the command list, and global flags. `fudgectl <command> --help` and `fudgectl <command> <subcommand> --help` (including `backup run|list`, `drill offline|live`, and `config validate|get`) shall print the command's usage, flags with defaults, and a short description without requiring `--env` or touching targets. `fudgectl help [cmd]` shall be equivalent to `fudgectl [cmd] --help`, printing top-level help with no argument and per-command help with a command or subcommand argument, without requiring `--env` or touching targets. With `--json`, help shall emit a `help` envelope whose data contains `command` and `usage`. Command and flag help shall be generated from the same declarative command/flag metadata registry that drives command dispatch and flag parsing. Top-level help shall list every registered command and subcommand (grouped as `command|subcommand`) and the global flags; per-command help shall print the command's usage, short description, and every registered command-specific flag with its default and description; no unregistered flag shall be documented or accepted. A unit test shall enumerate the metadata and assert that the documented command, subcommand, flag, default, and short-description sets match the registry across top-level help, per-command help, and `fudgectl help [cmd]` output, that the JSON help envelope reports the same command and usage text, and that the parser accepts every registered flag and rejects unregistered flags; assertions shall compare structured metadata rather than whitespace formatting.
**Verify:** unit
**Stories:** US-020
**Decision:** ADR-0001

### CLI-019 — Confirm destructive operations
**EARS:** Non-dry-run `restore`, `recover`, `prune`, `drill live`, `repo rotate-key`, and `sync --forget-unreachable-host` shall require either `--yes` or an interactive terminal confirmation. When stdin is not a terminal and `--yes` is absent, `fudgectl` shall fail with a usage error (exit 2) before loading config or mutating anything. When stdin is a terminal, confirmation shall print to stderr the command, environment, config path, and, when available, project, run ID, hosts, and components; it shall proceed only on `y` or `yes` (case-insensitive) and otherwise abort with exit 1. `--dry-run` shall never prompt and shall not require `--yes`; `sync --forget-unreachable-host` rejects `--dry-run` as a usage error. `--yes` shall be consumed by `fudgectl` and not forwarded to the coordinator binary. When `--run` and `--yes` are both supplied, confirmation shall not perform an S3 latest-run lookup. Prompt text shall be redacted per STO-021, JSON stdout shall remain clean, and when both `--yes` and `--json` are set the confirmation summary shall not be written to stderr.
**Verify:** unit
**Stories:** US-007, US-008, US-009, US-011, US-015, US-019
**Decision:** ADR-0001

### CLI-020 — Emit progress for long mutating commands
**EARS:** For human-mode (`--json` absent or false) executions of `init`, `sync`, `restore`, `recover`, `prune`, `drill offline`, `drill live`, and `repo rotate-key`, `fudgectl` shall emit a concise progress line to stderr before executing the operation. Progress lines shall be redacted per STO-021, shall not alter stdout, and shall not be emitted in JSON mode.
**Verify:** unit
**Stories:** US-002, US-004, US-007, US-008, US-010, US-011, US-015, US-019
**Decision:** ADR-0001

### CLI-021 — Extract one component read-only
**EARS:** The `fudgectl extract` command shall require `--component <name>` and `--to-dir <path>` (absolute or resolved against the working directory), accept optional `--run <id>` and `--json`, and shall not acquire a lease, lock the restic repository, or mutate any configured target. It shall verify the selected committed run record and component manifest, extract postgres components as `<to-dir>/db.dump` (or the verified tar entries when `globals = "tar"`), mysql components as `<to-dir>/db.sql`, and sqlite components as `<to-dir>/db.sqlite` after verifying `stream_sha256`, and extract volume/path components as a verified tree or file under `<to-dir>` after `tree_manifest` verification. For version-4 tree manifests (with version-2/version-3 compatibility), non-root extraction verifies the ownership-independent `tree_content_hash` (content and mode) because restic cannot preserve arbitrary uid/gid as a non-root operator; root extraction verifies the exact `tree_hash` including ownership. It shall fail closed with a usage error if `<to-dir>` already exists and shall remove partial output on failure.
**Verify:** unit
**Stories:** US-007, US-018
**Decision:** ADR-0021

### CLI-022 — Generate role-scoped IAM policy documents
**EARS:** The `fudgectl iam policy` command shall require `--role <coordinator|peer|drill|live-target|operator-ro>` and shall accept the global `--config`, `--env`, and `--json` flags (CLI-002). It shall run offline without contacting hosts, S3, the restic repository, or Healthchecks, without acquiring a lease, and without requiring a signing private key; it shall load and validate the merged configuration for the selected environment (and resolve `env.<env>.sh` when present) and substitute `<bucket>`, `<project>`, `<env>`, and, for `live-target`, `<target-env>` from configuration into the role's prefix-scoped S3 policy document per STO-016, STO-017, and STO-022. For `--role live-target`, `<env>` shall be the production source env and `<target-env>` shall be the live-target env name, resolved from sibling overlays (`[drill].live_target` on the current env or the production env's `[drill].live_context`), failing closed when resolution is ambiguous or unavailable; other roles shall fill `<env>` with the selected env and leave `<target-env>` empty. In text mode it shall print only the policy JSON document; with `--json` it shall emit the CLI-013 envelope whose data contains `role` and `policy`. Missing or unknown roles, invalid or missing configuration, unresolved live-target envs, and invalid generated JSON shall fail with a usage error (exit 2). The emitted policies shall match the role scopes and templates owned by STO-016, STO-017, and STO-022; command help and documentation shall note that Cloudflare R2, Backblaze B2, MinIO, and Hetzner Object Storage use provider-specific policy syntax and scope controls equivalent to the AWS IAM templates.
**Verify:** unit
**Stories:** US-001, US-019
**Decision:** ADR-0022, ADR-0023

### CLI-023 — Rotate per-role restic repository keys
**EARS:** The `fudgectl repo rotate-key` command shall require `--role <peer|drill|live-target|coordinator>`, accept `--dry-run`, `--yes`, and `--json`, and require the role-specific password (`RESTIC_PASSWORD_PEER`, `RESTIC_PASSWORD_DRILL`, `RESTIC_PASSWORD_LIVE_TARGET`, or `RESTIC_PASSWORD_COORDINATOR`) in the operator env source; it shall fail closed as a usage error when that role password is missing, is shorter than 8 bytes after `op://` resolution, has leading/trailing whitespace or control characters, or equals the coordinator `RESTIC_PASSWORD`. Using the coordinator key (`RESTIC_PASSWORD`) for repository authentication, it shall identify role keys by restic key `userName` tag `fudge:<project>:<env>:<role>` where `<role>` is `peer`, `drill`, `live-target`, or `coordinator`, probe whether the configured role password already opens the repository (failing closed if it authenticates as an untagged or other-role key), add a new tagged role key via `restic key add --user <tag> --host fudgedr --new-password-file /proc/self/fd/3` when needed (supplying the new password only through an inherited anonymous pipe on fd 3, never a temporary file, argv, or logs), run the full `sync` reconciliation so the rotated role receives the new `RESTIC_PASSWORD` in rendered `fudge.env` (for `live-target`, syncing the configured live-target environment with the new role password), and only after sync succeeds remove prior role-tagged keys via `restic key remove`; for `coordinator`, after sync succeeds it shall also remove the previous coordinator key that authenticated the rotation once a tagged coordinator key is active, and the operator shall update `RESTIC_PASSWORD` in the env source to the new value and remove `RESTIC_PASSWORD_COORDINATOR`. It shall never remove the active role key (including when the configured role password already authenticated and no new key was added), the newly active coordinator key, untagged keys (except the previous coordinator key during coordinator rotation), or keys tagged for another role. Repository key mutations shall run on the coordinator under project-lease exclusion (separate leases for add and remove); on remove, only IDs confirmed absent from a fresh full-ID key list shall be treated as idempotent, while authentication, transport, lease-loss, malformed-ID, or tag-mismatch errors shall fail closed. When the target role host is compromised, it shall be removed from config or its role disabled before rotation so sync does not deliver the new key to it; on sync failure, prior role keys shall be retained and the error shall report the new key ID; re-running the command shall resume without creating duplicate keys when the configured role password already authenticates. `--dry-run` shall perform only read-only repository key listing/probing (`--no-lock`) on the coordinator without acquiring a lease or mutating repository keys or hosts; a wrong-password probe (restic exit 12) indicates a new key would be added, while any other restic or transport error shall fail closed with redacted output per STO-021. Non-dry-run execution shall require `--yes` or interactive terminal confirmation per CLI-019 and emit a progress line per CLI-020. JSON data shall include `role`, `key_id` (empty when `--dry-run` would add a new key), `added`, `previous_key_ids` (tagged non-active keys to be removed after sync, plus the previous coordinator key for `--role coordinator`), `removed_key_ids` (empty until remove succeeds), and the sync result summary (omitted/null on dry-run or sync failure).
**Verify:** unit, contract
**Stories:** US-019
**Decision:** ADR-0022, ADR-0032

## Non-normative clarifications

The JSON envelope schema is defined in CLI-013; commands that do not support `--dry-run` reject it with exit 2 per CLI-004. `keygen` prints the private key only when `--print-private-key` is passed; `scaffold` writes the generated private key only to `env.<env>.sh` and never prints it to stdout or JSON. Destructive commands accept `--dry-run` to plan without confirmation, except `sync --forget-unreachable-host`, which rejects `--dry-run` per PROV-015; `--yes` is required only for non-interactive non-dry-run execution. `config validate` is offline and does not replace `doctor`, which also checks hosts, S3, repository, leases, and drills.
