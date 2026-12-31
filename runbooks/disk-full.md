# Disk full / ENOSPC runbook

Use when a host reports `no space left on device` / ENOSPC, when fudgedr preflight fails with `insufficient disk space on <path>: free ... required ...`, when restic/Docker/SQLite/database operations fail for lack of space, or when the S3 bucket/provider reports storage quota or `InsufficientStorage` errors.

Fudgedr checks free space before backup/restore staging and spool writes, but it cannot prevent host filesystems, Docker data roots, drill scratch, or S3 quotas from filling. Cleanup must never delete live application data, restic repository objects, signed evidence (`runs/`, `drills/`), `locks/`, or `state/`; follow the ownership rules below.

## Parameters

Set these once in the operator shell before running any block below. Do not put secrets in this block.

```sh
set -euo pipefail
umask 077
export CONFIG="fudge.toml"
export ENV="<env>"
export PROJECT="<project>"
export S3_ENDPOINT="https://<s3-endpoint>"
export S3_BUCKET="<bucket>"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
export COORDINATOR_SSH="root@<coordinator-ssh-host>"
export PEER_HOSTS="<peer-host-ssh> <peer2-host-ssh>"
export DRILL_SSH="root@<drill-host-ssh>"
export DRILL_SCRATCH_ROOT="/var/lib/fudge/scratch"
export SPOOL_DIR="/var/lib/fudge/spool"
export RESTIC_CACHE_DIR="/var/lib/fudge/cache"
export STOP_GRACE="<stop_grace_seconds>"   # from [quiesce].stop_grace, default 30

sha256_hex() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum | awk '{print $1}'; else shasum -a 256 | awk '{print $1}'; fi
}
export UNIT_HASH="$(printf '%s\0%s' "$PROJECT" "$ENV" | sha256_hex | cut -c1-16)"
export TIMER_UNIT="fudge-${UNIT_HASH}.timer"
```

## Guardrails before deleting anything

1. Confirm no backup, restore, recover, prune, or drill is active; never delete an active operation's spool, cache, or staging files:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" --json status \
     | jq '{lease: .data.lease, lease_expired: .data.lease_expired, quiesce_state: .data.quiesce_state}'
   ```
   If a lease is active and not expired, stop and wait (default TTL 15m) or investigate the run. Do not delete `locks/lease.json` or `state/`.
2. Optionally stop the coordinator timer during cleanup so a scheduled backup does not start mid-cleanup, then start it again after verification:
   ```sh
   ssh "$COORDINATOR_SSH" "systemctl stop '$TIMER_UNIT'"
   # ... cleanup and verification ...
   ssh "$COORDINATOR_SSH" "systemctl start '$TIMER_UNIT'"
   ```
3. Never delete `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/` (config/env secrets), restic repository data under S3 `restic/`, live database files, or active Docker volumes. Remove only fudgedr-owned scratch/cache and stale resources whose ownership labels/markers prove they are safe.

## 1. Triage disk usage

Run on the affected host (coordinator, each peer, and the drill host as applicable):

```sh
df -hT /
du -xh --max-depth=2 /var/lib/fudge /var/lib/docker /var/log 2>/dev/null | sort -h | tail -30
docker system df
journalctl --disk-usage
```

On the coordinator, also inspect the restic cache and spool:
```sh
ssh "$COORDINATOR_SSH" "du -sh '$RESTIC_CACHE_DIR' '$SPOOL_DIR' 2>/dev/null; ls -la '$SPOOL_DIR' 2>/dev/null"
```

On peers, inspect the same spool/cache paths plus Docker data usage (peer dumps and database staging/safety copies live under the container data mounts, usually `/var/lib/docker/volumes/...`):
```sh
for host in $PEER_HOSTS; do
  echo "== $host =="
  ssh "root@$host" "df -hT /; du -sh '$SPOOL_DIR' '$RESTIC_CACHE_DIR' /var/lib/docker 2>/dev/null; docker system df"
