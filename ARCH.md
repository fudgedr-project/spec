# Architecture

## Topology

```mermaid
flowchart TB
  subgraph OP["Operator machine"]
    iac["IaC repo<br/>fudge.toml + fudge.ENV.toml<br/>env.ENV.sh (secrets)<br/>compose, deploy/recover scripts"]
    ctl["fudgectl"]
    ssh["system ssh/scp"]
    uc["uc CLI"]
    hckey["Healthchecks Management API key<br/>+ signing key (operator copy)"]
    iac --> ctl
    ctl --> ssh
    ctl --> uc
    ctl --> hckey
  end

  subgraph CL["Uncloud cluster (project/env)"]
    subgraph CO["Coordinator host (10.210.0.1)"]
      timer["systemd fudge-&lt;first16hex&gt;.timer<br/>→ fudge-&lt;first16hex&gt;.service"]
      cf["fudge"]
      cr["restic"]
      ccfg["/etc/fudge/&lt;project&gt;-&lt;env&gt;-&lt;first8hex&gt;/<br/>fudge.toml + fudge.env<br/>shared S3 creds + repo password<br/>signing key"]
      usock["/run/uncloud/api/uncloud.sock"]
      dsock["/var/run/docker.sock"]
      timer --> cf
      ccfg --> cf
      cf --> cr
      cf --> usock
      cf --> dsock
    end
    subgraph PH["Peer host (10.210.1.1)"]
      pf["fudge (no timer)"]
      pr["restic"]
      pcfg["/etc/fudge/&lt;project&gt;-&lt;env&gt;-&lt;first8hex&gt;/<br/>shared S3 creds + repo password"]
      psock["/run/uncloud/api/uncloud.sock"]
      pd["Docker: app services,<br/>datastores, volumes, paths"]
      pcfg --> pf
      pf --> pr
      pf --> psock
      pf --> pd
    end
    subgraph PN["Peer host N (10.210.N.1)"]
      pnf["fudge (no timer)"]
      pnr["restic"]
      pncfg["/etc/fudge/&lt;project&gt;-&lt;env&gt;-&lt;first8hex&gt;/"]
      pnsock["/run/uncloud/api/uncloud.sock"]
      pnd["Docker: app services,<br/>datastores, volumes, paths"]
      pncfg --> pnf
      pnf --> pnr
      pnf --> pnsock
      pnf --> pnd
    end
    wg["Uncloud WireGuard mesh<br/>interface uncloud"]
    cf -->|"SSH peer 10.210.1.1"| pf
    cf -->|"SSH peer 10.210.N.1"| pnf
    cf --- wg
    pf --- wg
    pnf --- wg
    usock -.->|"cluster-wide quiesce stop/start"| pd
    usock -.-> pnd
  end

  subgraph LD["Live drill context (non-production Uncloud)"]
    lf["coordinator fudge + restic<br/>target context hosts<br/>read-only repo access"]
    ld["Docker: real app stack<br/>+ restored data"]
    lf --> ld
  end

  subgraph DH["Standalone drill host (not in cluster)"]
    df["fudge + restic (no timer)<br/>/etc/fudge/&lt;project&gt;-&lt;env&gt;-&lt;first8hex&gt;/<br/>read-only S3 creds + public key only"]
    dd["Docker scratch volumes<br/>+ throwaway DB containers"]
    df --> dd
  end

  subgraph S3["S3 bucket (per env)"]
    repo["&lt;project&gt;/&lt;env&gt;/restic<br/>restic repo"]
    ctlobj["&lt;project&gt;/&lt;env&gt;/runs/<br/>&lt;project&gt;/&lt;env&gt;/drills/<br/>&lt;project&gt;/&lt;env&gt;/locks/lease.json<br/>&lt;project&gt;/&lt;env&gt;/state/<br/>&lt;project&gt;/&lt;env&gt;/live/&lt;target-env&gt;/"]
  end

  hc["healthchecks.io<br/>backup, offline-drill, live-drill checks"]

  ssh -->|"SSH init/sync/ops"| cf
  ssh -->|"SSH init/sync"| pf
  ssh -->|"SSH init/sync"| pnf
  ssh -->|"SSH offline drill"| df
  ssh -->|"SSH live drill"| lf
  uc -->|"Uncloud machine validation"| usock
  ctl -->|"provision/update checks"| hc
  ctl -->|"signed drill markers"| ctlobj
  ctl -->|"SSH cluster ops"| cf
  cf -->|"signed run records/tombstones, exact lease, production/live-control state"| ctlobj
  cf -->|"restic backup / restore / check / prune"| repo
  pr -->|"restic backup / restore"| repo
  pnr -->|"restic backup / restore"| repo
  df -->|"restic restore (read-only)"| repo
  lf -->|"restic restore (read-only)"| repo
  cf -->|"backup pings"| hc
  ctl -->|"offline + live drill pings"| hc
```

## Components

