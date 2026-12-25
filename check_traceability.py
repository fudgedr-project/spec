#!/usr/bin/env python3
"""Fail CI when requirement traceability is incomplete, untiered, or points at non-tests.

Every traceability row must map each requirement to explicit existing test symbols
(`path::TestName` for Go or `path::test_name` for pytest) matching the requirement's
`Verify` tiers. Artifacts must be listed in the required-test manifests, and every
requirement/risk ADR reference must exist in decisions/README.md with exact accepted
status. Extra manifest tests not mapped to a requirement are allowed.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULE = "github.com/fudgedr/fudgedr"
REQ_PATTERN = re.compile(r"^###\s+([A-Z]+-\d{3})\s+[—-]\s+(.*?)(?=\n)(.*?)(?=^###\s+|\Z)", re.M | re.S)
VERIFY_PATTERN = re.compile(r"\*\*Verify:\*\*[ \t]*([^\n]*)")
DECISION_PATTERN = re.compile(r"\*\*Decision:\*\*[ \t]*([^\n]*)")
STATUS_PATTERN = re.compile(r"\*\*Status:\*\*[ \t]*([^\n]*)")
STORIES_PATTERN = re.compile(r"\*\*Stories:\*\*[ \t]*([^\n]*)")
STORY_HEADING_PATTERN = re.compile(r"^##\s+(US-\d{3})\b", re.M)
STORY_ID_PATTERN = re.compile(r"^US-\d{3}$")
ADR_PATTERN = re.compile(r"ADR-(\d{4})")
ARTIFACT_PATTERN = re.compile(r"^([A-Za-z0-9_./-]+)::([A-Za-z0-9_]+)$")
GLOB_CHARS = set("*?[]{}")
KNOWN_TIERS = {"unit", "contract", "e2e"}
E2E_MANIFEST_TIERS = {"unit": "unit", "outer": "e2e", "live": "e2e"}
ADR_STATUS_PATTERN = re.compile(r"^superseded by adr-\d{4}$")
MAX_TEST_REUSE = 12
GO_ASSERTION_PATTERN = re.compile(r"\b(?:t|tb|tt|t2|tRun)\.(?:Fatal|Fatalf|Error|Errorf|Fail|FailNow)\b|\b(?:require|assert)\.|\bpanic\s*\(")


def find_artifact_root(root: Path) -> Path:
    if (root.parent / "go.mod").exists():
        return root.parent
    candidate = root.parent / "fudgedr"
    if (candidate / "go.mod").exists():
        return candidate
    raise RuntimeError(f"cannot locate fudgedr source tree for artifact checks (looked at {root.parent} and {candidate})")


def _normalize_status(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _base_adr_status(value: str) -> str:
    value = _normalize_status(value)
    if value == "accepted" or value.startswith("accepted "):
        return "accepted"
    if value == "superseded" or value.startswith("superseded "):
        return "superseded"
    return value


def load_requirements(root: Path) -> dict[str, dict]:
    requirements: dict[str, dict] = {}
    stories_path = root / "stories.md"
    story_ids = set()
    if stories_path.exists():
        story_ids = set(STORY_HEADING_PATTERN.findall(stories_path.read_text(encoding="utf-8")))
    for path in sorted((root / "requirements").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for match in REQ_PATTERN.finditer(text):
            rid, title, body = match.group(1), match.group(2).strip(), match.group(3)
            if rid in requirements:
                raise ValueError(f"{rid}: duplicate requirement ID (also in {requirements[rid]['file']}, now {path.name})")
            status_match = STATUS_PATTERN.search(body)
            status = _normalize_status(status_match.group(1)) if status_match else "active"
            if status not in ("active", "withdrawn"):
                raise ValueError(f"{rid}: unknown requirement status {status!r}")
            stories_match = STORIES_PATTERN.search(body)
            if not stories_match:
                raise ValueError(f"{rid}: missing Stories tag")
            stories = [item.strip() for item in stories_match.group(1).split(",") if item.strip()]
            if not stories:
                raise ValueError(f"{rid}: empty Stories tag")
            seen_stories: set[str] = set()
            for story in stories:
                if not STORY_ID_PATTERN.match(story):
                    raise ValueError(f"{rid}: malformed story reference {story!r}")
                if story in seen_stories:
                    raise ValueError(f"{rid}: duplicate story reference {story}")
                seen_stories.add(story)
                if story not in story_ids:
                    raise ValueError(f"{rid}: story {story} not found in stories.md")
            verify = VERIFY_PATTERN.search(body)
            tiers = [item.strip() for item in verify.group(1).split(",") if item.strip()] if verify else []
            decision = DECISION_PATTERN.search(body)
            adrs = ADR_PATTERN.findall(decision.group(1)) if decision else []
            if len(adrs) != len(set(adrs)):
                raise ValueError(f"{rid}: duplicate ADR reference in Decision tag")
            requirements[rid] = {
                "file": path.name,
                "title": title,
                "tiers": tiers,
                "has_decision": decision is not None,
                "adrs": adrs,
                "status": status,
                "stories": stories,
            }
    return requirements


def _parse_adr_readme(root: Path) -> list[tuple[str, str, str]]:
    readme = root / "decisions" / "README.md"
    if not readme.exists():
        return []
    rows: list[tuple[str, str, str]] = []
    for line in readme.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0].lower() in ("adr", "---") or all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            continue
        match = re.match(r"^\[(\d{4})\]\(([^)]*)\)$", cells[0] if cells else "")
        if not match:
            continue
        status = cells[2].strip().lower() if len(cells) >= 3 else ""
        rows.append((match.group(1), match.group(2), status))
    return rows


def load_adr_status(root: Path) -> dict[str, str]:
    statuses: dict[str, str] = {}
    for adr_id, _link, status in _parse_adr_readme(root):
        statuses[adr_id] = status
    return statuses


def load_manifest(artifact_root: Path) -> dict:
    problems: list[str] = []
    go_tiers: dict[str, str] = {}
    go_data = json.loads((artifact_root / "required_go_tests.json").read_text(encoding="utf-8"))
    tests = go_data.get("tests")
    if not isinstance(tests, list):
        problems.append("required_go_tests.json must contain a tests list")
        tests = []
    for entry in tests:
        if not isinstance(entry, str) or entry.count("::") != 1:
            problems.append(f"invalid Go manifest entry {entry!r}")
            continue
        package, symbol = entry.split("::", 1)
        if not package.startswith(MODULE + "/"):
            problems.append(f"Go manifest entry {entry!r} has package outside module")
            continue
        relative_package = package[len(MODULE) + 1 :]
        if relative_package in ("internal", "cmd") or relative_package.startswith(("internal/", "cmd/")):
            tier = "unit"
        elif relative_package == "contract" or relative_package.startswith("contract/"):
            tier = "contract"
        else:
            problems.append(f"Go manifest entry {entry!r} is in an unknown package tier")
            continue
        if entry in go_tiers:
            problems.append(f"duplicate Go manifest entry {entry!r}")
            continue
        go_tiers[entry] = tier

    e2e_tiers: dict[str, str] = {}
    e2e_data = json.loads((artifact_root / "e2e" / "required_tests.json").read_text(encoding="utf-8"))
    for tier, entries in e2e_data.items():
        if tier not in E2E_MANIFEST_TIERS:
            problems.append(f"unknown e2e manifest tier {tier!r}")
            continue
        for raw_entry in entries:
            entry = str(raw_entry).split("[", 1)[0]
            if entry.count("::") != 1:
                problems.append(f"invalid e2e manifest entry {raw_entry!r}")
                continue
            if entry in e2e_tiers:
                if e2e_tiers[entry] != tier:
                    problems.append(f"duplicate e2e manifest entry {entry!r} in conflicting tiers")
                else:
                    problems.append(f"duplicate e2e manifest entry {entry!r}")
                continue
            e2e_tiers[entry] = tier
    return {"problems": problems, "go_tiers": go_tiers, "e2e_tiers": e2e_tiers}


def normalize_text(value: str) -> str:
    value = value.strip().replace("`", "")
    value = value.replace("—", "-").replace("–", "-")
    value = re.sub(r"\*\*|__", "", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _go_function_bodies(text: str) -> dict[str, str]:
    functions: dict[str, str] = {}
    pattern = re.compile(r"^func\s+([A-Za-z_]\w*)\s*\([^)]*\)[^{]*\{", re.M)
    for match in pattern.finditer(text):
        start = match.end() - 1
        depth = 0
        index = start
        quote = ""
        escaped = False
        line_comment = False
        block_comment = False
        while index < len(text):
            char = text[index]
            nxt = text[index + 1] if index + 1 < len(text) else ""
            if line_comment:
                if char == "\n":
                    line_comment = False
                index += 1
                continue
            if block_comment:
                if char == "*" and nxt == "/":
                    block_comment = False
                    index += 2
                    continue
                index += 1
                continue
            if quote == "`":
                if char == "`":
                    quote = ""
                index += 1
                continue
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = ""
                index += 1
                continue
            if char == "/" and nxt == "/":
                line_comment = True
                index += 2
                continue
            if char == "/" and nxt == "*":
                block_comment = True
                index += 2
                continue
            if char in ("`", '"', "'"):
                quote = char
                index += 1
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    functions[match.group(1)] = text[start + 1 : index]
                    break
            index += 1
    return functions


class ArtifactValidator:
    def __init__(self, artifact_root: Path, manifest: dict):
        self.artifact_root = artifact_root
        self.manifest = manifest
        self.cache: dict[str, tuple[dict | None, str | None]] = {}
        self.go_file_cache: dict[Path, list[tuple[str, str, str]]] = {}
        self.python_file_cache: dict[Path, tuple[list[tuple[str, bool]], set[str]] | str] = {}
        self.go_assertion_cache: dict[Path, dict[str, str]] = {}
        self.python_assertion_cache: dict[Path, dict[str, ast.AST] | str] = {}

    def _validate_go(self, path: str, symbol: str) -> tuple[dict | None, str | None]:
        if not symbol.startswith("Test"):
            return None, f"Go symbol {symbol!r} is not a Test function"
        package_dir = Path(path).parent.as_posix()
        key = f"{MODULE}/{package_dir}::{symbol}"
        if key not in self.manifest["go_tiers"]:
            return None, f"Go test {path}::{symbol} is not in required_go_tests.json"
        full_path = self.artifact_root / path
        directory = full_path.parent
        occurrences: list[tuple[Path, str]] = []
        package_counts: dict[str, int] = {}
        for candidate in sorted(directory.glob("*_test.go")):
            if candidate not in self.go_file_cache:
                funcs: list[tuple[str, str, str]] = []
                text = candidate.read_text(encoding="utf-8")
                for match in re.finditer(r"^func\s+([A-Za-z_]\w*)\s*\(([^)]*)\)([^\n{]*)\{", text, re.M):
                    funcs.append((match.group(1), match.group(2), match.group(3)))
                self.go_file_cache[candidate] = funcs
            for name, params, tail in self.go_file_cache[candidate]:
                package_counts[name] = package_counts.get(name, 0) + 1
                if name == symbol:
                    occurrences.append((candidate, f"{params}\x00{tail}"))
        duplicates = sorted(name for name, count in package_counts.items() if count > 1)
        if duplicates:
            return None, f"duplicate Go symbol(s) in package {package_dir}: {', '.join(duplicates)}"
        target_occurrences = [signature for candidate, signature in occurrences if candidate == full_path]
        if not target_occurrences:
            if occurrences:
                return None, f"missing Go test symbol {path}::{symbol} (defined in another file)"
            return None, f"missing Go test symbol {path}::{symbol}"
        signature = target_occurrences[0]
        params, tail = signature.split("\x00", 1)
        if tail.strip():
            return None, f"invalid Go test signature for {path}::{symbol} (must return nothing)"
        if not re.fullmatch(r"(?:[A-Za-z_]\w*\s+)?\*testing\.T", params.strip()):
            return None, f"invalid Go test signature for {path}::{symbol} (must take exactly one *testing.T)"
        if not self._go_test_has_assertions(full_path, symbol):
            return None, f"Go test {path}::{symbol} has no assertion or assertion helper"
        return {"key": key, "tier": self.manifest["go_tiers"][key], "manifest_tier": self.manifest["go_tiers"][key], "kind": "go"}, None

    def _go_test_has_assertions(self, full_path: Path, symbol: str) -> bool:
        directory = full_path.parent
        functions: dict[str, str] = {}
        for candidate in sorted(directory.glob("*_test.go")):
            if candidate not in self.go_assertion_cache:
                self.go_assertion_cache[candidate] = _go_function_bodies(candidate.read_text(encoding="utf-8"))
            functions.update(self.go_assertion_cache[candidate])
        seen: set[str] = set()
        pending = [symbol]
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            body = functions.get(name)
            if body is None:
                continue
            if GO_ASSERTION_PATTERN.search(body):
                return True
            for called in re.findall(r"\b([A-Za-z_]\w*)\s*\(", body):
                if called in functions and called not in seen:
                    pending.append(called)
        return False

    def _validate_python(self, path: str, symbol: str) -> tuple[dict | None, str | None]:
        if not symbol.startswith("test_"):
            return None, f"Python symbol {symbol!r} is not a pytest test function"
        relative = Path(path).relative_to("e2e").as_posix()
        key = f"{relative}::{symbol}"
        if key not in self.manifest["e2e_tiers"]:
            return None, f"pytest test {path}::{symbol} is not in e2e/required_tests.json"
        full_path = self.artifact_root / path
        if full_path not in self.python_file_cache:
            try:
                tree = ast.parse(full_path.read_text(encoding="utf-8"), filename=str(full_path))
            except SyntaxError as error:
                self.python_file_cache[full_path] = f"Python syntax error in {path}: {error}"
            else:
                functions: list[tuple[str, bool]] = []
                seen: set[str] = set()
                duplicates: set[str] = set()
                for node in tree.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if node.name in seen:
                            duplicates.add(node.name)
                        seen.add(node.name)
                        functions.append((node.name, isinstance(node, ast.AsyncFunctionDef)))
                self.python_file_cache[full_path] = (functions, duplicates)
        cached = self.python_file_cache[full_path]
        if isinstance(cached, str):
            return None, cached
        functions, duplicates = cached
        if duplicates:
            return None, f"duplicate Python symbol(s) in {path}: {', '.join(sorted(duplicates))}"
        matches = [is_async for name, is_async in functions if name == symbol]
        if not matches:
            return None, f"missing pytest symbol {path}::{symbol}"
        if matches[0]:
            return None, f"async pytest symbol {path}::{symbol} is not allowed"
        if not self._python_test_has_assertions(full_path, symbol):
            return None, f"pytest test {path}::{symbol} has no assertion or assertion helper"
        raw_tier = self.manifest["e2e_tiers"][key]
        tier = E2E_MANIFEST_TIERS[raw_tier]
        return {"key": key, "tier": tier, "manifest_tier": raw_tier, "kind": "python"}, None

    def _python_test_has_assertions(self, full_path: Path, symbol: str) -> bool:
        if full_path not in self.python_assertion_cache:
            try:
                tree = ast.parse(full_path.read_text(encoding="utf-8"), filename=str(full_path))
            except SyntaxError as error:
                self.python_assertion_cache[full_path] = f"Python syntax error in {full_path.name}: {error}"
            else:
                functions = {
                    node.name: node
                    for node in tree.body
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                }
                self.python_assertion_cache[full_path] = functions
        cached = self.python_assertion_cache[full_path]
        if isinstance(cached, str):
            return False
        seen: set[str] = set()
        pending = [symbol]
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            node = cached.get(name)
            if node is None:
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.Assert):
                    return True
                if isinstance(child, ast.Call):
                    func = child.func
                    called_name = ""
                    if isinstance(func, ast.Name):
                        called_name = func.id
                    elif isinstance(func, ast.Attribute):
                        called_name = func.attr
                    if called_name in ("fail", "raises", "assert_", "assert_true", "assert_false", "assert_equal"):
                        return True
                    if called_name in cached and called_name not in seen:
                        pending.append(called_name)
        return False

    def validate(self, artifact: str) -> tuple[dict | None, str | None]:
        if artifact in self.cache:
            return self.cache[artifact]
        result = self._validate_uncached(artifact)
        self.cache[artifact] = result
        return result

    def _validate_uncached(self, artifact: str) -> tuple[dict | None, str | None]:
        if not artifact:
            return None, "empty artifact"
        if any(char in artifact for char in GLOB_CHARS) or any(char.isspace() for char in artifact):
            return None, f"non-explicit or glob artifact {artifact!r}"
        if "::" not in artifact:
            return None, f"artifact {artifact!r} must be path::symbol"
        if artifact.count("::") != 1:
            return None, f"artifact {artifact!r} must contain a single :: separator"
        match = ARTIFACT_PATTERN.fullmatch(artifact)
        if not match:
            return None, f"artifact {artifact!r} must be path::symbol"
        path, symbol = match.group(1), match.group(2)
        if path.startswith("/") or "\\" in path:
            return None, f"artifact {artifact!r} must be a normalized relative path"
        segments = path.split("/")
        if any(segment in ("", ".", "..") for segment in segments):
            return None, f"artifact {artifact!r} must be a normalized relative path without traversal"
        full_path = self.artifact_root / path
        if not full_path.is_file():
            return None, f"missing artifact {artifact!r}"
        if path.endswith("_test.go"):
            if not (path.startswith("internal/") or path.startswith("cmd/") or path.startswith("contract/")):
                return None, f"artifact {artifact!r} is not a test file in a known tier"
            return self._validate_go(path, symbol)
        if path.startswith("e2e/") and path.endswith(".py"):
            return self._validate_python(path, symbol)
        return None, f"artifact {artifact!r} is not a test file in a known tier"


def artifact_tier(path: str) -> str | None:
    if not (path.endswith("_test.go") or (path.startswith("e2e/") and path.endswith(".py"))):
        return None
    if path.startswith("internal/") or path.startswith("cmd/"):
        return "unit"
    if path.startswith("contract/"):
        return "contract"
    if path.startswith("e2e/"):
        # Caller must resolve e2e tiers from e2e/required_tests.json.
        return None
    return None


def validate_artifact(artifact: str, artifact_root: Path, go_tests: set[str], e2e_tests: set[str]) -> tuple[str | None, str | None]:
    manifest = load_manifest(artifact_root)
    validator = ArtifactValidator(artifact_root, manifest)
    info, error = validator.validate(artifact)
    if error:
        return None, error
    return info["tier"], None


def _split_matrix(matrix_text: str) -> tuple[str, str]:
    match = re.search(r"^##\s+", matrix_text, re.M)
    if match:
        return matrix_text[: match.start()], matrix_text[match.start() :]
    return matrix_text, ""


def _is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-+:?", cell) for cell in cells)


def validate_rows(requirements: dict[str, dict], matrix_text: str, artifact_root: Path) -> list[str]:
    problems: list[str] = []
    manifest = load_manifest(artifact_root)
    problems.extend(manifest["problems"])
    validator = ArtifactValidator(artifact_root, manifest)
    main_text, _extra_text = _split_matrix(matrix_text)

    rows: dict[str, list[str]] = {}
    for line in main_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and cells[0].lower() == "requirement":
            continue
        if _is_separator(cells):
            continue
        if len(cells) != 4:
            problems.append(f"malformed traceability row (expected 4 columns): {stripped!r}")
            continue
        rid = cells[0]
        if not re.fullmatch(r"[A-Z]+-\d{3}", rid):
            problems.append(f"malformed traceability row requirement ID: {stripped!r}")
            continue
        if rid in rows:
            problems.append(f"{rid}: duplicate traceability row")
            continue
        rows[rid] = cells

    extra = sorted(set(rows) - set(requirements))
    if extra:
        problems.append("traceability rows without requirements: " + ", ".join(extra))

    mapped_keys: set[str] = set()
    artifact_tiers: dict[str, str] = {}
    reuse_counts: dict[str, list[str]] = {}
    for rid in sorted(requirements):
        requirement = requirements[rid]
        status = requirement.get("status", "active")
        if status not in ("active", "withdrawn"):
            problems.append(f"{rid}: unknown requirement status {status!r}")
        if rid not in rows:
            problems.append(f"{rid}: missing traceability row")
            continue
        cells = rows[rid]
        expected_domain = f"`requirements/{requirement['file']}`"
        if cells[1] != expected_domain:
            problems.append(f"{rid}: domain column {cells[1]!r} must equal {expected_domain!r}")
        if normalize_text(cells[2]) != normalize_text(requirement["title"]):
            problems.append(f"{rid}: summary column does not match requirement title")
        raw_artifacts = cells[3].strip()
        if status == "withdrawn":
            if raw_artifacts.lower() == "withdrawn":
                continue
            if "withdrawn" in raw_artifacts.lower():
                problems.append(f"{rid}: withdrawn requirement must not map test artifacts")
            else:
                problems.append(f"{rid}: withdrawn requirement must be marked withdrawn in the matrix")
            continue
        if raw_artifacts.lower() == "withdrawn":
            problems.append(f"{rid}: non-withdrawn requirement must not be marked withdrawn")
            continue
        if not raw_artifacts:
            problems.append(f"{rid}: no test artifacts")
            continue
        segments = raw_artifacts.split(";")
        if any(not segment.strip() for segment in segments):
            problems.append(f"{rid}: empty test artifact segment")
            continue
        artifacts = [segment.strip() for segment in segments]
        seen_artifacts: set[str] = set()
        covered_tiers: set[str] = set()
        verify_tiers = requirement.get("tiers", [])
        for tier in verify_tiers:
            if tier not in KNOWN_TIERS:
                problems.append(f"{rid}: unknown Verify tier {tier!r}")
        if not verify_tiers:
            problems.append(f"{rid}: missing Verify tag")
        for artifact in artifacts:
            if artifact in seen_artifacts:
                problems.append(f"{rid}: duplicate test artifact {artifact!r}")
                continue
            seen_artifacts.add(artifact)
            info, error = validator.validate(artifact)
            if error:
                problems.append(f"{rid}: {error}")
                continue
            tier = info["tier"]
            key = info["key"]
            mapped_keys.add(key)
            reuse_counts.setdefault(key, []).append(rid)
            if artifact in artifact_tiers and artifact_tiers[artifact] != tier:
                problems.append(f"{rid}: artifact {artifact!r} mapped to conflicting tiers {artifact_tiers[artifact]!r} and {tier!r}")
            artifact_tiers[artifact] = tier
            if tier not in verify_tiers:
                problems.append(f"{rid}: artifact {artifact!r} resolves to {tier} tier not in Verify tiers {verify_tiers}")
            covered_tiers.add(tier)
        for tier in verify_tiers:
            if tier in KNOWN_TIERS and tier not in covered_tiers:
                problems.append(f"{rid}: Verify requires {tier} tier but no {tier} test artifact is mapped")
        if not requirement.get("has_decision", True):
            problems.append(f"{rid}: missing Decision tag")
    for key, rids in sorted(reuse_counts.items()):
        if len(rids) > MAX_TEST_REUSE:
            problems.append(f"test {key} is reused by {len(rids)} requirements (max {MAX_TEST_REUSE}): {', '.join(rids[:MAX_TEST_REUSE + 1])}")

    return problems


def validate_adrs(requirements: dict[str, dict], root: Path) -> list[str]:
    problems: list[str] = []
    readme_path = root / "decisions" / "README.md"
    adr_files = {path.name[:4]: path for path in (root / "decisions").glob("[0-9][0-9][0-9][0-9]-*.md")}
    statuses: dict[str, str] = {}
    if not readme_path.exists():
        problems.append("decisions/README.md missing")
    else:
        for line in readme_path.read_text(encoding="utf-8").splitlines():
            if not line.strip().startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if cells and cells[0].lower() in ("adr", "---"):
                continue
            if _is_separator(cells):
                continue
            match = re.match(r"^\[(\d{4})\]\(([^)]*)\)$", cells[0] if cells else "")
            if not match or len(cells) < 3:
                problems.append(f"malformed decisions/README.md row: {line.strip()!r}")
                continue
            adr_id, link, status = match.group(1), match.group(2), _normalize_status(cells[2])
            if adr_id in statuses:
                problems.append(f"ADR-{adr_id}: duplicate decisions/README.md row")
                continue
            statuses[adr_id] = status
            if not (status == "accepted" or ADR_STATUS_PATTERN.fullmatch(status)):
                problems.append(f"ADR-{adr_id}: unsupported decisions/README.md status {status!r}")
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
        file_status = _normalize_status(match.group(1))
        file_base = _base_adr_status(file_status)
        if file_base not in ("accepted", "superseded"):
            problems.append(f"ADR-{adr_id}: unsupported file Status {file_status!r}")
        if adr_id in statuses and file_base != _base_adr_status(statuses[adr_id]):
            problems.append(f"ADR-{adr_id}: file Status {file_status!r} does not match README status {statuses[adr_id]!r}")

    def check_reference(source: str, adr: str, *, require_accepted: bool = True, seen: set[str] | None = None) -> None:
        if seen is not None:
            if adr in seen:
                problems.append(f"{source}: duplicate ADR-{adr} reference")
                return
            seen.add(adr)
        if adr not in adr_files:
            problems.append(f"{source}: ADR-{adr} file missing")
        if adr not in statuses:
            problems.append(f"{source}: ADR-{adr} missing from decisions/README.md")
            return
        if require_accepted and statuses[adr] != "accepted":
            status = statuses[adr]
            if "superseded" in status:
                problems.append(f"{source}: ADR-{adr} is superseded ({status})")
            else:
                problems.append(f"{source}: ADR-{adr} is not accepted ({status})")

    for rid in sorted(requirements):
        seen: set[str] = set()
        for adr in requirements[rid].get("adrs", []):
            check_reference(rid, adr, require_accepted=True, seen=seen)
    risks_path = root / "risks.md"
    if risks_path.exists():
        for adr in sorted(set(ADR_PATTERN.findall(risks_path.read_text(encoding="utf-8")))):
            check_reference("risks.md", adr, require_accepted=True)
    for adr_id, path in sorted(adr_files.items()):
        supersedes = re.search(r"^\s*[-*]\s*\*\*Supersedes:\*\*\s*(.+)$", path.read_text(encoding="utf-8"), re.M)
        if supersedes:
            seen = set()
            for target in ADR_PATTERN.findall(supersedes.group(1)):
                check_reference(f"ADR-{adr_id} Supersedes", target, require_accepted=False, seen=seen)
    return problems


def main() -> int:
    try:
        artifact_root = find_artifact_root(ROOT)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    try:
        requirements = load_requirements(ROOT)
    except ValueError as error:
        print(f"traceability validation failed:\n{error}", file=sys.stderr)
        return 1
    matrix_path = ROOT / "traceability.md"
    if not matrix_path.exists():
        print("missing spec/traceability.md", file=sys.stderr)
        return 1
    problems = validate_rows(requirements, matrix_path.read_text(encoding="utf-8"), artifact_root)
    problems.extend(validate_adrs(requirements, ROOT))
    if problems:
        print("traceability validation failed:\n" + "\n".join(problems), file=sys.stderr)
        return 1
    print(f"traceability matrix covers {len(requirements)} requirements with explicit tiered test symbols")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