done
```

On the drill host, inspect the offline drill scratch root and throwaway Docker resources:
```sh
ssh "$DRILL_SSH" "df -hT /; du -sh '$DRILL_SCRATCH_ROOT' /var/lib/docker '$RESTIC_CACHE_DIR' 2>/dev/null; docker system df"
```

Check fudgedr's own stale resources from a failed operation before deleting disk files; if `state/quiesce.json` has `mutated=true`, follow [restore-failure.md](restore-failure.md) instead of aggressive cleanup.

## 2. Free coordinator cache, spool, and logs

### Restic cache (`/var/lib/fudge/cache` or `FUDGE_RESTIC_CACHE_DIR`)

Restic rebuilds its local cache from the repository; it is safe to delete when no restic process/operation is active. Confirm no restic process is running and no active lease exists first:

```sh
ssh "$COORDINATOR_SSH" "pgrep -a restic || true"
ssh "$COORDINATOR_SSH" "test -d '$RESTIC_CACHE_DIR' && rm -rf -- '${RESTIC_CACHE_DIR:?}'/*"
ssh "$COORDINATOR_SSH" "mkdir -p '$RESTIC_CACHE_DIR' && chown root:root '$RESTIC_CACHE_DIR' && chmod 700 '$RESTIC_CACHE_DIR'"
```

Do this on peers too when their cache is large and no peer operation is active (`for host in $PEER_HOSTS; do ssh "root@$host" ...; done`). Never delete the cache directory itself or follow symlinks; if the path is a symlink or not root-owned 0700, stop and investigate.

### Spool (`/var/lib/fudge/spool` or `FUDGE_SPOOL_DIR`)

Spool directories are operation-scoped (`<operation-id>/spool-*`) and hold streamed dumps for restic/driver restores. Active operation spools must not be touched. Inspect and remove only stale entries older than the active run and after confirming no active lease:

```sh
ssh "$COORDINATOR_SSH" "ls -la '$SPOOL_DIR'"
# Example: remove only entries not associated with the active run/operation and older than 1 hour:
ssh "$COORDINATOR_SSH" "find '$SPOOL_DIR' -mindepth 1 -maxdepth 1 -mmin +60 -print"
# After verifying the listed paths are stale (no active lease, state does not reference them):
ssh "$COORDINATOR_SSH" "find '$SPOOL_DIR' -mindepth 1 -maxdepth 1 -mmin +60 -exec rm -rf -- {} +"
```

The next backup/restore run also cleans stale spool directories for its run ID and peers; prefer letting a healthy run clean them when space permits. Do not delete `$SPOOL_DIR` itself; keep it root-owned 0700.

### Logs and systemd journals

```sh
ssh "$COORDINATOR_SSH" "journalctl --vacuum-size=200M"
ssh "$COORDINATOR_SSH" "journalctl --vacuum-time=7d"
```
Only vacuum journals on the affected host; preserve enough logs for incident review and fudgedr's redacted logs.

## 3. Free peer and Docker scratch

On a peer with a full Docker data root:

1. Identify fudgedr-owned stale containers/volumes and stopped helper containers:
   ```sh
   ssh "root@$host" "docker ps -a --format '{{.ID}}\t{{.Names}}\t{{.Status}}\t{{.Image}}' | head -50"
   ssh "root@$host" "docker ps -aq --filter label=fudge.managed=sqlite-helper --filter status=exited"
   ssh "root@$host" "docker volume ls --filter label=fudge.drill.owner=fudgedr"
   ```
   Remove only exited fudgedr helper/drill containers and fudgedr-labeled unused drill volumes; never remove application containers/volumes or database data volumes.
2. Check for leftover database scratch/safety databases from a failed restore (see [restore-failure.md](restore-failure.md)): `fudge_tmp_*`, `fudge_safety_*`, `fudge_roles_*`. Drop/remove them only after assessing the failure and keeping any retained safety copy required for recovery.
3. Remove unused Docker images only if you can re-pull or keep the pinned sqlite helper image available; do not delete the pinned sqlite helper image if the host has no registry access.
4. If the Docker data root itself is full, expand the host disk/volume or relocate Docker's data root through IaC; do not delete live volumes to make room.

## 4. Free drill-host scratch

Offline drills create invocation directories under `/var/lib/fudge/scratch/<invocation-id>` with a `.fudge-drill-owner` marker and Docker resources labeled `fudge.drill.owner=fudgedr`, `fudge.drill.invocation=<id>`, `fudge.drill.created=<RFC3339>`. `RunOfflineDrill` automatically removes resources older than 24h at the start of the next drill, blocking any invocation that still has resources. Manual cleanup must respect those labels and markers:

```sh
# List stale fudgedr drill containers/volumes and invocation dirs first:
ssh "$DRILL_SSH" "docker ps -a --filter label=fudge.drill.owner=fudgedr --format '{{.ID}}\t{{.Names}}\t{{.Status}}'"
ssh "$DRILL_SSH" "docker volume ls --filter label=fudge.drill.owner=fudgedr"
ssh "$DRILL_SSH" "find '$DRILL_SCRATCH_ROOT' -mindepth 1 -maxdepth 1 -type d -mmin +1440 -print"

