# S3 storage outage runbook

Use when the S3 endpoint or bucket is unavailable, returning 5xx/timeout/auth/quota errors, when a bucket or provider incident threatens the restic repository or evidence, or when `fudgectl doctor` reports `s3-endpoint`, `s3-conditional-write`, `restic-repo`, or evidence failures.

Each environment uses one S3 bucket with no replica (STO-012, ADR-0014). A provider or bucket loss can therefore be total backup loss; evidence-prefix versioning/Object Lock protects against some overwrites/deletes but is not a replica. Fudgedr relies on strong read-after-write/list consistency and S3 conditional writes (`If-None-Match`/`If-Match`) for leases, state, and evidence (OPS-016, ADR-0019). Do not delete `locks/lease.json`, `state/`, `runs/`, `drills/`, or `restic/` objects by hand to "unblock" an outage.

## Parameters

Set these once in the operator shell before running any block below. Do not put secrets in this block; `fudgectl` resolves the operator `env.<env>.sh` (mode 0600) itself. S3 CLI commands need operator read/write credentials exported from your secret manager for this shell only.

```sh
set -euo pipefail
umask 077
export CONFIG="fudge.toml"
export ENV="<env>"
export PROJECT="<project>"
export S3_ENDPOINT="https://<s3-endpoint>"
export S3_BUCKET="<bucket>"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
export PREFIX="${PROJECT}/${ENV}"
```

## 1. Triage the outage

1. Run doctor and status (if S3 is unreachable, commands fail closed; capture the error and check connectivity separately):
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" doctor
   fudgectl --config "$CONFIG" --env "$ENV" status
   ```
   Doctor checks `s3-endpoint`, `s3-conditional-write` (OPS-016 probe), `restic-repo` (coordinator probe), `restic-locks`, `run-records`, `prune-state`, and `lease`. A conditional-write probe failure means the provider is down, misconfigured, or lacks conditional-write/strong-consistency support; fudgedr fails closed rather than proceeding.
2. Test basic reachability, credentials, and bucket access from the operator (and from the coordinator if operator access works but coordinator does not):
   ```sh
   curl -fsS -I --max-time 10 "$S3_ENDPOINT" || true
   aws --endpoint-url "$S3_ENDPOINT" s3api head-bucket --bucket "$S3_BUCKET"
   aws --endpoint-url "$S3_ENDPOINT" s3api list-objects-v2 --bucket "$S3_BUCKET" --prefix "$PREFIX/" --max-keys 5
   aws --endpoint-url "$S3_ENDPOINT" s3api get-bucket-versioning --bucket "$S3_BUCKET"
   aws --endpoint-url "$S3_ENDPOINT" s3api get-object-lock-configuration --bucket "$S3_BUCKET" || true
   ```
   Check DNS/TLS, provider status page, region/endpoint, token/access-key expiry, and bucket policy/IAM changes. If `head-bucket` returns 404, treat it as potential bucket deletion/loss; do not create an empty bucket over the same name without assessing recovery.
3. Inspect the lease and quiesce state (retry once S3 is reachable):
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" --json status \
     | jq '{lease: .data.lease, lease_expired: .data.lease_expired,
            quiesce_state: .data.quiesce_state,
            live_quiesce_state: .data.live_quiesce_state}'
   ```
   If an operation was in flight when S3 failed, the lease may be expired or unreachable and services may be stopped. Do not start application services blindly; once S3 is reachable, determine whether the operation mutated targets. If `quiesce_state` is stale with `mutated=true`, follow [restore-failure.md](restore-failure.md). If `mutated=false`, the next run's stale cleanup (SAF-015/SAF-016) can clean scratch/start services; inspect first. Never delete `locks/lease.json` or `state/quiesce.json` to bypass the failure.
4. If the outage is provider-wide, wait for provider recovery or fail over only with a planned migration (see section 5); fudgedr has no second replica to fail over to automatically.

## 2. Transient outage recovery

1. Once connectivity returns, verify the provider satisfies conditional writes and strong consistency through doctor:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" doctor
   ```
   Require `s3-conditional-write` ok and `restic-repo` ok. A provider that intermittently fails the probe or LIST-after-write visibility is unsupported; do not run backups/restores against it until fixed.
2. Check for an interrupted operation's stale state (section 1) and resolve it per [restore-failure.md](restore-failure.md) if mutated, or let the next run clean pre-mutation scratch. Confirm services are running/verified.
3. Run `fudgectl --config "$CONFIG" --env "$ENV" verify` and a fresh backup (`backup run`) plus an offline drill (`drill offline`). Confirm the new run record and drill marker are signed/valid and that `doctor` reports no stale lease/state or evidence failures.

## 3. Credential, IAM, or bucket-policy outage

If S3 returns 403/Forbidden, auth failures, or doctor reports `peer-credentials`, `live-target-credentials`, or conditional-write failures after a credential/policy change:

1. Regenerate/compare the expected role policies from current config:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" iam policy --role coordinator
   fudgectl --config "$CONFIG" --env "$ENV" iam policy --role peer
   fudgectl --config "$CONFIG" --env "$ENV" iam policy --role drill
   fudgectl --config "$CONFIG" --env "$ENV" iam policy --role live-target
   fudgectl --config "$CONFIG" --env "$ENV" iam policy --role operator-ro
   ```
   Re-apply the provider-specific policies/tokens (Cloudflare R2 tokens are bucket-scoped and do not enforce AWS `s3:prefix` JSON; Backblaze B2 application keys and MinIO policies are provider-specific — see `fudgedr/docs/reference-env.md`). The coordinator must have write/delete on `restic/`, `locks/`, `state/`, `probes/`, and live control namespaces, and never delete immutable `runs/`/`drills/`; peers need the peer-scoped credentials and restic prefix access per STO-016/STO-022.
