# Storage and evidence requirements

This file owns S3 layout, restic repository structure, snapshot tags, run IDs, signed run records, signing keys, retention evidence rules, single-bucket constraints, and secrets/credentials. Backup and prune flow belong to [backup.md](backup.md); lease locking to [safety.md](safety.md); config schema and merge rules to [config.md](config.md); CLI surface to [cli.md](cli.md); driver dump details to [drivers.md](drivers.md).

### STO-001 — Environment-specific S3 settings in env secrets
**EARS:** S3 credentials shall be defined per environment in `env.<env>.sh` and resolved locally on the operator; the S3 endpoint and bucket are declared in config per [config.md](config.md).
**Verify:** contract
**Stories:** US-001, US-003
**Decision:** ADR-0015

### STO-002 — One shared restic repo per project/env
**EARS:** Each project/env shall use one shared restic repository in the environment's bucket, with all production hosts in the environment writing to it.
**Verify:** contract
**Stories:** US-002, US-004
**Decision:** ADR-0024

### STO-003 — Disjoint control prefixes
**EARS:** The system shall use disjoint prefixes under the bucket: `<project>/<env>/restic` for the restic repository, `<project>/<env>/runs/` for signed run records and signed tombstones, `<project>/<env>/drills/` for signed drill markers (including archived malformed markers), `<project>/<env>/locks/` for the exact S3 lease object `locks/lease.json`, `<project>/<env>/state/` for production quiesce state, prune state, prune intent, and signed operator sync state `state/sync.json`, `<project>/<env>/probes/` for production conditional-write probes, and the live control namespace `<project>/<env>/live/<target-env>/` for live-drill quiesce state, pending results, probes, and the live control lease `<project>/<env>/live/<target-env>/locks/lease.json`. Production state writes shall never target `live/`; live-drill control writes shall never target production `state/`; probe objects shall never target production `state/`.
**Verify:** contract
**Stories:** US-002, US-003
**Decision:** ADR-0003, ADR-0024

### STO-004 — Snapshot tags and cardinality
**EARS:** Each snapshot shall be tagged with project, env, host, run ID, and `component=<component-id>` (the `[drivers.<name>]` table key), with snapshots grouped by run ID tag.
**Verify:** unit, contract
**Stories:** US-004, US-013
**Decision:** ADR-0024

### STO-005 — Run ID format and UTC timestamps
**EARS:** Each run ID shall be UTC time-sortable with a random suffix, and run start and finish timestamps shall be recorded in UTC on hosts with NTP or chrony.
**Verify:** unit, contract
**Stories:** US-004
**Decision:** ADR-0003

