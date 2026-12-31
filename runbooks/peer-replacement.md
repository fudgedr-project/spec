# Peer replacement and WireGuard re-IP runbook

Use when a production peer host is replaced or rebuilt, when a peer's Uncloud WireGuard IPv4 management address changes (re-IP), or when a peer is added or removed. Coordinator replacement is covered by [coordinator-loss.md](coordinator-loss.md).

Peer identity is the Uncloud machine name (COORD-008). The coordinator resolves each peer's Uncloud WireGuard IPv4 management address at runtime (the first host address of the machine's IPv4 /24 subnet, COORD-006) and reaches it with the dedicated EnvKey-derived coordinator key `/root/.ssh/fudge_<EnvKey>_ed25519` and pinned known_hosts `/root/.ssh/fudge_<EnvKey>_known_hosts` (COORD-007). Each peer `authorized_keys` entry restricts the coordinator key to the coordinator's WireGuard IPv4 and the `fudge ... peer-dispatch` forced command. If the peer's WireGuard IP or host key changes, the coordinator's `known_hosts` pin and the peer's restricted `authorized_keys` entry must converge before any backup/restore uses that peer.

## Parameters

Set these once in the operator shell before running any block below. Do not put secrets in this block; `fudgectl` resolves the operator `env.<env>.sh` (mode 0600) itself.

```sh
set -euo pipefail
umask 077
export CONFIG="fudge.toml"
export ENV="<env>"
export PROJECT="<project>"
export CONTEXT="<uncloud-context>"
export COORDINATOR="<coordinator-machine-name>"
export COORDINATOR_SSH="root@<coordinator-operator-ssh-host>"
export COORDINATOR_WG_IP="<coordinator-wireguard-ipv4>"
export OLD_PEER="<old-peer-machine-name>"
export NEW_PEER="<new-peer-machine-name>"
export NEW_PEER_SSH="root@<new-peer-operator-ssh-host>"
export OLD_PEER_WG_IP="<old-peer-wireguard-ipv4>"
export NEW_PEER_WG_IP="<new-peer-wireguard-ipv4>"
export NEW_PEER_HOST_KEY="<ssh-ed25519 AAAA... comment>"   # recommended; verify fingerprint out of band

sha256_hex() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum | awk '{print $1}'; else shasum -a 256 | awk '{print $1}'; fi
}
export ENV_KEY="${PROJECT}-${ENV}-$(printf '%s\0%s' "$PROJECT" "$ENV" | sha256_hex | cut -c1-8)"
export HOST_DIR="/etc/fudge/${ENV_KEY}"
export PEER_KEY="/root/.ssh/fudge_${ENV_KEY}_ed25519"
export PEER_KNOWN_HOSTS="/root/.ssh/fudge_${ENV_KEY}_known_hosts"
```

## Preconditions

1. The new host is provisioned by IaC with Linux, operational systemd, Docker, and the pinned uncloudd version (PROV-006/PROV-019). `fudgectl` never installs Docker or upgrades uncloudd.
2. The new host exists in the declared Uncloud context with a machine name matching `[hosts.<name>]`. Verify with:
   ```sh
   uc machine ls --context "$CONTEXT" -o json | jq -r '.[] | [.Name, .ID, .Network.Subnet, .Network.ManagementIP] | @tsv'
   ```