| Component | Runs on | Responsibility |
|---|---|---|
| `fudgectl` | Operator machine | `init`, `sync`, `doctor`, `backup run/list`, `restore`, `recover`, `extract`, `drill offline/live`, `verify`, `status`, `prune`, `config validate/get`, `iam policy`, `keygen`, `scaffold`; resolves `env.<env>.sh` locally; holds the signing private key and Healthchecks Management API key; orchestrates offline drills and invokes coordinator `fudge` over SSH for cluster operations |
| `fudge` | Coordinator, peers, drill host | One-shot host binary under systemd (timer on coordinator only, none on peers/drill host); coordinator orchestrates cluster-mutating work; peers execute assigned steps over SSH; drill host runs the explicit offline-drill mode |
| `fudge-s3gw` | Test harness only (not production) | Test-only in-process/standalone S3-compatible gateway binary (`cmd/fudge-s3gw`, implementation in `internal/s3gw`) used by e2e, contract, and security tests; never deployed to production hosts, so the production architecture remains the two binaries in ADR-0001 (`fudgectl` and `fudge`) |
| `restic` | Coordinator, peers, drill host | Repository backup, restore, check, and prune |
| uncloud API | Coordinator/peers | Local gRPC over `/run/uncloud/api/uncloud.sock` for quiesce stop/start, machine and placement resolution; no `uc` CLI on hosts |
| Docker | Hosts | Running service containers, volume mountpoints, and paths used as backup/restore sources |
| S3 bucket | External (per env) | Shared restic repository plus control prefixes for runs, drills, locks, state, probes, and live control |
| healthchecks.io | External | Dead-man's-switch checks provisioned by `fudgectl sync`, pinged by coordinator `fudge` (backup) and `fudgectl` (drills) |

Production topology comprises the two binaries defined by [ADR-0001](decisions/0001-two-binaries.md), `fudgectl` and `fudge`. The repository additionally contains the test-only `cmd/fudge-s3gw` binary (`internal/s3gw`), an S3-compatible gateway used by e2e, contract, and security tests; it is not deployed and does not alter the production two-binary architecture.

## Host roles

- **Coordinator host**: one per project/env, selected explicitly by `[project].coordinator`; owns the systemd timer, lease, quiesce, validation, run-record signing, retention, and SSH orchestration of peers. Configured with the signing private key.
- **Peer host**: member of the uncloud cluster; runs `fudge` over SSH from the coordinator for its assigned components only; no timer and no coordination authority.
- **Drill host**: standalone Debian 13 host outside the uncloud cluster; no uncloud socket and no production machine name; holds read-only S3 credentials, repo read access, and the public verification key only.
- **Live drill context**: a declared non-production uncloud context with its own env overlay/hosts; its coordinator `fudge` orchestrates quiesce and restore inside that context only.

## Trust boundaries and credential placement

| Location | Holds | Does not hold |
|---|---|---|
| Operator machine | Signing private key, Healthchecks Management API key, env secrets source (`env.<env>.sh`), SSH access | Production data |
| Coordinator host | Shared S3 write/delete credentials, restic repo password, signing private key, Healthchecks ping URLs | Healthchecks management key |
| Peer host | Shared S3 write/delete credentials, restic repo password | Signing private key, Healthchecks keys |
| Drill host | Read-only S3 credentials, repo password/read access, public verification key | Signing private key, Healthchecks management key |
| Live drill context hosts | Read-only production `runs/`/`drills/`/`restic/` and exact production `locks/lease.json`; write/delete only `locks/.fudge-doctor-probes/*` and `<project>/<env>/live/<target-env>/` control namespace (scope owned by STO-022) | Production `state/` access, production `probes/` access, production `locks/lease.json` writes/deletes, other production locks, repository write credentials, signing private key, Healthchecks management key |

Normative rules for configuration, storage layout, signing, and credential distribution live in [requirements/config.md](requirements/config.md), [requirements/storage.md](requirements/storage.md), and [requirements/coordination.md](requirements/coordination.md). Accepted residual risks live in [risks.md](risks.md).

## Configuration and data flow

- Configuration layers: base `fudge.toml` + env overlay `fudge.<env>.toml` + operator-local secrets `env.<env>.sh`; merged config and rendered `fudge.env` are shipped to every host under `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/`. See [requirements/config.md](requirements/config.md).
- Host namespace and systemd units: per project+env directories `/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\x00"+env))>/` and collision-free units `fudge-<first16hex(sha256(project+"\x00"+env))>.service/.timer` (legacy unscoped units removed only when owned). See [requirements/provisioning.md](requirements/provisioning.md).
- Cluster-mutating operations run on the coordinator `fudge` under an S3 lease: quiesce via uncloud API, local and peer backup/restore steps, validation, then signed run record and lease release. See [requirements/backup.md](requirements/backup.md), [requirements/restore.md](requirements/restore.md), [requirements/safety.md](requirements/safety.md).
- Drills restore from the shared repository into isolated targets: offline on the standalone drill host, live in the declared non-production context. See [requirements/drills.md](requirements/drills.md).
- S3 layout and signed evidence: `<project>/<env>/restic`, `runs/` (records and tombstones), `drills/`, `locks/lease.json` and non-lease `locks/.fudge-doctor-probes/`, `state/`, production conditional-write probes `probes/`, and live control `<project>/<env>/live/<target-env>/` (including live probes). See [requirements/storage.md](requirements/storage.md) and [requirements/operations.md](requirements/operations.md).