# Remove only stopped/exited fudgedr drill containers and labeled fudgedr drill volumes:
ssh "$DRILL_SSH" "docker ps -aq --filter label=fudge.drill.owner=fudgedr --filter status=exited | xargs -r docker rm -f"
ssh "$DRILL_SSH" "docker volume ls -q --filter label=fudge.drill.owner=fudgedr | xargs -r docker volume rm"

# For each listed invocation dir older than 24h, verify its .fudge-drill-owner marker, then remove that exact dir:
ssh "$DRILL_SSH" "for d in '$DRILL_SCRATCH_ROOT'/*/; do test -f \"\$d/.fudge-drill-owner\" && test \"\$(stat -c %Y \"\$d/.fudge-drill-owner\")\" -lt \"\$(( \$(date +%s) - 86400 ))\" && rm -rf -- \"\$d\"; done"
```

Do not delete `$DRILL_SCRATCH_ROOT` itself (keep root-owned 0700) and do not remove containers/volumes lacking `fudge.drill.owner=fudgedr` or an unowned marker. If a drill is currently running, wait for it to finish or stop it cleanly first; do not delete its active invocation directory.

## 5. S3 bucket/provider full or quota errors

If backups/restores fail uploading to S3 with `InsufficientStorage`, quota, billing, or provider storage-limit errors:

1. Check provider storage usage/quotas and bucket lifecycle/versioning rules. Restic uploads multipart objects; abort incomplete multipart uploads and expire noncurrent versions only outside protected prefixes (STO-012: Object Lock/versioning may protect `runs/`, `drills/`, and `restic/` excluding `restic/locks/*`; never expire current evidence or delete `locks/`, `state/`, `probes/`):
   ```sh
   aws --endpoint-url "$S3_ENDPOINT" s3api list-multipart-uploads --bucket "$S3_BUCKET"
   aws --endpoint-url "$S3_ENDPOINT" s3api list-object-versions --bucket "$S3_BUCKET" --prefix "${PROJECT}/${ENV}/restic/" --max-items 20
   ```
   Abort only confirmed stale incomplete multipart uploads; do not delete current restic data, run records, drill markers, leases, or state.
2. Reclaim restic repository space through fudgedr's safe retention path (never delete restic objects by hand). Run prune under the project lease after confirming no active lease and resolving any `state/prune-intent.json` per [coordinator-loss.md](coordinator-loss.md):
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" prune --yes
   ```
   Confirm `doctor` and `status` show a successful prune and no remaining prune intent. Increase provider quota/capacity if the bucket is still full; fudgedr does not replicate to a second bucket (single bucket per environment, ADR-0014).
3. If the S3 provider itself is down or returning 5xx/timeouts, follow [storage-outage.md](storage-outage.md) instead.

## 6. Verify recovery

1. Confirm sufficient free space on the affected host(s) and that fudgedr preflight accepts the paths:
   ```sh
   ssh "$COORDINATOR_SSH" "df -hT / /var/lib/docker"
   for host in $PEER_HOSTS; do ssh "root@$host" "df -hT / /var/lib/docker"; done
   ssh "$DRILL_SSH" "df -hT / /var/lib/docker"
   fudgectl --config "$CONFIG" --env "$ENV" restore --dry-run   # read-only preflight; reports per-component free-space requirements
   ```
   Keep headroom for at least the largest snapshot restore size plus staging/safety copies. `backup run --dry-run` only prints the backup plan and does not run host disk preflight.
2. Restart the coordinator timer if you stopped it:
   ```sh
   ssh "$COORDINATOR_SSH" "systemctl start '$TIMER_UNIT' && systemctl is-active '$TIMER_UNIT'"
   ```
3. Run `fudgectl --config "$CONFIG" --env "$ENV" doctor`, a fresh backup (`backup run`), and an offline drill (`drill offline`). Confirm `doctor` reports no storage/disk failures and the backup/drill succeed. If a previous failed operation left stale `state/quiesce.json`, follow [restore-failure.md](restore-failure.md) before clearing it.