3. Operator SSH to the new host works as root or with passwordless sudo, and the host firewall allows TCP/22 on the `uncloud` interface (COORD-009).
4. You have verified the new host's SSH host-key fingerprint out of band and set `[hosts.<new-peer>].host_key` to `$NEW_PEER_HOST_KEY` when possible. Without a configured `host_key`, `sync` pins a missing peer IP with unauthenticated `ssh-keyscan` (TOFU) and only overwrites an existing pin when `--repin-host-keys` is passed.
5. No backup, restore, recover, prune, or drill is active. Check:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" --json status \
     | jq -e '(.data.lease == null) or (.data.lease_expired == true)' >/dev/null
   ```
   Never replace or re-IP a peer during an active operation; wait for the lease TTL (default 15m) or investigate the active run.

## Update config

1. Add or update `[hosts.<new-peer>]` in `fudge.toml` or the environment overlay:
   ```toml
   [hosts.<new-peer>]
   ssh = "root@<new-peer-operator-ssh-host>"
   host_key = "ssh-ed25519 AAAA... comment"
   ```
   `host_key` is validated as an OpenSSH host-key pin; keep it pinned in production. When replacing an old machine name, remove `[hosts.<old-peer>]`.
2. Update every `[drivers.<component>].host` that was assigned to the old peer so it names `$NEW_PEER`. Current config is the restore destination authority (COORD-015), so old run records with the old host tag remain restorable to the new peer by component name/alias mapping; the snapshot `host=` tag is source metadata only.
3. If the coordinator itself is being replaced, stop and follow [coordinator-loss.md](coordinator-loss.md) instead; this runbook assumes the coordinator machine name and key stay unchanged.
4. Validate the merged configuration before syncing:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" config validate
   fudgectl --config "$CONFIG" --env "$ENV" sync --dry-run
   ```
   For a peer with no `host_key` configured, expect a TOFU warning; prefer configuring the pin before the real sync.

## Re-IP (same machine name, new WireGuard IPv4 or new host key)

The Uncloud machine name is unchanged but the coordinator resolves a new WireGuard IPv4 (or the rebuilt host presents a new host key).

1. Set `[hosts.<peer>].host_key` to the verified new host key, or verify the fingerprint and pass `--repin-host-keys` to `sync`. Existing pins are keyed by the old WireGuard IP; a new IP has no existing pin, so without `host_key` or `--repin-host-keys` sync would perform unauthenticated TOFU pinning.
2. Run the sync and require exit 0:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" sync
   ```
   Sync reconciles the host binaries/config/env, installs the restricted coordinator key on the peer (`restrict,from="<coordinator-wireguard-ipv4>",command="... peer-dispatch ..."`), writes the pinned `known_hosts` entry for the new peer WireGuard IP, and verifies coordinator→peer SSH reachability.
3. Because the SSH target string may be unchanged, sync does not treat the re-IP as a removed host; the old WireGuard IP's `known_hosts` pin can remain as a stale line. Remove it on the coordinator after the new path works:
   ```sh
   ssh "$COORDINATOR_SSH" "ssh-keygen -R '$OLD_PEER_WG_IP' -f '$PEER_KNOWN_HOSTS'"
   ```
   If the host key changed at the same IP and no `host_key`/`--repin-host-keys` was used, sync fails closed on host-key verification; verify the fingerprint out of band, set `host_key` or pass `--repin-host-keys`, and rerun sync.
4. If the coordinator's WireGuard IPv4 also changed (coordinator re-IP), the peer's `authorized_keys` `from="<old-coordinator-ipv4>"` no longer matches. Follow [coordinator-loss.md](coordinator-loss.md) to rotate the coordinator key/entries, or after verifying the coordinator key remove the stale `fudge-<EnvKey>` restricted entry from the peer's `/root/.ssh/authorized_keys` and rerun `fudgectl sync` so sync installs the entry with the new `from=` address.

## Replace a peer with a new machine name

1. Add the new `[hosts.<new-peer>]` entry, move `[drivers.*].host` assignments to it, and remove `[hosts.<old-peer>]`.
2. Run sync and require exit 0:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" sync
   ```
   Sync installs the pinned fudge/restic binaries, config, and role-rendered `fudge.env` on the new peer; authorizes the coordinator key on the new peer with the correct `from=` and forced command; pins the new peer host key; and verifies coordinator-to-peer reachability. It also attempts cleanup of the old peer (timer/unit, `$HOST_DIR` containing rendered secrets, fudge `authorized_keys` entries, and its `known_hosts` IP pin when no current host uses that IP).
