# ADR-0031 — Optional operator-local live drill verification command

- **Status:** accepted
- **Amends:** ADR-0030 (no-app-hook clause only)

## Context

ADR-0030 kept app boot, migrations, and ingress as operator/IaC responsibility and stated no app-level verify hook is added. Operators need an optional, auditable post-restore check recorded in the signed live drill marker without fudgedr taking ownership of application behavior or running app code on live-target hosts. ADR-0007/ADR-0008 continue to forbid arbitrary driver and quiesce hooks.

## Decision

- The production `[drill]` table may declare optional `live_verify_command` (CFG-014). It may be declared in the base config or a non-live-target env overlay; a live-target overlay shall not declare it. The value is non-secret operator configuration and shall not contain credentials.
- The command is operator-local: it is never executed on the live-target host and is never supplied or overridden by live-target config, identity handoff, or pending result. Host runtimes never execute it.
- The hook process group is killed and reaped on both timeout and normal exit without blocking on background children that inherit output pipes. Untrusted live-target result fields copied into the signed marker are bounded in count, string size, run-ID format/length, and total payload before hook execution or signing; trusted operator hook output retains its 4 KiB tail.
- After a successful live drill restore and quiesce start, and before writing the signed marker, the operator executes the command over stdin in its own process group with a 90-second timeout (also bounded by the remaining live drill deadline), the minimal environment allowed by STO-021 plus the five `FUDGE_*` control variables in DRL-010, and captured output bounded to the last 4 KiB and redacted.
- Exit 0 records a passing `live-verify`/`command` `CheckResult` in the verification summary. Non-zero exit, execution error, or timeout sets `Verification.OK` false, fails the attempt with a failure marker, and exits nonzero while the target restore and quiesce start remain successful and target services stay running.
- Pending-result recovery after a lost finalize handshake re-executes `live_verify_command` before writing the recovered marker; operators must make the command idempotent or side-effect-safe.
- Default absent preserves data-only live drills; offline drills and recover are unaffected. ADR-0030 remains accepted; only its "no app-level verify hook is added" clause is amended.

## Consequences

- Operators can record live app-level checks in signed drill markers without a general hook framework.
- fudgedr still does not guarantee app boot, migrations, or ingress; hook semantics and side effects remain operator responsibility, while fudgedr owns minimal environment, timeout, process-group cleanup, bounded capture, and registered-secret redaction.
- The command value is operator-only and stripped from host-shipped config per PROV-010 (ADR-0015), so it must remain non-secret.

## Alternatives considered

- Keep data-only and rely on external checks — rejected because results would not be in the signed marker.
- Run the hook on the live-target host — rejected for credential/config-trust isolation and to keep the operator as executor.
- General pre/post hook framework or driver/quiesce hooks — rejected as scope expansion (ADR-0007/ADR-0008).