### STO-006 — Signed run record content
**EARS:** The coordinator fudge shall write a signed run record atomically after validation succeeds (`committed`) or on failure (`failed`), containing schema version 1, run ID, project, env, status, start and finish timestamps, config hash, `expected_components` (the full expected component name set for the run), components with name, host, type, snapshot ID, media kind, and (for postgres/mysql/sqlite components) `uncompressed_bytes` (non-negative integer; for postgres the recorded database's `pg_database_size(database)`, for mysql `COALESCE(SUM(data_length + index_length), 0)` from `information_schema.tables` for the recorded database, and for sqlite the `.backup` copy size; write paths reject missing `uncompressed_bytes` for newly written postgres/mysql/sqlite component records, loaders and eligibility accept absence as legacy for postgres/mysql and apply the RST-001 fallback (sqlite records missing `uncompressed_bytes` fail preflight closed), and negative or non-integer values fail validation on every path), verification manifest (`version`; current database manifests use version 3 for postgres/mysql and version 2 for sqlite with unambiguous quoted schema-qualified table keys (`"schema"."table"` for postgres, `` `database`.`table` `` for mysql, `"main"."table"` for sqlite), legacy version-1 and version-2 manifests using `schema.table` for postgres and table-only keys for mysql remain accepted for eligibility and verification with legacy object-selection semantics; for postgres/mysql/sqlite: `tables` mapping each table to its exact row count, `objects` listing views/routines/triggers/events, postgres materialized views/extensions, and sqlite views/triggers, and `stream_sha256` (64 lowercase hex) of the dump bytes; for volume/path: `file_count`, `total_bytes`, and `tree_hash` (64 lowercase hex) with current version-5 tree manifests including root directory metadata and all entries with mode including special setuid/setgid/sticky bits (`0o7777`), uid, and gid and legacy version-2, version-3, and version-4 tree manifests remaining accepted, plus `tree_content_hash` (64 lowercase hex) hashing the same sorted entries with mode and content but without uid/gid for version-3/4/5 manifests; `empty=true` only for explicitly empty components; counts and bytes non-negative; directory-only trees and view/routine-only databases are valid with `empty=false`), and (for postgres/mysql/sqlite components) database engine, version, image, and database (the configured path for sqlite), plus (for mysql) charset and collation, (for postgres) the recorded `globals` policy and optional `postgres_database` metadata (encoding, collate, ctype, locale provider/locale, owner, ACL entries, and `pg_db_role_setting` role/GUC settings), restic-check summary, verification summary, tool versions, and error or reason. For postgres components using the recorded `globals=tar` policy, the verification manifest shall include `globals_sha256` (64 lowercase hex) equal to the SHA-256 of the `globals.sql` bytes, including the hash of an empty file; missing or mismatched `globals_sha256` fails validation, restore, extract, and drill. `globals.sql` shall be rejected if it contains psql meta-commands, except a properly paired `\restrict` / `\unrestrict` marker pair emitted by modern `pg_dumpall` (comments stripped and the paired markers removed before idempotent apply). A committed component without a valid verification manifest or a component set that does not cover `expected_components` is not eligible for restore or drill. Signed tombstones at `runs/tombstones/<run-id>.json` use a distinct signing domain and bind schema, run ID, project, env, timestamp, and actor; tombstoned records remain for audit and are ineligible.
**Verify:** contract, unit
**Stories:** US-004, US-013
**Decision:** ADR-0003, ADR-0020

### STO-007 — Signed record and state signature verification
**EARS:** The system shall verify each run record's, tombstone's, drill marker's, production quiesce state's, prune state's, and prune intent's Ed25519 signature against the configured primary public key, any key in `[signing] trusted_public_keys`, or a key in `[signing] historical_public_keys` encoded as `<base64-public-key>@<RFC3339 revoked_at>`; signatures made with unknown keys fail closed. Envelope verification shall reject unknown envelope fields and trailing data. Verification trust keys are configuration, not secrets, and remain accepted during key-rotation overlap windows until explicitly revoked. Historical keys are verification-only, never used for new writes, and accept only objects whose signed creation/timestamp field is at or before `revoked_at` and whose S3 `Last-Modified` metadata is present and at or before `revoked_at`: run records use `started_at`/`finished_at` with run-ID time bounds, tombstones use their tombstone timestamp, drill markers use marker and attempt timestamps, quiesce state and prune state use `timestamp`, and prune intent uses `created_at`; post-revocation objects signed by a historical key or missing verifiable timestamps or `Last-Modified` fail closed. Corrupt or unverifiable tombstones are scoped to their own run ID and do not fail listing other runs.
**Verify:** unit, contract
**Stories:** US-013, US-019
**Decision:** ADR-0003

### STO-008 — Failed runs write failed records
**EARS:** When a run fails after the coordinator has acquired the project lease, the coordinator fudge shall write a failed run record so that backup listing, retention, and doctor can reason about it. Failures before lease acquisition (including lease contention, coordinator/context/signing-key verification failure, and conditional-write probe failure) are attempts per OPS-006 recorded via pings, drill markers, or logs and shall not write a run record without the lease (SAF-004).
**Verify:** contract, unit
**Stories:** US-006, US-013
**Decision:** ADR-0003

### STO-009 — Only committed verified records eligible
**EARS:** The system shall treat only committed, verified run records with a complete, valid, snapshot-tied verification manifest for every component and full coverage of `expected_components` per STO-006, and not tombstoned, as eligible as a restore or drill source or as a retained committed backup point; failed, incomplete, partial, manifest-less, or tombstoned records are retained only for inspection per [backup.md](backup.md).
**Verify:** unit, contract
**Stories:** US-007, US-013, US-015
**Decision:** ADR-0003, ADR-0020

### STO-010 — Run record is the commit point
**EARS:** The system shall not maintain a separate restic manifest, using the signed run record as the commit point while snapshots remain plain restic data.
**Verify:** contract
**Stories:** US-004
**Decision:** ADR-0003

### STO-011 — Serialized mutating operations under the project lease
**EARS:** The system shall serialize all backup runs and other mutating operations under the single S3 project lease per SAF-004; within one backup run the coordinator shall execute local and peer host dumps in parallel, and restic shared locks are defense-in-depth rather than a concurrency mechanism. Prune and forget run exclusively on the coordinator under the lease.
**Verify:** unit, contract
**Stories:** US-004, US-015
**Decision:** ADR-0024

### STO-012 — Single bucket per environment
**EARS:** Each environment shall use a single S3 bucket with no replica, shall document single-copy risk, and shall have doctor report a single-copy informational advisory; enabling S3 bucket versioning or Object Lock where available is an operator-owned prerequisite documented in [risks.md](../risks.md), and doctor shall report the single-copy informational advisory without claiming versioning protection. Where supported, Object Lock or retention may protect immutable evidence prefixes (`runs/`, `drills/`) and the restic repository prefix `restic/` excluding `restic/locks/*`; it shall never cover `locks/`, `state/`, or `probes/`, and versioning lifecycle rules may expire noncurrent versions only outside protected prefixes.
**Verify:** contract
**Stories:** US-012, US-019
**Decision:** ADR-0014

### STO-013 — Restic encryption and init probe
**EARS:** The system shall rely on restic built-in encryption, and the restic init probe shall distinguish a missing repository from authentication or network errors.
**Verify:** unit, contract
**Stories:** US-002, US-019
**Decision:** ADR-0024

### STO-014 — Env secret file supplies values only
**EARS:** `env.<env>.sh` or an explicit `--env-file` shall be resolved locally on the operator, including `op read` or batched `op inject`, and shall supply secret and environment values only, never config structure; `--env-from-process` shall collect only `KnownEnvKeys` values from the process environment and register them for redaction immediately.
**Verify:** unit, contract
**Stories:** US-001, US-003
**Decision:** ADR-0015

### STO-015 — Atomic rendered env on production hosts
**EARS:** `fudgectl sync` shall write root-owned 0600 `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/fudge.env`, rendered per host role per STO-022, and the merged config to every declared host via temp file and rename, with a 0700 directory, umask 077, and validated systemd EnvironmentFile escaping. Sync shall verify and repair root ownership and 0600/0700 modes on every run even when content hashes are unchanged.
**Verify:** contract
**Stories:** US-003
**Decision:** ADR-0015

### STO-016 — Production hosts use role-scoped S3 credentials
**EARS:** Production hosts shall use role-scoped S3 credentials: the coordinator uses shared S3 write/delete credentials, and peers shall use dedicated peer-scoped S3 credentials (`FUDGE_S3_PEER_ACCESS_KEY_ID`/`FUDGE_S3_PEER_SECRET_ACCESS_KEY`) required for peer hosts, falling back to the shared coordinator write credentials only when the operator explicitly sets `FUDGE_ALLOW_SHARED_PEER_CREDENTIALS=1` (a legacy fallback that `fudgectl sync` and `doctor` warn about); peers shall use a required dedicated peer restic key (`RESTIC_PASSWORD_PEER`) distinct from `RESTIC_PASSWORD` and from `RESTIC_PASSWORD_DRILL`, falling back to shared `RESTIC_PASSWORD` only when the operator explicitly sets `FUDGE_ALLOW_SHARED_RESTIC_KEYS=1` (a legacy fallback that `fudgectl sync`, `config validate`, and `doctor` warn about), and the accepted risk is mitigated by evidence-prefix S3 Object Lock or versioning where available, signed run records, and documented blast radius. Where the S3 provider supports prefix-scoped IAM, peer object reads shall be limited to signed run records and tombstones under `runs/*` (required for peer restore source verification), the restic repository prefix (`restic/*`), and the exact `<project>/<env>/locks/lease.json` object, with writes restricted to `restic/data/*`, `restic/index/*`, `restic/snapshots/*`, and `restic/locks/*` (excluding `restic/keys/*` and `restic/config` per ADR-0032), and shall not include `DeleteObject` on run records, tombstones, or drill markers; coordinator-only writes cover those prefixes and leases. Peer, drill, and live-target credentials shall include `s3:ListBucket` on the exact `<project>/<env>/locks/lease.json` prefix so missing-lease reads return `NoSuchKey` rather than `AccessDenied` on AWS S3; peer credentials shall also include `s3:ListBucket` on `<project>/<env>/runs/tombstones/*` so missing-tombstone probes during peer run-record verification return `NoSuchKey` rather than `AccessDenied`.
**Verify:** unit, contract
**Stories:** US-019
**Decision:** ADR-0022, ADR-0023, ADR-0032

### STO-017 — Drill host restricted credentials
**EARS:** The drill host shall receive only read-only S3 credentials, a required dedicated drill restic key (`RESTIC_PASSWORD_DRILL`) distinct from `RESTIC_PASSWORD` and from `RESTIC_PASSWORD_PEER`, rendered as `RESTIC_PASSWORD` (falling back to shared `RESTIC_PASSWORD` only when the operator explicitly sets `FUDGE_ALLOW_SHARED_RESTIC_KEYS=1`, with `fudgectl sync`, `config validate`, and `doctor` warning), and the public verification key, and shall not receive the signing private key or the Healthchecks management key.
**Verify:** unit, contract
**Stories:** US-010, US-019
**Decision:** ADR-0023, ADR-0022, ADR-0032

### STO-018 — Signing key custody
**EARS:** The signing private key shall live only on the operator or coordinator as root 0600, the primary public key shall be committed in config, and rotation and revocation procedures shall be documented. Rotation shall add the new public key as `[signing] public_key`, move the prior key into `[signing] trusted_public_keys` for an overlap window, update the private key, and sync production and any configured live-target environment; verification accepts run records, tombstones, drill markers, production quiesce state, prune state, and prune intent signed by the primary or any trusted key during overlap per STO-007. Revocation removes the old key from `trusted_public_keys`; to preserve restorability of historical backups, the operator may move it into `[signing] historical_public_keys` as `<base64-public-key>@<revoked_at>`, where it is accepted per STO-007 only for objects whose timestamp and S3 `Last-Modified` are at or before `revoked_at` and is never used for new writes. Total signing-key loss requires break-glass key recovery or re-attestation documented in the runbook; a host command requiring restic shall fail at startup with a clear configuration error when `RESTIC_PASSWORD` is unset and shall never run with a nil restic runtime.
**Verify:** unit, contract
**Stories:** US-019
**Decision:** ADR-0003

### STO-019 — Healthchecks key distribution
**EARS:** The Healthchecks Management API key shall remain operator-only, the coordinator shall receive ping URLs or the ping key only, and peers shall receive neither.
**Verify:** contract
**Stories:** US-017, US-019
**Decision:** ADR-0022

### STO-020 — Credential rotation procedure
**EARS:** Credential rotation shall be performed by re-running `fudgectl sync`, except restic repository keys: per-role keys for peer, drill, live-target, and coordinator are rotated via `fudgectl repo rotate-key --role <role>` per CLI-023 (`restic key add`, sync, then `restic key remove`); `RESTIC_PASSWORD_PEER` and `RESTIC_PASSWORD_DRILL` are required for peer and drill hosts and must be distinct from `RESTIC_PASSWORD` and from each other; `RESTIC_PASSWORD_LIVE_TARGET` supplies the live-target role password when set (rendered as `RESTIC_PASSWORD` for live-target hosts) and the effective live-target password must be distinct from coordinator `RESTIC_PASSWORD`; shared-key fallback is permitted only when the operator explicitly sets `FUDGE_ALLOW_SHARED_RESTIC_KEYS=1` and is warned by `fudgectl sync`, `config validate`, and `doctor`; `RESTIC_PASSWORD_COORDINATOR` supplies the new coordinator password during coordinator rotation (rendered as `RESTIC_PASSWORD` for coordinator hosts while set), and the operator updates the env source to the new coordinator `RESTIC_PASSWORD` after coordinator rotation.
**Verify:** unit, contract
**Stories:** US-019
**Decision:** ADR-0022, ADR-0032

### STO-021 — Secrets redaction and bounded logs
**EARS:** The system shall prevent secrets from appearing in argv, logs, errors, doctor output, or ping bodies; it shall build minimal subprocess environments containing only PATH, HOME, locale, and the credentials the child requires (never signing private keys, Healthchecks management keys, or unrelated secrets in restic/docker/ssh children), pass database credentials only through container/process environment or stdin, and apply centralized redaction at every CLI, fudge, SSH, restic, and Docker output boundary with bounded log bodies (redacted writer/line bound 64 KiB, live-drill stderr tail 64 KiB, Healthchecks ping body 4 KiB). Redaction shall cover registered secret values (raw, multiline, URL-encoded, and POSIX single-quote-escaped forms), include `AWS_SECRET_ACCESS_KEY`, register secrets when host env files are applied, skip PEM `-----BEGIN ...-----` / `-----END ...-----` delimiter lines when deriving per-line variants while retaining full-value redaction, and be proven with canary secrets. All non-empty `RESTIC_PASSWORD*` values shall be at least 8 bytes and all other configured secret env values at least 4 bytes after `op://` resolution (empty placeholders allowed), enforced on env-file load, process-env secret loading, and host env rendering; `op://` references containing `{{`, `}}`, or C0/DEL control characters shall fail closed before invoking `op`. Docker command output retained for parsing (for example container-create ID/name inspection) shall be captured as raw stdout for internal parsing and separately redacted for display/errors; interactive exec output shall expose raw lines only to internal control parsing and redacted lines to user-facing output. For the operator-local `[drill].live_verify_command` hook (DRL-010), the minimal environment may additionally contain `TMPDIR` and `XDG_*` when present and the non-secret control variables `FUDGE_PROJECT`, `FUDGE_ENV`, `FUDGE_LIVE_CONTEXT`, `FUDGE_LIVE_TARGET_HOST`, and `FUDGE_LIVE_RUN_ID`; it shall contain no other inherited variables and never signing private keys, S3 credentials, restic passwords, Healthchecks keys, or unrelated secrets.
**Verify:** unit, contract
**Stories:** US-012, US-017
**Decision:** ADR-0022

### STO-022 — Role-scoped env rendering
**EARS:** `fudgectl sync` shall render `fudge.env` per host role: the coordinator receives S3 write/delete credentials (`FUDGE_S3_WRITE_*`), the coordinator restic key from `RESTIC_PASSWORD_COORDINATOR` when set (otherwise `RESTIC_PASSWORD`), the signing private key, and Healthchecks ping key or URLs; peers receive dedicated peer-scoped S3 credentials (`FUDGE_S3_PEER_ACCESS_KEY_ID`/`FUDGE_S3_PEER_SECRET_ACCESS_KEY`, required for peer hosts; falling back to the shared coordinator write credentials only when `FUDGE_ALLOW_SHARED_PEER_CREDENTIALS=1` is explicitly set, with `fudgectl sync` and `doctor` warning) and a restic key rendered as `RESTIC_PASSWORD` from the required `RESTIC_PASSWORD_PEER` (distinct from `RESTIC_PASSWORD` and from `RESTIC_PASSWORD_DRILL`, with shared-key fallback only when `FUDGE_ALLOW_SHARED_RESTIC_KEYS=1` is explicitly set and warned by `fudgectl sync`, `config validate`, and `doctor`) only; the drill host receives read-only S3 credentials, a restic key rendered as `RESTIC_PASSWORD` from the required `RESTIC_PASSWORD_DRILL` (distinct from `RESTIC_PASSWORD` and from `RESTIC_PASSWORD_PEER`, with shared-key fallback only when `FUDGE_ALLOW_SHARED_RESTIC_KEYS=1` is explicitly set and warned), and the public verification key only; live drill context hosts receive the restic key rendered as `RESTIC_PASSWORD` from `RESTIC_PASSWORD_LIVE_TARGET` when set (otherwise their env source `RESTIC_PASSWORD`), with the effective live-target password distinct from coordinator `RESTIC_PASSWORD` (unless `FUDGE_ALLOW_SHARED_RESTIC_KEYS=1` is explicitly set), and credentials that can read production `<project>/<env>/runs/`, `<project>/<env>/drills/`, and `<project>/<env>/restic/`, read the exact production lease object `<project>/<env>/locks/lease.json`, and read/write/delete the live control namespace `<project>/<env>/live/<target-env>/` including its live control lease `<project>/<env>/live/<target-env>/locks/lease.json` and live probes; they shall not read or write production `state/`, production `probes/`, or other production `locks/` keys, and shall never write or delete the production lease object. The Healthchecks management key is never written to any host. Operator `fudgectl sync` writes production `state/sync.json` using production write credentials; live-target hosts shall not read or write it. The canonical live-target policy template is:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": [
        "arn:aws:s3:::<bucket>/<project>/<env>/runs/*",
        "arn:aws:s3:::<bucket>/<project>/<env>/drills/*",
        "arn:aws:s3:::<bucket>/<project>/<env>/restic/*",
        "arn:aws:s3:::<bucket>/<project>/<env>/locks/lease.json",
        "arn:aws:s3:::<bucket>/<project>/<env>/live/<target-env>/*"
      ]
    },
    {
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": "arn:aws:s3:::<bucket>",
      "Condition": {
        "StringLike": {
          "s3:prefix": [
            "<project>/<env>/runs/*",
            "<project>/<env>/drills/*",
            "<project>/<env>/restic/*",
            "<project>/<env>/locks/lease.json",
            "<project>/<env>/live/<target-env>/*"
          ]
        }
      }
    },
    {
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:DeleteObject"],
      "Resource": [
        "arn:aws:s3:::<bucket>/<project>/<env>/live/<target-env>/*"
      ]
    }
  ]
}
```

Non-normative: IAM policy templates for the coordinator, peer, drill host,
operator read-only, and live-target roles are published under
`e2e/iac/common/iam/` with `<bucket>`, `<project>`, `<env>`, and
`<target-env>` placeholders; the live-target template mirrors the policy above,
and the coordinator template grants `s3:DeleteObject` only on the `restic/`,
`locks/`, `state/`, `probes/`, and `live/` prefixes (never on immutable `runs/`
or `drills/` evidence).

`fudgectl doctor` shall probe this policy per OPS-026.
**Verify:** unit, contract
**Stories:** US-003, US-017, US-019
**Decision:** ADR-0022, ADR-0015, ADR-0023, ADR-0032

### STO-023 — Signed prune state content
**EARS:** The coordinator shall write `state/prune.json` under lease fencing as a signed envelope under a dedicated prune-state Ed25519 domain distinct from the run-record, tombstone, drill-marker, quiesce-state, and prune-intent domains, containing schema version 1, project, env, timestamp, status, exit code, error, pruned runs, orphan snapshots, and prune-intent target runs and snapshots. The signed content shall bind `project` and `env` to the store's state scope prefix; writers shall populate them from the store scope, and loaders shall fail closed on objects with missing, mismatched, malformed, unsigned, wrong-key, or wrong-domain content, legacy unscoped objects lacking `project`/`env`, and read or verification errors, rather than treating them as absent or successful. Signature verification shall accept the configured primary and trusted keys and timestamp-bounded historical keys per STO-007 using the state `timestamp` and S3 `Last-Modified` cutoff; historical verification must not make an unverifiable or post-revocation prune state appear successful. Legacy unscoped prune state fails closed; remediation is to remove the legacy object or write scoped state through a successful prune.
**Verify:** contract
**Stories:** US-012, US-015
**Decision:** ADR-0003, ADR-0024

### STO-024 — Signed prune intent content
**EARS:** The coordinator shall persist a signed prune intent at `<project>/<env>/state/prune-intent.json` under a dedicated prune-intent Ed25519 domain before forgetting snapshots, containing schema version 1, project, env, created_at, target runs, and target snapshots. Writers shall require lease ownership and populate `project` and `env` from the store's state scope; loaders shall verify the signature with primary, trusted, or timestamp-bounded historical keys per STO-007 and fail closed on missing, mismatched, malformed, unsigned, wrong-key, wrong-domain, or scope-mismatched content. Writes shall use lease-fenced create-or-replace conditional updates; deletion shall require lease ownership and be idempotent.
**Verify:** unit
**Stories:** US-015, US-019
**Decision:** ADR-0003, ADR-0024

## Non-normative clarifications

Tombstoned run records are retained indefinitely in v1 as audit evidence; no automatic purge is performed. Failed run records are scoped to post-lease failures (STO-008); pre-lease attempts are recorded through OPS-006 pings and drill markers. Live-target listing is restricted to the environment's read prefixes and live control namespace by an `s3:prefix` condition (STO-022/OPS-026). Signing-key trust is configuration-driven via `[signing] public_key` plus `trusted_public_keys` for rotation overlap; there is no online revocation service in v1. STO-022 is the sole owner of live-target credential scope; other documents link to it instead of restating the policy. OPS-016 uses `<project>/<env>/probes/` (production) and `<project>/<env>/live/<target-env>/probes/` (live control) for lease conditional-write probes, and OPS-026 uses the live control probe namespace `<project>/<env>/live/<target-env>/probes/` for its live-target credential sentinel. Run-record, tombstone, and marker discovery relies on S3 LIST in addition to GET; the OPS-016 probe verifies immediate HEAD/GET/LIST visibility after create and absence after delete, and providers with eventually consistent LIST/GET are unsupported.