3. Handle old-peer cleanup failures:
   - **Old peer still reachable:** keep it declared until cleanup succeeds, or re-add/repair reachability and rerun sync. Never hand-edit `.fudgectl-state/...`; rerun sync to resume `PendingCleanup`.
   - **Old peer permanently destroyed/unreachable:** remove it from config, run sync (it exits nonzero and records the target in `PendingCleanup`), confirm the host is unreachable, then use the audited escape hatch:
     ```sh
     fudgectl --config "$CONFIG" --env "$ENV" sync --forget-unreachable-host "$OLD_PEER" --yes
     fudgectl --config "$CONFIG" --env "$ENV" sync
     ```
     The second sync must exit 0 and no longer list `$OLD_PEER` in `PendingCleanup`. If the coordinator `known_hosts` still has the old peer IP pin, remove it:
     ```sh
     ssh "$COORDINATOR_SSH" "ssh-keygen -R '$OLD_PEER_WG_IP' -f '$PEER_KNOWN_HOSTS'"
     ```
4. If the old peer is lost or compromised, rotate the credentials it held before relying on the new peer:
   - Peer restic key: set a distinct `RESTIC_PASSWORD_PEER` in the operator `env.<env>.sh` and run `fudgectl --config "$CONFIG" --env "$ENV" repo rotate-key --role peer --yes` (add → sync → remove under the project lease; ADR-0032).
   - Peer S3 credentials: create replacement `FUDGE_S3_PEER_ACCESS_KEY_ID`/`FUDGE_S3_PEER_SECRET_ACCESS_KEY` in the provider, update `env.<env>.sh`, revoke the old peer credentials, and run `fudgectl --config "$CONFIG" --env "$ENV" sync`.
   - If the old peer hosted data volumes or databases, restore them onto the new peer from a verified committed run (`fudgectl recover`/`restore`, or your IaC volume migration). Do not copy an old peer's live data while writers are active.
5. Decommission the old host if it will be reused: confirm `$HOST_DIR` (rendered secrets), the project timer/unit, and fudge `authorized_keys` entries are removed; sync cleanup handles reachable hosts, otherwise remove them manually only after recording that cleanup could not be confirmed.

## Verification

1. Sync and doctor must pass:
   ```sh
   fudgectl --config "$CONFIG" --env "$ENV" sync
   fudgectl --config "$CONFIG" --env "$ENV" doctor
   ```
   Doctor checks peer SSH reachability, pinned host keys, binary/config hashes, restic role keys, and repository access.
2. Verify the coordinator's pinned SSH path to the new peer's WireGuard IP:
   ```sh
   ssh "$COORDINATOR_SSH" \
     "ssh -i '$PEER_KEY' -o IdentitiesOnly=yes -o UserKnownHostsFile='$PEER_KNOWN_HOSTS' \
      -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes -o BatchMode=yes \
      -o ConnectTimeout=10 root@'$NEW_PEER_WG_IP' true"
   ```
3. Verify the peer `authorized_keys` contains the restricted coordinator entry:
   ```sh
   ssh "$NEW_PEER_SSH" "grep 'fudge-${ENV_KEY}' /root/.ssh/authorized_keys"
   ```
   The entry must include `restrict,from="$COORDINATOR_WG_IP",command="/usr/local/bin/fudge peer-dispatch --allowed-dir $HOST_DIR --allowed-env $ENV"` and the coordinator public key.
4. Run a fresh backup (`fudgectl --config "$CONFIG" --env "$ENV" backup run`) and an offline drill (`fudgectl --config "$CONFIG" --env "$ENV" drill offline`). Confirm the backup run record includes the components assigned to the new peer and that the peer can dump and upload under the project lease. Run `fudgectl --config "$CONFIG" --env "$ENV" verify` and `status`.
5. If the old peer was removed and its `PendingCleanup` target is gone, confirm `fudgectl --config "$CONFIG" --env "$ENV" sync` exits 0 and `status`/`doctor` show no stale peer SSH or cleanup errors.
