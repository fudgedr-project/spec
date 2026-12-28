#!/usr/bin/env python3
"""Validate requirement coverage from code-adjacent `Spec:` annotations and generate traceability.md.

Tests declare requirements with a comment block immediately above the test function:
Go tests use `// Spec: CFG-001, CFG-002`; pytest tests use `# Spec: ...`.
The test tier is inferred from its path (unit/contract/e2e) and every active
requirement must have at least one annotated test in each of its `Verify` tiers.
Run with `--write` to regenerate `traceability.md` after changing annotations.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQ_PATTERN = re.compile(r"^###\s+([A-Z]+-\d{3})\s+[—-]\s+(.*?)(?=\n)(.*?)(?=^###\s+|\Z)", re.M | re.S)
VERIFY_PATTERN = re.compile(r"\*\*Verify:\*\*[ \t]*([^\n]*)")
DECISION_PATTERN = re.compile(r"\*\*Decision:\*\*[ \t]*([^\n]*)")
STATUS_PATTERN = re.compile(r"\*\*Status:\*\*[ \t]*([^\n]*)")
STORIES_PATTERN = re.compile(r"\*\*Stories:\*\*[ \t]*([^\n]*)")
STORY_HEADING_PATTERN = re.compile(r"^##\s+(US-\d{3})\b", re.M)
STORY_ID_PATTERN = re.compile(r"^US-\d{3}$")
ADR_PATTERN = re.compile(r"ADR-(\d{4})")
KNOWN_TIERS = ("unit", "contract", "e2e")
GO_TEST_PATTERN = re.compile(r"^((?:[ \t]*//[^\n]*\n)+)[ \t]*func[ \t]+(Test[A-Za-z0-9_]+)[ \t]*\(", re.M)
PY_TEST_PATTERN = re.compile(r"^((?:[ \t]*#[^\n]*\n)+)[ \t]*(?:async[ \t]+)?def[ \t]+(test_[A-Za-z0-9_]+)[ \t]*\(", re.M)
SPEC_TAG_PATTERN = re.compile(r"^[ \t]*(?://|#)[ \t]*Spec:[ \t]*(.*)$", re.M)
E2E_MANIFEST_TIERS = {"unit": "unit", "outer": "e2e", "live": "e2e"}


def find_artifact_root(root: Path) -> Path:
    if (root.parent / "go.mod").exists():
        return root.parent
    candidate = root.parent / "fudgedr"
    if (candidate / "go.mod").exists():
        return candidate
    raise RuntimeError(f"cannot locate fudgedr source tree (looked at {root.parent} and {candidate})")


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def load_requirements(root: Path) -> dict[str, dict]:
    requirements: dict[str, dict] = {}
    story_ids = set(STORY_HEADING_PATTERN.findall((root / "stories.md").read_text(encoding="utf-8")))
    for path in sorted((root / "requirements").glob("*.md")):
        for match in REQ_PATTERN.finditer(path.read_text(encoding="utf-8")):
            rid, title, body = match.group(1), match.group(2).strip(), match.group(3)
            if rid in requirements:
                raise ValueError(f"{rid}: duplicate requirement ID (also in {requirements[rid]['file']}, now {path.name})")
            status = normalize(STATUS_PATTERN.search(body).group(1)) if STATUS_PATTERN.search(body) else "active"
            if status not in ("active", "withdrawn"):
                raise ValueError(f"{rid}: unknown requirement status {status!r}")
            stories_match = STORIES_PATTERN.search(body)
            stories = [item.strip() for item in stories_match.group(1).split(",") if item.strip()] if stories_match else []
            if not stories:
                raise ValueError(f"{rid}: missing or empty Stories tag")
            for story in stories:
                if not STORY_ID_PATTERN.match(story):
                    raise ValueError(f"{rid}: malformed story reference {story!r}")
                if story not in story_ids:
                    raise ValueError(f"{rid}: story {story} not found in stories.md")
            verify = VERIFY_PATTERN.search(body)
            tiers = [item.strip() for item in verify.group(1).split(",") if item.strip()] if verify else []
            if not tiers or any(tier not in KNOWN_TIERS for tier in tiers):
                raise ValueError(f"{rid}: invalid Verify tiers {tiers!r}")
            decision = DECISION_PATTERN.search(body)
            if not decision:
                raise ValueError(f"{rid}: missing Decision tag")
            adrs = ADR_PATTERN.findall(decision.group(1))
            if len(adrs) != len(set(adrs)):
                raise ValueError(f"{rid}: duplicate ADR reference")
            requirements[rid] = {"file": path.name, "title": title, "tiers": tiers, "adrs": adrs, "status": status}
    return requirements


def validate_adrs(requirements: dict[str, dict], root: Path) -> list[str]:
    problems: list[str] = []
    adr_files = {path.name[:4]: path for path in (root / "decisions").glob("[0-9][0-9][0-9][0-9]-*.md")}
    statuses: dict[str, str] = {}
    readme = root / "decisions" / "README.md"
    if not readme.exists():
        return ["decisions/README.md missing"]
    for line in readme.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        match = re.match(r"^\[(\d{4})\]\(([^)]*)\)$", cells[0] if cells else "")
        if not match or len(cells) < 3:
            continue
        adr_id, link, status = match.group(1), match.group(2), normalize(cells[2])
        if adr_id in statuses:
            problems.append(f"ADR-{adr_id}: duplicate decisions/README.md row")
        statuses[adr_id] = status
        if not (status == "accepted" or re.fullmatch(r"superseded by adr-\d{4}", status)):
            problems.append(f"ADR-{adr_id}: unsupported status {status!r}")
        if not link.startswith(adr_id) or not (root / "decisions" / link).is_file():
            problems.append(f"ADR-{adr_id}: README link {link!r} does not point to an existing ADR file")
    for adr_id in sorted(set(adr_files) - set(statuses)):
        problems.append(f"ADR-{adr_id}: file missing from decisions/README.md")
    for adr_id in sorted(set(statuses) - set(adr_files)):
        problems.append(f"ADR-{adr_id}: decisions/README.md row has no ADR file")
    for adr_id, path in sorted(adr_files.items()):
        match = re.search(r"^\s*[-*]\s*\*\*Status:\*\*\s*(.+)$", path.read_text(encoding="utf-8"), re.M)
        if not match:
            problems.append(f"ADR-{adr_id}: missing Status header")
            continue
        file_status = normalize(match.group(1))
        base = "accepted" if file_status.startswith("accepted") else "superseded" if file_status.startswith("superseded") else file_status
        if adr_id in statuses and base != ("accepted" if statuses[adr_id].startswith("accepted") else "superseded"):
            problems.append(f"ADR-{adr_id}: file Status {file_status!r} does not match README status {statuses[adr_id]!r}")
    def check(source: str, adr: str, require_accepted: bool) -> None:
        if adr not in adr_files:
            problems.append(f"{source}: ADR-{adr} file missing")
        elif adr not in statuses:
            problems.append(f"{source}: ADR-{adr} missing from decisions/README.md")
        elif require_accepted and statuses[adr] != "accepted":
            problems.append(f"{source}: ADR-{adr} is not accepted ({statuses[adr]})")
    for rid in sorted(requirements):
        for adr in requirements[rid]["adrs"]:
            check(rid, adr, True)
    risks = root / "risks.md"
    if risks.exists():
        for adr in sorted(set(ADR_PATTERN.findall(risks.read_text(encoding="utf-8")))):
            check("risks.md", adr, True)
    for adr_id, path in sorted(adr_files.items()):
        supersedes = re.search(r"^\s*[-*]\s*\*\*Supersedes:\*\*\s*(.+)$", path.read_text(encoding="utf-8"), re.M)
        for target in ADR_PATTERN.findall(supersedes.group(1)) if supersedes else []:
            check(f"ADR-{adr_id} Supersedes", target, False)
    return problems


def parse_spec_ids(comment_block: str) -> list[str]:
    ids: list[str] = []
    for match in SPEC_TAG_PATTERN.finditer(comment_block):
        for token in re.split(r"[\s,]+", match.group(1).strip()):
            if token:
                ids.append(token)
    return ids


def load_e2e_tiers(artifact_root: Path) -> dict[str, str]:
    data = json.loads((artifact_root / "e2e" / "required_tests.json").read_text(encoding="utf-8"))
    tiers: dict[str, str] = {}
    for manifest_tier, entries in data.items():
        if manifest_tier in E2E_MANIFEST_TIERS:
            for entry in entries:
                tiers[str(entry).split("[", 1)[0]] = E2E_MANIFEST_TIERS[manifest_tier]
    return tiers


def scan_annotations(artifact_root: Path, problems: list[str]) -> dict[str, list[tuple[str, str]]]:
    mapping: dict[str, list[tuple[str, str]]] = {}
    go_files = [path for base in ("internal", "cmd", "contract") for path in sorted((artifact_root / base).rglob("*_test.go"))]
    for path in go_files:
        rel = path.relative_to(artifact_root).as_posix()
        tier = "contract" if rel.startswith("contract/") else "unit"
        for match in GO_TEST_PATTERN.finditer(path.read_text(encoding="utf-8")):
            for rid in parse_spec_ids(match.group(1)):
                mapping.setdefault(rid, []).append((tier, f"{rel}::{match.group(2)}"))
    e2e_tiers = load_e2e_tiers(artifact_root)
    for path in sorted((artifact_root / "e2e").rglob("*.py")):
        rel = path.relative_to(artifact_root).as_posix()
        if any(part.startswith(".") or part == "__pycache__" for part in path.relative_to(artifact_root / "e2e").parts):
            continue
        key_prefix = path.relative_to(artifact_root / "e2e").as_posix()
        for match in PY_TEST_PATTERN.finditer(path.read_text(encoding="utf-8")):
            ids = parse_spec_ids(match.group(1))
            if not ids:
                continue
            key = f"{key_prefix}::{match.group(2)}"
            tier = e2e_tiers.get(key)
            if tier is None:
                problems.append(f"{rel}::{match.group(2)}: tagged test is not in e2e/required_tests.json")
                continue
            for rid in ids:
                mapping.setdefault(rid, []).append((tier, f"{rel}::{match.group(2)}"))
    return mapping


def render_matrix(requirements: dict[str, dict], mapping: dict[str, list[tuple[str, str]]]) -> str:
    lines = [
        "# Requirement-to-test traceability matrix",
        "",
        "Generated by `spec/check_traceability.py` from `// Spec: <ID>` and `# Spec: <ID>` annotations on tests. Do not edit by hand; run `python3 spec/check_traceability.py --write`.",
        "",
        "| Requirement | Domain file | Summary | Test artifacts / tier |",
        "|---|---|---|---|",
    ]
    for rid in sorted(requirements):
        req = requirements[rid]
        if req["status"] == "withdrawn":
            artifacts = "withdrawn"
        else:
            groups = []
            for tier in KNOWN_TIERS:
                tests = sorted({key for test_tier, key in mapping.get(rid, []) if test_tier == tier})
                if tests:
                    groups.append(f"{tier}: " + "; ".join(tests))
            artifacts = "<br>".join(groups)
        title = req["title"].replace("|", "\\|")
        lines.append(f"| {rid} | `requirements/{req['file']}` | {title} | {artifacts} |")
    return "\n".join(lines) + "\n"


def validate_mapping(requirements: dict[str, dict], mapping: dict[str, list[tuple[str, str]]]) -> list[str]:
    problems: list[str] = []
    for rid in sorted(set(mapping) - set(requirements)):
        problems.append(f"{rid}: annotation references unknown requirement")
    for rid in sorted(requirements):
        req = requirements[rid]
        tests = mapping.get(rid, [])
        if req["status"] == "withdrawn":
            if tests:
                problems.append(f"{rid}: withdrawn requirement must not have annotated tests")
            continue
        if not tests:
            problems.append(f"{rid}: no annotated tests (add `// Spec: {rid}` or `# Spec: {rid}`)")
            continue
        covered = {tier for tier, _key in tests}
        for tier, key in tests:
            if tier not in req["tiers"]:
                problems.append(f"{rid}: {key} resolves to {tier} tier not in Verify tiers {req['tiers']}")
        for tier in req["tiers"]:
            if tier not in covered:
                problems.append(f"{rid}: Verify requires {tier} tier but no {tier} test is annotated")
    return problems


def main(argv: list[str]) -> int:
    write = "--write" in argv
    check_only = "--check-only" in argv
    unknown = [arg for arg in argv if arg not in ("--write", "--check-only")]
    if unknown or (write and check_only):
        print(f"usage: {Path(__file__).name} [--write] [--check-only] (mutually exclusive)", file=sys.stderr)
        return 2
    try:
        artifact_root = find_artifact_root(ROOT)
        requirements = load_requirements(ROOT)
    except (RuntimeError, ValueError) as error:
        print(f"traceability validation failed:\n{error}", file=sys.stderr)
        return 1
    problems = validate_adrs(requirements, ROOT)
    mapping = scan_annotations(artifact_root, problems)
    problems.extend(validate_mapping(requirements, mapping))
    if problems:
        print("traceability validation failed:\n" + "\n".join(problems), file=sys.stderr)
        return 1
    generated = render_matrix(requirements, mapping)
    matrix_path = ROOT / "traceability.md"
    if write:
        matrix_path.write_text(generated, encoding="utf-8")
    elif not check_only and (not matrix_path.exists() or matrix_path.read_text(encoding="utf-8") != generated):
        print("traceability.md is out of date; run: python3 spec/check_traceability.py --write", file=sys.stderr)
        return 1
    print(f"traceability matrix covers {len(requirements)} requirements with annotated tiered tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
