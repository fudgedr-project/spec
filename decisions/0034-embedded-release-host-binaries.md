# ADR-0034 — Embed pinned host binaries in release `fudgectl`

- **Status:** accepted
- **Supersedes:** —
- **Amended by:** —

## Context

`fudgectl init`, `sync`, and `doctor` ship pinned `fudge` and `restic` binaries to every host architecture (PROV-010). Today the operator must supply those binaries through `FUDGE_*_BINARY[_<ARCH>]` paths or sibling `fudge-linux-<arch>` / `restic-linux-<arch>` files next to `fudgectl`; a copied or `go install`ed binary fails to provision unless the operator also carries matching files and pins. A single-file release binary that works offline without a separate payload is a better operator experience.

The measured cost is a ~52 MiB gzip-compressed payload for `linux/amd64` and `linux/arm64`, producing a ~90 MiB release `fudgectl` (stripped). The project accepts that size for release binaries.

## Decision

- `fudgectl` binaries built with the `release` build tag embed gzip-compressed pinned `fudge` and `restic` binaries for `linux/amd64` and `linux/arm64`. Builds without the `release` build tag omit the payload and keep the existing env/sibling resolution.
- The release pipeline builds `fudge` for both Linux architectures from the same source revision (`CGO_ENABLED=0`, `-trimpath`, `-buildvcs=false`, stripped), fetches and verifies official restic `0.20.0` archives against locally pinned archive and decompressed binary SHA-256 values, deterministically gzip-compresses all four artifacts, and injects the resulting fudge SHA-256 pins through `-ldflags -X`.
- Binary resolution order is: explicit `FUDGE_FUDGE_BINARY[_<ARCH>]` / `FUDGE_RESTIC_BINARY[_<ARCH>]` path, then the embedded payload, then a `fudge-linux-<arch>` / `restic-linux-<arch>` file in the directory containing the running `fudgectl` executable. A release-tagged build does not let sibling files shadow its embedded payload.
- Embedded payload selection verifies decompressed bytes against the compiled-in SHA-256 pin before upload and before doctor reports binary health; after upload, the host's reported version is checked against the compiled-in expected version (`buildinfo.Version` for `fudge`, `PinnedResticVersion` for `restic`). Corrupt payloads, missing pins, and version mismatches fail closed and never fall back to sibling files. `FUDGE_FUDGE_SHA256_<ARCH>` / `FUDGE_RESTIC_SHA256_<ARCH>` and `FUDGE_VERSION` / `FUDGE_RESTIC_VERSION` overrides apply to externally supplied binaries; conflicting values against an embedded payload fail closed with remediation to set an explicit binary path or unset the override, while matching values are accepted without warning. Existing override warnings remain for externally supplied binaries.
- Embedded assets are generated into a gitignored directory and are never committed. Source and `go install` builds remain non-self-contained unless built with generated assets and the `release` tag. Release builds verify the embedded payloads in CI/release smoke tests, and release artifacts include restic's BSD-2-Clause license notice.

## Consequences

- Official release `fudgectl` binaries are self-contained for both supported host architectures and need no runtime download or sibling files; hosts still receive exact pinned bytes verified by SHA-256 and version.
- Release binaries are ~90 MiB with a ~52 MiB compressed payload; each operator-platform binary carries both host architectures.
- The release pipeline must generate and verify assets before building `fudgectl`; plain `go build ./...` and unit tests remain asset-free.
- Source builds and `go install` keep the existing env/sibling workflow and are not self-contained.
- Pin constants must stay consistent between Go provisioning code, the release asset script, and the e2e harness; a self-test enforces this.
- Release signing, provenance/SBOM, and publish automation must cover the embedded executable payloads when release publishing is added.

## Alternatives considered

- Release tarball with `fudgectl` plus sibling binaries: rejected for the single-file operator experience; existing env/sibling resolution remains the fallback for source builds.
- Raw uncompressed embedding: rejected because it nearly doubles installed size without improving compressed release download size.
- Committing compressed binaries to git: rejected because it adds ~52 MiB to repository history and supply-chain review noise; `go install` remains non-self-contained.
- Downloading restic at init/sync time: rejected because it adds a runtime network dependency and new failure modes for offline operators.
- Embedding `fudge` only: rejected because restic is roughly half the payload and still leaves the operator with a missing-file failure.
- zstd compression: deferred; gzip is in the standard library and meets the accepted size target.
