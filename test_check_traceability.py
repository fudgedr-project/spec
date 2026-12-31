#!/usr/bin/env python3
"""Self-tests for spec/check_traceability.py."""

from __future__ import annotations

import fnmatch
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_traceability as checker


class TraceabilityTest(unittest.TestCase):
    def test_parse_spec_ids_supports_multiple_tags_and_lists(self):
        block = "// doc\n// Spec: CFG-001, CFG-002\n// Spec: CLI-003\n"
        self.assertEqual(checker.parse_spec_ids(block), ["CFG-001", "CFG-002", "CLI-003"])

    def test_render_matrix_groups_by_tier_and_marks_withdrawn(self):
        requirements = {
            "CFG-001": {"file": "config.md", "title": "Config | title", "tiers": ["unit", "contract"], "adrs": [], "status": "active"},
            "CFG-002": {"file": "config.md", "title": "Gone", "tiers": ["unit"], "adrs": [], "status": "withdrawn"},
        }
        mapping = {"CFG-001": [("contract", "contract/a_test.go::TestA"), ("unit", "internal/a_test.go::TestB")]}
        text = checker.render_matrix(requirements, mapping)
        self.assertIn("| CFG-001 | `requirements/config.md` | Config \\| title | unit: internal/a_test.go::TestB<br>contract: contract/a_test.go::TestA |", text)
        self.assertIn("| CFG-002 | `requirements/config.md` | Gone | withdrawn |", text)

    def test_scan_annotations_infers_go_and_e2e_tiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "go.mod").write_text("module example\n", encoding="utf-8")
            (root / "internal" / "pkg").mkdir(parents=True)
            (root / "internal" / "pkg" / "x_test.go").write_text(
                "package pkg\n\n// Spec: CFG-001\nfunc TestX(t *testing.T) {\n}\n", encoding="utf-8"
            )
            (root / "contract").mkdir()
            (root / "contract" / "x_test.go").write_text(
                "package contract\n\n// Spec: CFG-001\nfunc TestC(t *testing.T) {\n}\n", encoding="utf-8"
            )
            (root / "e2e" / "outer").mkdir(parents=True)
            (root / "e2e" / "outer" / "test_x.py").write_text(
                "# Spec: CFG-001\ndef test_outer():\n    assert True\n", encoding="utf-8"
            )
            (root / "e2e" / "required_tests.json").write_text(
                json.dumps({"unit": [], "outer": ["outer/test_x.py::test_outer"], "live": []}), encoding="utf-8"
            )
            problems: list[str] = []
            mapping = checker.scan_annotations(root, problems)
            self.assertEqual(problems, [])
            self.assertEqual(
                sorted(mapping["CFG-001"]),
                [
                    ("contract", "contract/x_test.go::TestC"),
                    ("e2e", "e2e/outer/test_x.py::test_outer"),
                    ("unit", "internal/pkg/x_test.go::TestX"),
                ],
            )

    def test_scan_annotations_reports_unmanifested_python_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "internal").mkdir()
            (root / "contract").mkdir()
            (root / "e2e").mkdir()
            (root / "e2e" / "test_x.py").write_text("# Spec: CFG-001\ndef test_x():\n    assert True\n", encoding="utf-8")
            (root / "e2e" / "required_tests.json").write_text(json.dumps({"unit": []}), encoding="utf-8")
            problems: list[str] = []
            mapping = checker.scan_annotations(root, problems)
            self.assertEqual(mapping, {})
            self.assertTrue(any("not in e2e/required_tests.json" in problem for problem in problems))