2. If credentials were revoked or rotated, update `env.<env>.sh` (and `env.<live-env>.sh` for live target) with the new `FUDGE_S3_*` values, revoke the old keys, and sync:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" sync
   ```
   For restic role key issues, use `fudgectl repo rotate-key --role <peer|drill|live-target|coordinator> --yes` per [coordinator-loss.md](coordinator-loss.md); never hand-edit rendered host `fudge.env`.
3. Verify:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" doctor
   fudgectl --config "$CONFIG" --env "$ENV" verify
   ```
   Confirm `s3-conditional-write`, `restic-repo`, `peer-credentials`, and `live-target-credentials` are healthy. If a bucket policy change enabled/disabled versioning or Object Lock, confirm protected prefixes still match STO-012 and that `locks/`, `state/`, and `probes/` are not Object-Locked.

## 4. Bucket data loss, deletion, or corruption

1. Stop all mutating operations; confirm no active lease and no running timer-driven backup (optionally stop the coordinator timer temporarily). Do not delete or overwrite remaining objects.
2. Assess what remains:
   ```sh
   aws --endpoint-url "$S3_ENDPOINT" s3api list-objects-v2 --bucket "$S3_BUCKET" --prefix "$PREFIX/" --max-keys 20
   aws --endpoint-url "$S3_ENDPOINT" s3api list-object-versions --bucket "$S3_BUCKET" --prefix "$PREFIX/" --max-keys 20
   fudgectl --config "$CONFIG" --env "$ENV" --json backup list --limit 20
   ```
   If bucket versioning or Object Lock was enabled, use the provider's version-restore/undelete mechanism for deleted or overwritten evidence and restic objects. Preserve object versions and audit logs; do not bulk-delete noncurrent versions until recovery is complete.
3. If the bucket or provider data is unrecoverable, treat the environment's backup history as lost (single bucket, no replica). Preserve any remaining evidence for incident review, then establish a new baseline:
   - Create/provision a new bucket (or new environment/prefix) with versioning/Object Lock where available, provider IAM policies from `fudgectl iam policy`, and strong consistency/conditional writes.
   - Update `[s3].bucket`/`[s3].endpoint` and operator `env.<env>.sh` credentials, run `fudgectl sync`, and require `doctor` `s3-conditional-write` and `restic-repo` to pass (the repo is initialized on an empty bucket by `sync`/`init` probe per PROV-008).
   - Run fresh backups and offline/live drills to create a new attested baseline. Old run records/snapshots that are gone cannot be restored; never hand-edit run records, tombstones, or markers to hide the loss.
4. If objects remain but are corrupted or signatures fail (doctor `run-records`/`restic-repo` failures, `verify` snapshot errors), isolate the affected objects/versions, restore from versioned copies if available, and run `fudgectl verify` again. If restic repository data is damaged beyond provider version recovery, rebuild a fresh repository/bucket as above; preserve the damaged repository for investigation.

## 5. Provider migration or endpoint change

1. Provision the new bucket/provider with versioning/Object Lock where available, the same single-bucket-per-env model, and IAM policies for coordinator, peer, drill, and live-target roles.
2. Copy all prefixes under `$PREFIX/` (`restic/`, `runs/`, `drills/`, `locks/`, `state/`, `probes/`, and live control namespace if present) preserving object metadata and versions where applicable. Ensure no writer is active on the old bucket (no active lease, timer stopped) and copy/verify checksums before cutover. Do not copy while a backup/restore is running.
3. Update `[s3].endpoint`/`[s3].bucket` in config and credentials in `env.<env>.sh`/`env.<live-env>.sh`, then sync production and live-target environments. Run `doctor` to confirm the OPS-016 conditional-write/consistency probe and restic repository access pass on the new provider.
4. Run `fudgectl --config "$CONFIG" --env "$ENV" verify`, a fresh backup, and an offline/live drill. Keep the old bucket read-only until the new baseline is proven, then decommission per retention policy. Never run two coordinators or two environments writing the same repository/prefix concurrently.

## 6. Verification

```sh
fudgectl --config "$CONFIG" --env "$ENV" status
fudgectl --config "$CONFIG" --env "$ENV" doctor
fudgectl --config "$CONFIG" --env "$ENV" verify
fudgectl --config "$CONFIG" --env "$ENV" backup run
fudgectl --config "$CONFIG" --env "$ENV" drill offline
```
Require: no active/stale lease or mutated quiesce state; `doctor` failures cleared (`s3-endpoint`, `s3-conditional-write`, `restic-repo`, `restic-locks`, `run-records`, `prune-state`); `verify` reports records/repository/snapshots ok; a fresh signed backup and drill marker succeed; services are running and healthy; provider versioning/Object Lock/lifecycle rules protect the intended prefixes without covering `locks/`, `state/`, or `probes/`. Restart the coordinator timer if it was stopped.
