# Spec Editing Workflow

The main session owns the spec, the user relationship, and the final edit. For any non-trivial spec change, use subagents as required collaborators for research, change proposals, review, and adversarial review. Do not let a subagent's output replace your own reading and judgment.

Trivial typo or formatting fixes may be edited directly. Treat anything that changes semantics, contracts, architecture, workflows, terminology, or spans multiple sections as non-trivial.

## Flow

### 1. Frame

Read the current spec and state:

- the problem and desired outcome;
- constraints and non-goals;
- affected sections;
- open questions that must be answered before proposing a change.

### 2. Research

Spawn one or more read-only research subagents to:

- locate relevant spec sections and source evidence;
- surface prior decisions, contradictions, terminology drift, and dependencies;
- identify unknowns that block a good proposal.

Require citations (`path` plus requirement ID or heading anchor; line numbers optional), findings, and open questions. Read the cited evidence yourself before relying on it.

### 3. Change proposal

Spawn a proposal subagent to produce:

- the minimal coherent change, as exact replacement text or a concrete diff outline;
- rationale and at least one alternative considered;
- affected sections and invariants;
- compatibility, migration, or acceptance implications;
- open decisions and risks.

For genuinely open design questions, spawn two independent proposals with different priorities (for example, minimal change versus robust design) and compare them. Subagents propose; the main session owns the edit. Do not allow concurrent writers to the spec.

### 4. Independent review

Once a candidate exists, spawn two reviewers in parallel:

- a **review agent** checking correctness, internal consistency, scope, ambiguity, missing edge cases, terminology, cross-reference integrity, and whether the change solves the stated problem;
- an **adversarial reviewer** attacking the proposal: falsify assumptions, find counterexamples and failure modes, examine misuse, security, and data-loss risks, propose simpler alternatives, and identify concrete reasons to reject.

Give both reviewers the current spec, candidate text, constraints, and non-goals. Do not share one reviewer's findings with the other before both report.

Require each reviewer to return:

- findings with severity and exact section or line references;
- concrete replacement text or a specific fix for every blocking issue;
- an explicit verdict: accept, improve, or reject, with reasons.

"Looks good" without evidence is not a review.

### 5. Adjudicate and revise

The main session verifies every finding against the files, accepts or rejects each with reasons, and revises the proposal. Re-run adversarial review on any materially changed proposal. Continue until a fresh adversarial review finds no blocking issues.

If reviewers disagree on a fundamental choice, stop and present the options and tradeoffs to the user rather than silently picking one.

### 6. Apply and verify

The main session applies the edit as the single writer. Check that:

- all affected sections are updated consistently;
- terminology and cross-references are valid;
- no scope creep beyond the agreed change;
- acceptance criteria remain testable.

For substantive changes, spawn a fresh reviewer on the final diff before committing. Commit only after blocking findings are resolved.

## Subagent brief contract

Every subagent brief must include:

- objective and scope;
- owned paths (default: read-only);
- relevant context, constraints, and non-goals;
- exact questions to answer;
- required output format and acceptance bar.

Subagents must not edit the spec unless explicitly assigned, and never concurrently with another writer.

## Guardrails

- Preserve the user's intent; do not let agents expand scope.
- Prefer minimal, coherent edits over wholesale rewrites.
- Verify citations and claims instead of trusting summaries.
- Cite requirements by ID (`CFG-012`), never by line number; IDs are permanent and never reused.
- Normative text has one owner: link to the owning file instead of restating it; update `README.md` and the `SPEC.md` index in the same commit as any file add or rename.
- Record rejected findings and material decisions in the commit message or final response.
- Avoid endless loops: after two revision cycles without convergence, surface the disagreement and options to the user.