class TraceabilityValidationTest(unittest.TestCase):
    def make_spec(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        (root / "requirements").mkdir()
        (root / "decisions").mkdir()
        (root / "stories.md").write_text("## US-001 — Story\n", encoding="utf-8")
        (root / "decisions" / "0001-test.md").write_text("- **Status:** Accepted\n", encoding="utf-8")
        (root / "decisions" / "README.md").write_text(
            "| ADR | Title | Status |\n|---|---|---|\n| [0001](0001-test.md) | Test | accepted |\n", encoding="utf-8"
        )
        (root / "requirements" / "a.md").write_text(
            "### ABC-001 — Test requirement\n**EARS:** It shall work.\n**Verify:** unit, contract\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n", encoding="utf-8"
        )
        return tmp, root

    def test_load_requirements_rejects_missing_tags_and_unknown_stories(self):
        tmp, root = self.make_spec()
        try:
            requirements = checker.load_requirements(root)
            self.assertIn("ABC-001", requirements)
            self.assertEqual(requirements["ABC-001"]["tiers"], ["unit", "contract"])
            (root / "requirements" / "a.md").write_text(
                "### ABC-001 — Test requirement\n**Verify:** unit\n**Stories:** US-001\n", encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "missing Decision tag"):
                checker.load_requirements(root)
            (root / "requirements" / "a.md").write_text(
                "### ABC-001 — Test requirement\n**Verify:** unit\n**Stories:** US-999\n**Decision:** ADR-0001\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "not found in stories.md"):
                checker.load_requirements(root)
        finally:
            tmp.cleanup()

    def test_validate_adrs_rejects_superseded_reference_and_status_mismatch(self):
        tmp, root = self.make_spec()
        try:
            (root / "decisions" / "README.md").write_text(
                "| ADR | Title | Status |\n|---|---|---|\n| [0001](0001-test.md) | Test | superseded by adr-0002 |\n",
                encoding="utf-8",
            )
            requirements = checker.load_requirements(root)
            problems = checker.validate_adrs(requirements, root)
            self.assertTrue(any("ADR-0001 is not accepted" in problem for problem in problems), problems)
            (root / "decisions" / "README.md").write_text(
                "| ADR | Title | Status |\n|---|---|---|\n| [0001](0001-test.md) | Test | accepted |\n", encoding="utf-8"
            )
            (root / "decisions" / "0001-test.md").write_text("- **Status:** Superseded by ADR-0002\n", encoding="utf-8")
            problems = checker.validate_adrs(requirements, root)
            self.assertTrue(any("does not match README status" in problem for problem in problems), problems)
        finally:
            tmp.cleanup()

    def test_validate_mapping_reports_missing_tier_unknown_id_and_withdrawn_tags(self):
        requirements = {
            "ABC-001": {"file": "a.md", "title": "A", "tiers": ["unit", "contract"], "adrs": [], "status": "active"},
            "ABC-002": {"file": "a.md", "title": "B", "tiers": ["unit"], "adrs": [], "status": "withdrawn"},
        }
        mapping = {
            "ABC-001": [("unit", "internal/a_test.go::TestA")],
            "ABC-002": [("unit", "internal/a_test.go::TestB")],
            "ZZZ-999": [("unit", "internal/a_test.go::TestC")],
        }
        problems = checker.validate_mapping(requirements, mapping)
        self.assertTrue(any("unknown requirement" in problem for problem in problems), problems)
        self.assertTrue(any("Verify requires contract tier" in problem for problem in problems), problems)
        self.assertTrue(any("withdrawn requirement must not have annotated tests" in problem for problem in problems), problems)


class TraceabilityCliTest(unittest.TestCase):
    def make_workspace(self, workspace: Path) -> Path:
        spec_dir = workspace / "spec"
        (spec_dir / "requirements").mkdir(parents=True)
        (spec_dir / "decisions").mkdir()
        (spec_dir / "stories.md").write_text("## US-001 — Story\n", encoding="utf-8")
        (spec_dir / "decisions" / "0001-test.md").write_text("- **Status:** Accepted\n", encoding="utf-8")
        (spec_dir / "decisions" / "README.md").write_text(
            "| ADR | Title | Status |\n|---|---|---|\n| [0001](0001-test.md) | Test | accepted |\n", encoding="utf-8"
        )
        (spec_dir / "requirements" / "a.md").write_text(
            "### ABC-001 — Test requirement\n**EARS:** It shall work.\n**Verify:** unit\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n", encoding="utf-8"
        )
        artifact_root = workspace / "fudgedr"
        (artifact_root / "internal" / "pkg").mkdir(parents=True)
        (artifact_root / "e2e").mkdir()
        (artifact_root / "go.mod").write_text("module example\n", encoding="utf-8")
        (artifact_root / "e2e" / "required_tests.json").write_text(
            json.dumps({"unit": [], "outer": [], "live": []}), encoding="utf-8"
        )
        (artifact_root / "internal" / "pkg" / "x_test.go").write_text(
            "package pkg\n\n// Spec: ABC-001\nfunc TestX(t *testing.T) {\n}\n", encoding="utf-8"
        )
        return spec_dir

    def test_check_only_skips_committed_matrix_diff_and_write_renders(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_dir = self.make_workspace(Path(tmp))
            original_root = checker.ROOT
            checker.ROOT = spec_dir
            try:
                matrix = spec_dir / "traceability.md"
                matrix.write_text("stale\n", encoding="utf-8")
                self.assertEqual(checker.main(["--check-only"]), 0)
                self.assertEqual(matrix.read_text(encoding="utf-8"), "stale\n")
                self.assertEqual(checker.main([]), 1)
                self.assertEqual(checker.main(["--write"]), 0)
                self.assertIn("| ABC-001 |", matrix.read_text(encoding="utf-8"))
                matrix.write_text("stale again\n", encoding="utf-8")
                self.assertEqual(checker.main(["--check-only", "--write"]), 2)
                self.assertEqual(matrix.read_text(encoding="utf-8"), "stale again\n")
                self.assertEqual(checker.main(["--bogus"]), 2)
            finally:
                checker.ROOT = original_root

    def test_check_only_still_fails_on_missing_requirement_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            spec_dir = self.make_workspace(workspace)
            (workspace / "fudgedr" / "internal" / "pkg" / "x_test.go").unlink()
            original_root = checker.ROOT
            checker.ROOT = spec_dir
            try:
                self.assertEqual(checker.main(["--check-only"]), 1)
            finally:
                checker.ROOT = original_root


class Sto022PolicyProbeTest(unittest.TestCase):
    BUCKET = "fudge-bucket"
    PROJECT = "nextcloud"
    ENV = "production"
    TARGET_ENV = "staging"

    @classmethod
    def setUpClass(cls):
        spec_root = Path(__file__).resolve().parent
        text = (spec_root / "requirements" / "storage.md").read_text(encoding="utf-8")
        section = re.search(r"### STO-022 .*?(?=^### |\Z)", text, re.M | re.S)
        if section is None:
            raise AssertionError("STO-022 section not found")
        policy_match = re.search(r"```json\n(.*?)\n```", section.group(0), re.S)
        if policy_match is None:
            raise AssertionError("STO-022 JSON policy template not found")
        cls.policy = cls._substitute(json.loads(policy_match.group(1)))

    @classmethod
    def _substitute(cls, value):
        if isinstance(value, str):
            return (
                value.replace("<bucket>", cls.BUCKET)
                .replace("<project>", cls.PROJECT)
                .replace("<env>", cls.ENV)
                .replace("<target-env>", cls.TARGET_ENV)
            )
        if isinstance(value, list):
            return [cls._substitute(item) for item in value]
        if isinstance(value, dict):
            return {key: cls._substitute(item) for key, item in value.items()}
        return value

    def _bucket_arn(self):
        return f"arn:aws:s3:::{self.BUCKET}"

    def _object_arn(self, key):
        return f"{self._bucket_arn()}/{key}"

    def allowed(self, action, key):
        for statement in self.policy["Statement"]:
            if statement.get("Effect") != "Allow":
                continue
            actions = statement["Action"]
            if isinstance(actions, str):
                actions = [actions]
            if action not in actions:
                continue
            resources = statement["Resource"]
            if isinstance(resources, str):
                resources = [resources]
            if action == "s3:ListBucket":
                if not any(fnmatch.fnmatchcase(self._bucket_arn(), resource) for resource in resources):
                    continue
                prefixes = statement.get("Condition", {}).get("StringLike", {}).get("s3:prefix", [])
                if any(fnmatch.fnmatchcase(key, prefix) for prefix in prefixes):
                    return True
            elif any(fnmatch.fnmatchcase(self._object_arn(key), resource) for resource in resources):
                return True
        return False

    def test_get_object_excludes_removed_doctor_probe_prefix(self):
        resources = []
        for statement in self.policy["Statement"]:
            actions = statement["Action"]
            if isinstance(actions, str):
                actions = [actions]
            if "s3:GetObject" in actions:
                value = statement["Resource"]
                resources.extend([value] if isinstance(value, str) else value)
        self.assertNotIn(
            f"arn:aws:s3:::{self.BUCKET}/{self.PROJECT}/{self.ENV}/locks/.fudge-doctor-probes/*",
            resources,
        )
        self.assertTrue(
            self.allowed(
                "s3:GetObject",
                f"{self.PROJECT}/{self.ENV}/live/{self.TARGET_ENV}/probes/sentinel.json",
            )
        )

    def test_doctor_probe_permissions_match_policy(self):
        prefix = f"{self.PROJECT}/{self.ENV}"
        live = f"{prefix}/live/{self.TARGET_ENV}"
        for key in (
            f"{prefix}/runs/run-1.json",
            f"{prefix}/drills/offline/latest.json",
            f"{prefix}/restic/data/abc",
            f"{prefix}/locks/lease.json",
            f"{live}/state/quiesce.json",
            f"{live}/probes/sentinel.json",
        ):
            self.assertTrue(self.allowed("s3:GetObject", key), key)
        for key in (
            f"{prefix}/state/quiesce.json",
            f"{prefix}/probes/probe.json",
            f"{prefix}/locks/other.json",
            f"{prefix}/locks/.fudge-doctor-probes/sentinel.json",
            f"other/{self.ENV}/locks/.fudge-doctor-probes/sentinel.json",
            f"{self.PROJECT}/other/locks/.fudge-doctor-probes/sentinel.json",
        ):
            self.assertFalse(self.allowed("s3:GetObject", key), key)
        for action in ("s3:PutObject", "s3:DeleteObject"):
            for key in (
                f"{live}/state/pending-drill.json",
                f"{live}/probes/sentinel.json",
                f"{live}/locks/lease.json",
            ):
                self.assertTrue(self.allowed(action, key), f"{action} {key}")
            for key in (
                f"{prefix}/locks/lease.json",
                f"{prefix}/locks/.fudge-doctor-probes/sentinel.json",
                f"{prefix}/state/quiesce.json",
                f"{prefix}/probes/probe.json",
                f"{prefix}/locks/other.json",
                f"{prefix}/runs/run-1.json",
            ):
                self.assertFalse(self.allowed(action, key), f"{action} {key}")
        for key in (
            f"{prefix}/runs/",
            f"{prefix}/drills/",
            f"{prefix}/restic/",
            f"{live}/",
        ):
            self.assertTrue(self.allowed("s3:ListBucket", key), key)
        for key in (
            "",
            f"{prefix}/state/",
            f"{prefix}/locks/",
            f"{prefix}/probes/",
            f"other/{self.ENV}/runs/",
            f"{self.PROJECT}/other/runs/",
        ):
            self.assertFalse(self.allowed("s3:ListBucket", key), key)


class IacDocumentationTest(unittest.TestCase):
    HASHED_HOST_DIR = '/etc/fudge/<project>-<env>-<first8hex(sha256(project+"\\x00"+env))>/'
    SUPERSEDED_ADRS = {"0002", "0004", "0005", "0006", "0009", "0010", "0011", "0012", "0013", "0016"}

    @classmethod
    def setUpClass(cls):
        cls.spec_dir = Path(__file__).resolve().parent
        cls.workspace = cls.spec_dir.parent
        artifact_root = checker.find_artifact_root(cls.spec_dir)
        cls.iac_dir = artifact_root / "e2e" / "iac"
        cls.root_readme = artifact_root / "README.md"

    def _iac_files(self):
        self.assertTrue(self.iac_dir.is_dir(), f"missing IaC directory {self.iac_dir}")
        return [path for path in sorted(self.iac_dir.rglob("*")) if path.is_file()]

    def _doc_files(self):
        return self._iac_files() + [self.root_readme]

    def _relative(self, path):
        return path.relative_to(self.workspace)

    def test_no_production_state_write_claims(self):
        negation = re.compile(r"(?i)\b(?:not|never|no|forbid(?:den)?|denied|without)\b")
        for path in self._doc_files():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "state/" in line and re.search(r"\bwrite\b", line) and not negation.search(line):
                    self.fail(
                        f"{self._relative(path)}:{number}: production state/ write claim: {line.strip()}"
                    )

    def test_host_paths_are_hashed(self):
        for path in self._doc_files():
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"/etc/fudge/[^\n]*", text):
                snippet = match.group(0)
                if snippet.startswith(self.HASHED_HOST_DIR) or snippet.startswith("/etc/fudge/*"):
                    continue
                self.fail(f"{self._relative(path)}: un-hashed host path: {snippet.strip()}")

    def test_no_superseded_adr_references(self):
        files = list(self._doc_files())
        files.extend(sorted((self.spec_dir / "requirements").glob("*.md")))
        for name in ("risks.md", "ARCH.md", "SPEC.md", "GLOSSARY.md", "stories.md"):
            files.append(self.spec_dir / name)
        for path in files:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for adr in re.findall(r"ADR-(\d{4})", line):
                    if adr in self.SUPERSEDED_ADRS:
                        self.fail(f"{self._relative(path)}:{number}: superseded ADR-{adr}: {line.strip()}")

    def test_canonical_config_example_matches_scaffold_layout(self):
        config_md = (self.spec_dir / "requirements" / "config.md").read_text(encoding="utf-8")
        example = config_md.split("## Canonical example configuration", 1)[1]
        base, overlays = example.split("Production overlay `fudge.production.toml`:", 1)
        self.assertNotIn("[hosts.", base)
        self.assertNotIn("[drivers.", base)
        self.assertNotIn("uncloud_context =", base)
        self.assertIn('uncloud_context = "erpnext-prod"', overlays)
        self.assertIn("[hosts.host-a]", overlays)
        self.assertIn("[drivers.db]", overlays)
        self.assertIn("Live-target overlay `fudge.production-live.toml`:", example)
        self.assertIn('uncloud_context = "erpnext-production-live"', example)
        self.assertIn("live_target = true", example)

    def test_recover_scripts_use_canonical_config_and_quote_paths(self):
        lib_text = (self.iac_dir / "common" / "lib.sh").read_text(encoding="utf-8")
        self.assertIn("shell_quote", lib_text)
        for script in sorted(self.iac_dir.glob("*/recover.sh")):
            text = script.read_text(encoding="utf-8")
            self.assertNotIn("toml_get()", text, str(script))
            self.assertIn("load_config_json", text, str(script))
            self.assertIn("create_path_driver_dirs", text, str(script))


if __name__ == "__main__":
    unittest.main()
