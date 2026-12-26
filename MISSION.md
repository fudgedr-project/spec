# Mission

## Problem

Operators running applications on uncloud need dependable disaster recovery for project data that spans multiple host servers: databases, Docker volumes, and host paths. Manual backup and restore is error-prone, ad-hoc scripts do not prove restorability, cluster-wide quiesce is not coordinated, and there is no verifiable record of what was backed up or restored.

## Target user

The operator of an uncloud project/environment who owns the IaC repo, has the `uc` CLI and SSH access to hosts, and is responsible for backups, drills, and recovery.

## Goals

- Simple, declarative disaster recovery layered on uncloud: one base config, a per-env overlay, and a secrets/env file.
- Scheduled and adhoc backups that coordinate quiesce across all project hosts and produce verifiable, signed run records.
- Proven restorability through offline drills on a standalone host and live drills in a non-production uncloud context.
- Explicit recovery flows for existing and new hosts, integrated with an IaC two-phase deploy.
- Fail-closed safety: never destroy live data, never start an app after a failed writable mutation, and never lose track of quiesced services.
- Operator-visible health via doctor, status, verify, and dead-man's-switch monitoring.

## Non-goals (v1)

- Built-in application-level verification (app boot, migrations, ingress) in drills or recover; operators may opt into one operator-local live drill verification command (CFG-014, DRL-010).
- Arbitrary script/hook drivers or custom quiesce scripts (the optional operator-local live drill verify command in CFG-014/DRL-010 is not a driver or quiesce hook).
- Datastores or bind mounts outside postgres, mysql, sqlite, Docker volume, and host path.
- Replica or second S3 bucket, multi-region storage, and automated coordinator/live-target restic primary-key rotation (peer/drill role key rotation is automated per ADR-0032).
- A resident daemon on hosts, custom notification hooks, or management of host SSH/firewall policy and automatic key rotation.

## Success criteria

- A committed backup run can be restored and verified end-to-end in drills and recovery.
- Failed or incomplete runs are never selected for restore or retention.
- Production is untouched by drills; live drills target a declared non-production context.
