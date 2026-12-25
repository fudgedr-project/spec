# Signing key loss runbook

Use when the coordinator/operator Ed25519 signing private key is lost, compromised, or must be rotated.

## Rotation with overlap (normal)

1. Generate a new key pair: `fudgectl keygen --out /root/fudge-signing.key` (mode 0600).
2. Set `[signing] public_key` to the new public key.
3. Move the prior public key into `[signing] trusted_public_keys` for the overlap window.
4. Deploy the new private key to the coordinator and run `fudgectl sync`.
5. Verify with `fudgectl doctor` and `fudgectl verify`.

## Revocation after overlap

1. Remove the retired public key from `[signing] trusted_public_keys`.
2. To keep historical backups restorable, add it to `[signing] historical_public_keys` as `<base64-public-key>@<RFC3339 revoked_at>`.
3. Run `fudgectl doctor` and `fudgectl verify`; post-revocation records signed by the historical key fail closed.

## Loss or compromise

- **Lost private key, no compromise suspected:** rotate to a new primary key as above; keep the lost key's public key in `historical_public_keys` so older run records and markers remain verifiable. New backups and drills use the new key.
- **Compromised private key:** rotate immediately, do not keep the compromised key in `trusted_public_keys`, and record its `revoked_at` in `historical_public_keys` only if historical restorability is required. Treat records or markers signed after `revoked_at` as untrusted and investigate S3 access logs. Re-run `fudgectl verify`, `fudgectl doctor`, and a fresh backup/drill under the new key.
- **No backup of the old public key:** historical records signed only by the lost key cannot be verified; restore eligibility for those runs is lost. Preserve the restic repository and run records until a new backup and drill are proven.
