#!/usr/bin/env python3
"""Self-tests for spec/check_traceability.py."""

from __future__ import annotations

import fnmatch
import json
import re
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_traceability as checker


class TraceabilityCheckerTest(unittest.TestCase):
    def make_workspace(self) -> tuple[Path, Path]:
        tmp = Path(tempfile.mkdtemp())
        root = tmp / "spec"
        repo = tmp / "fudgedr"
        (root / "requirements").mkdir(parents=True)
        (root / "decisions").mkdir(parents=True)
        (repo / "internal" / "pkg").mkdir(parents=True)
        (repo / "contract").mkdir(parents=True)
        (repo / "e2e" / "live").mkdir(parents=True)
        (repo / "e2e" / "outer").mkdir(parents=True)
        (root / "stories.md").write_text("## US-001 — Story one\n\n## US-002 — Story two\n", encoding="utf-8")
        (root / "decisions" / "README.md").write_text(
            "| ADR | Decision | Status |\n|---|---|---|\n"
            "| [0001](0001-a.md) | A | accepted |\n"
            "| [0002](0002-b.md) | B | superseded by ADR-0001 |\n",
            encoding="utf-8",
        )
        (root / "decisions" / "0001-a.md").write_text(
            "# ADR-0001 — A\n\n- **Status:** accepted\n- **Supersedes:** —\n", encoding="utf-8"
        )
        (root / "decisions" / "0002-b.md").write_text(
            "# ADR-0002 — B\n\n- **Status:** superseded by ADR-0001\n- **Supersedes:** —\n", encoding="utf-8"
        )
        (root / "requirements" / "abc.md").write_text(
            "# Requirements\n\n### ABC-001 — Test requirement\n"
            "**Verify:** unit, contract, e2e\n**Stories:** US-001\n**Decision:** ADR-0001\n",
            encoding="utf-8",
        )
        (repo / "internal" / "pkg" / "pkg_test.go").write_text(
            "package pkg\n\nfunc TestUnit(t *testing.T) { if false { t.Fatal(\"unreachable\") } }\n", encoding="utf-8"
        )
        (repo / "contract" / "c_test.go").write_text(
            "package contract\n\nfunc TestContract(t *testing.T) { if false { t.Fatal(\"unreachable\") } }\n", encoding="utf-8"
        )
        (repo / "e2e" / "live" / "test_live.py").write_text("def test_live():\n    assert True\n", encoding="utf-8")
        (repo / "e2e" / "outer" / "test_outer.py").write_text("def test_outer():\n    assert True\n", encoding="utf-8")
        (repo / "e2e" / "test_unit.py").write_text(
            "def test_unit():\n    assert True\n\ndef test_stale():\n    assert True\n", encoding="utf-8"
        )
        (repo / "e2e" / "test_required_tests.py").write_text(
            "def test_required_test_enforcement_fails_closed():\n    assert True\n", encoding="utf-8"
        )
        (repo / "required_go_tests.json").write_text(
            json.dumps(
                {
                    "tests": [
                        f"{checker.MODULE}/internal/pkg::TestUnit",
                        f"{checker.MODULE}/contract::TestContract",
                    ]
                }
            ),
            encoding="utf-8",
        )
        (repo / "e2e" / "required_tests.json").write_text(
            json.dumps(
                {
                    "unit": [
                        "test_unit.py::test_unit",
                        "test_required_tests.py::test_required_test_enforcement_fails_closed",
                    ],
                    "outer": ["outer/test_outer.py::test_outer"],
                    "live": ["live/test_live.py::test_live"],
                }
            ),
            encoding="utf-8",
        )
        return root, repo

    def base_nonreq(self) -> list[tuple[str, str, str]]:
        return [
            ("e2e/test_unit.py::test_unit", "unit", "harness unit test"),
            (
                "e2e/test_required_tests.py::test_required_test_enforcement_fails_closed",
                "unit",
                "CI script unit test",
            ),
            ("e2e/outer/test_outer.py::test_outer", "outer", "outer harness proof"),
        ]

    def build_matrix(
        self,
        rows: list[tuple[str, str, str, str]],
        nonreq: list[tuple[str, str, str]] | None = None,
    ) -> str:
        lines = [
            "# Traceability",
            "",
            "| Requirement | Domain file | Summary | Test artifacts / tier |",
            "|---|---|---|---|",
        ]
        for rid, domain, summary, artifacts in rows:
            lines.append(f"| {rid} | {domain} | {summary} | {artifacts} |")
        if nonreq is not None:
            lines.extend(
                [
                    "",
                    "## Non-requirement tests",
                    "",
                    "| Test | Manifest tier | Reason |",
                    "|---|---|---|",
                ]
            )
            for artifact, tier, reason in nonreq:
                lines.append(f"| {artifact} | {tier} | {reason} |")
        return "\n".join(lines) + "\n"

    def base_matrix(self, artifacts: str | None = None, summary: str = "Test requirement") -> str:
        if artifacts is None:
            artifacts = (
                "internal/pkg/pkg_test.go::TestUnit; "
                "contract/c_test.go::TestContract; "
                "e2e/live/test_live.py::test_live"
            )
        return self.build_matrix(
            [("ABC-001", "`requirements/abc.md`", summary, artifacts)], self.base_nonreq()
        )

    def write_requirement(self, root: Path, content: str, filename: str = "abc.md") -> None:
        (root / "requirements" / filename).write_text(content, encoding="utf-8")

    def test_valid_mini_workspace_passes(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        self.assertEqual(checker.validate_rows(requirements, self.base_matrix(), repo), [])
        self.assertEqual(checker.validate_adrs(requirements, root), [])

    def test_mapped_test_without_assertions_rejected(self):
        root, repo = self.make_workspace()
        (repo / "internal" / "pkg" / "pkg_test.go").write_text(
            "package pkg\n\nfunc TestUnit(t *testing.T) {}\n", encoding="utf-8"
        )
        requirements = checker.load_requirements(root)
        problems = checker.validate_rows(requirements, self.base_matrix(), repo)
        self.assertTrue(any("has no assertion" in problem for problem in problems), problems)

    def test_extra_manifest_tests_need_not_be_mapped(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        # e2e/test_unit.py::test_unit and the CI script test are in the manifest
        # but are intentionally absent from the traceability matrix.
        matrix = self.build_matrix(
            [
                (
                    "ABC-001",
                    "`requirements/abc.md`",
                    "Test requirement",
                    "internal/pkg/pkg_test.go::TestUnit; contract/c_test.go::TestContract; e2e/live/test_live.py::test_live",
                )
            ]
        )
        self.assertEqual(checker.validate_rows(requirements, matrix, repo), [])

    def test_test_reuse_cap_rejected(self):
        root, repo = self.make_workspace()
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit\n**Stories:** US-001\n**Decision:** ADR-0001\n\n"
            "### ABC-002 — Second requirement\n**Verify:** unit\n**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        nonreq = [
            ("e2e/test_unit.py::test_unit", "unit", "harness unit test"),
            (
                "e2e/test_required_tests.py::test_required_test_enforcement_fails_closed",
                "unit",
                "CI script unit test",
            ),
            ("e2e/outer/test_outer.py::test_outer", "outer", "outer harness proof"),
            ("e2e/live/test_live.py::test_live", "live", "e2e proof"),
            ("contract/c_test.go::TestContract", "contract", "contract supporting test"),
        ]
        matrix = self.build_matrix(
            [
                ("ABC-001", "`requirements/abc.md`", "Test requirement", "internal/pkg/pkg_test.go::TestUnit"),
                ("ABC-002", "`requirements/abc.md`", "Second requirement", "internal/pkg/pkg_test.go::TestUnit"),
            ],
            nonreq,
        )
        with unittest.mock.patch.object(checker, "MAX_TEST_REUSE", 1):
            problems = checker.validate_rows(requirements, matrix, repo)
        self.assertTrue(any("is reused by" in problem for problem in problems), problems)

    def test_duplicate_requirement_id_across_files_rejected(self):
        root, _repo = self.make_workspace()
        self.write_requirement(
            root,
            "### ABC-001 — Duplicate\n**Verify:** unit\n**Stories:** US-001\n**Decision:** ADR-0001\n",
            "def.md",
        )
        with self.assertRaisesRegex(ValueError, "duplicate requirement ID"):
            checker.load_requirements(root)

    def test_duplicate_requirement_id_within_file_rejected(self):
        root, _repo = self.make_workspace()
        self.write_requirement(
            root,
            "### ABC-001 — First\n**Verify:** unit\n**Stories:** US-001\n**Decision:** ADR-0001\n\n"
            "### ABC-001 — Second\n**Verify:** unit\n**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        with self.assertRaisesRegex(ValueError, "duplicate requirement ID"):
            checker.load_requirements(root)

    def test_duplicate_matrix_row_and_duplicate_artifact_rejected(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [
                ("ABC-001", "`requirements/abc.md`", "Test requirement", "internal/pkg/pkg_test.go::TestUnit"),
                ("ABC-001", "`requirements/abc.md`", "Test requirement", "contract/c_test.go::TestContract"),
            ],
            self.base_nonreq() + [("e2e/live/test_live.py::test_live", "live", "e2e proof")],
        )
        self.assertTrue(any("duplicate traceability row" in p for p in checker.validate_rows(requirements, matrix, repo)))
        matrix = self.base_matrix(
            "internal/pkg/pkg_test.go::TestUnit; internal/pkg/pkg_test.go::TestUnit; "
            "contract/c_test.go::TestContract; e2e/live/test_live.py::test_live"
        )
        self.assertTrue(any("duplicate test artifact" in p for p in checker.validate_rows(requirements, matrix, repo)))

    def test_withdrawn_requirement_semantics(self):
        root, repo = self.make_workspace()
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Status:** withdrawn\n**Verify:** unit, contract, e2e\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        nonreq = self.base_nonreq() + [
            ("internal/pkg/pkg_test.go::TestUnit", "unit", "withdrawn requirement proof"),
            ("contract/c_test.go::TestContract", "contract", "withdrawn requirement proof"),
            ("e2e/live/test_live.py::test_live", "live", "withdrawn requirement proof"),
        ]
        matrix = self.build_matrix(
            [("ABC-001", "`requirements/abc.md`", "Test requirement", "withdrawn")], nonreq
        )
        self.assertEqual(checker.validate_rows(requirements, matrix, repo), [])
        matrix = self.build_matrix(
            [
                (
                    "ABC-001",
                    "`requirements/abc.md`",
                    "Test requirement",
                    "internal/pkg/pkg_test.go::TestUnit",
                )
            ],
            self.base_nonreq(),
        )
        self.assertTrue(any("withdrawn" in p for p in checker.validate_rows(requirements, matrix, repo)))

    def test_non_withdrawn_marked_withdrawn_and_withdrawn_with_artifacts_rejected(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [("ABC-001", "`requirements/abc.md`", "Test requirement", "withdrawn")], self.base_nonreq()
        )
        self.assertTrue(any("non-withdrawn" in p for p in checker.validate_rows(requirements, matrix, repo)))
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Status:** withdrawn\n**Verify:** unit, contract, e2e\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [
                (
                    "ABC-001",
                    "`requirements/abc.md`",
                    "Test requirement",
                    "withdrawn; internal/pkg/pkg_test.go::TestUnit",
                )
            ],
            self.base_nonreq(),
        )
        self.assertTrue(any("must not map test artifacts" in p for p in checker.validate_rows(requirements, matrix, repo)))

    def test_unknown_requirement_status_rejected(self):
        root, _repo = self.make_workspace()
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Status:** proposed\n**Verify:** unit\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        with self.assertRaisesRegex(ValueError, "unknown requirement status"):
            checker.load_requirements(root)

    def test_stories_validation(self):
        root, repo = self.make_workspace()
        self.assertEqual(checker.load_requirements(root)["ABC-001"]["stories"], ["US-001"])
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit, contract, e2e\n"
            "**Stories:** US-999\n**Decision:** ADR-0001\n",
        )
        with self.assertRaisesRegex(ValueError, "US-999"):
            checker.load_requirements(root)
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit, contract, e2e\n"
            "**Decision:** ADR-0001\n",
        )
        with self.assertRaisesRegex(ValueError, "missing Stories tag"):
            checker.load_requirements(root)
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit, contract, e2e\n"
            "**Stories:** \n**Decision:** ADR-0001\n",
        )
        with self.assertRaisesRegex(ValueError, "empty Stories tag"):
            checker.load_requirements(root)

    def test_domain_summary_and_columns(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [("ABC-001", "`requirements/other.md`", "Test requirement", "internal/pkg/pkg_test.go::TestUnit")],
            self.base_nonreq()
            + [
                ("contract/c_test.go::TestContract", "contract", "contract proof"),
                ("e2e/live/test_live.py::test_live", "live", "e2e proof"),
            ],
        )
        self.assertTrue(any("domain column" in p for p in checker.validate_rows(requirements, matrix, repo)))
        matrix = self.base_matrix(summary="Wrong summary")
        self.assertTrue(any("summary column" in p for p in checker.validate_rows(requirements, matrix, repo)))
        matrix = (
            "| Requirement | Domain file | Summary | Test artifacts / tier |\n|---|---|---|---|\n"
            "| ABC-001 | `requirements/abc.md` | Test requirement |\n"
            + self.build_matrix([], self.base_nonreq()).split("## Non-requirement tests")[1].join(
                ["## Non-requirement tests", ""]
            )
        )
        self.assertTrue(any("malformed traceability row" in p for p in checker.validate_rows(requirements, matrix, repo)))

    def test_adr_validation(self):
        root, _repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        self.assertEqual(checker.validate_adrs(requirements, root), [])

        # ADR referenced but missing from README (file exists): must not synthesize accepted.
        (root / "decisions" / "0009-missing.md").write_text(
            "# ADR-0009\n\n- **Status:** accepted\n", encoding="utf-8"
        )
        requirements["ABC-001"]["adrs"] = ["0009"]
        problems = checker.validate_adrs(requirements, root)
        self.assertTrue(any("ADR-0009" in p and "README" in p for p in problems), problems)

        # Proposed and rejected ADRs are rejected.
        for adr_id, status in (("0003", "proposed"), ("0004", "rejected")):
            (root / "decisions" / f"{adr_id}-x.md").write_text(
                f"# ADR-{adr_id}\n\n- **Status:** {status}\n", encoding="utf-8"
            )
            readme = root / "decisions" / "README.md"
            readme.write_text(
                readme.read_text(encoding="utf-8") + f"| [{adr_id}]({adr_id}-x.md) | X | {status} |\n",
                encoding="utf-8",
            )
            requirements["ABC-001"]["adrs"] = [adr_id]
            problems = checker.validate_adrs(requirements, root)
            self.assertTrue(any(f"ADR-{adr_id}" in p and ("not accepted" in p or "unsupported" in p) for p in problems), problems)

        # Superseded ADR is still rejected.
        requirements["ABC-001"]["adrs"] = ["0002"]
        problems = checker.validate_adrs(requirements, root)
        self.assertTrue(any("ADR-0002" in p and "superseded" in p for p in problems), problems)

        # Remove the temporary invalid ADRs; only exact accepted passes.
        for adr_id in ("0003", "0004", "0009"):
            for path in (root / "decisions").glob(f"{adr_id}-*.md"):
                path.unlink()
        readme = root / "decisions" / "README.md"
        readme.write_text(
            "| ADR | Decision | Status |\n|---|---|---|\n"
            "| [0001](0001-a.md) | A | accepted |\n"
            "| [0002](0002-b.md) | B | superseded by ADR-0001 |\n",
            encoding="utf-8",
        )
        requirements["ABC-001"]["adrs"] = ["0001"]
        self.assertEqual(checker.validate_adrs(requirements, root), [])

    def test_adr_readme_and_file_status_consistency(self):
        root, _repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        readme = root / "decisions" / "README.md"
        readme.write_text(
            "| ADR | Decision | Status |\n|---|---|---|\n"
            "| [0001](0001-a.md) | A | accepted |\n"
            "| [0002](0002-b.md) | B | superseded by ADR-0001 |\n"
            "| [0099](0099-missing.md) | Missing | accepted |\n",
            encoding="utf-8",
        )
        problems = checker.validate_adrs(requirements, root)
        self.assertTrue(any("ADR-0099" in p and "no ADR file" in p for p in problems), problems)
        readme.write_text(
            "| ADR | Decision | Status |\n|---|---|---|\n"
            "| [0001](0001-a.md) | A | accepted |\n"
            "| [0002](0002-b.md) | B | superseded by ADR-0001 |\n",
            encoding="utf-8",
        )
        (root / "decisions" / "0001-a.md").write_text(
            "# ADR-0001\n\n- **Status:** proposed\n", encoding="utf-8"
        )
        problems = checker.validate_adrs(requirements, root)
        self.assertTrue(any("ADR-0001" in p and "does not match README status" in p for p in problems), problems)

    def test_duplicate_adr_reference_rejected(self):
        root, _repo = self.make_workspace()
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit, contract, e2e\n"
            "**Stories:** US-001\n**Decision:** ADR-0001, ADR-0001\n",
        )
        with self.assertRaisesRegex(ValueError, "duplicate ADR reference"):
            checker.load_requirements(root)

    def test_e2e_manifest_tier_and_go_tier_rules(self):
        root, repo = self.make_workspace()
        # Top-level e2e manifest-unit test cannot satisfy a contract requirement.
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** contract\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        nonreq = self.base_nonreq() + [
            ("internal/pkg/pkg_test.go::TestUnit", "unit", "unit proof"),
            ("e2e/live/test_live.py::test_live", "live", "e2e proof"),
        ]
        matrix = self.build_matrix(
            [("ABC-001", "`requirements/abc.md`", "Test requirement", "e2e/test_unit.py::test_unit")], nonreq
        )
        problems = checker.validate_rows(requirements, matrix, repo)
        self.assertTrue(any("resolves to unit tier not in Verify" in p for p in problems), problems)

        # outer and live resolve to e2e.
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** e2e\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        nonreq = self.base_nonreq() + [
            ("internal/pkg/pkg_test.go::TestUnit", "unit", "unit proof"),
            ("contract/c_test.go::TestContract", "contract", "contract proof"),
        ]
        for artifact in ("e2e/outer/test_outer.py::test_outer", "e2e/live/test_live.py::test_live"):
            if artifact == "e2e/outer/test_outer.py::test_outer":
                rows_nonreq = [x for x in nonreq if x[0] != artifact] + [
                    ("e2e/live/test_live.py::test_live", "live", "e2e proof")
                ]
            else:
                rows_nonreq = nonreq
            matrix = self.build_matrix(
                [("ABC-001", "`requirements/abc.md`", "Test requirement", artifact)], rows_nonreq
            )
            self.assertEqual(checker.validate_rows(requirements, matrix, repo), [])

        # Go unit cannot satisfy contract; Go contract cannot satisfy unit.
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** contract\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [("ABC-001", "`requirements/abc.md`", "Test requirement", "internal/pkg/pkg_test.go::TestUnit")],
            self.base_nonreq()
            + [
                ("contract/c_test.go::TestContract", "contract", "contract proof"),
                ("e2e/live/test_live.py::test_live", "live", "e2e proof"),
            ],
        )
        problems = checker.validate_rows(requirements, matrix, repo)
        self.assertTrue(any("unit tier not in Verify" in p for p in problems), problems)

        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [("ABC-001", "`requirements/abc.md`", "Test requirement", "contract/c_test.go::TestContract")],
            self.base_nonreq()
            + [
                ("internal/pkg/pkg_test.go::TestUnit", "unit", "unit proof"),
                ("e2e/live/test_live.py::test_live", "live", "e2e proof"),
            ],
        )
        problems = checker.validate_rows(requirements, matrix, repo)
        self.assertTrue(any("contract tier not in Verify" in p for p in problems), problems)

        # Verify including both allows both tiers.
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit, contract\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [
                (
                    "ABC-001",
                    "`requirements/abc.md`",
                    "Test requirement",
                    "internal/pkg/pkg_test.go::TestUnit; contract/c_test.go::TestContract",
                )
            ],
            self.base_nonreq() + [("e2e/live/test_live.py::test_live", "live", "e2e proof")],
        )
        self.assertEqual(checker.validate_rows(requirements, matrix, repo), [])

    def _requirement_with_single_artifact(self, root: Path, verify: str = "unit") -> dict:
        self.write_requirement(
            root,
            f"### ABC-001 — Test requirement\n**Verify:** {verify}\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        return checker.load_requirements(root)

    def _matrix_for_artifact(self, artifact: str) -> str:
        nonreq = [
            ("e2e/test_unit.py::test_unit", "unit", "harness unit test"),
            (
                "e2e/test_required_tests.py::test_required_test_enforcement_fails_closed",
                "unit",
                "CI script unit test",
            ),
            ("e2e/outer/test_outer.py::test_outer", "outer", "outer harness proof"),
            ("e2e/live/test_live.py::test_live", "live", "e2e proof"),
            ("contract/c_test.go::TestContract", "contract", "contract proof"),
        ]
        return self.build_matrix(
            [("ABC-001", "`requirements/abc.md`", "Test requirement", artifact)], nonreq
        )

    def test_go_signature_validation(self):
        root, repo = self.make_workspace()
        # Valid explicit artifact passes.
        requirements = self._requirement_with_single_artifact(root, "unit")
        self.assertEqual(
            checker.validate_rows(requirements, self._matrix_for_artifact("internal/pkg/pkg_test.go::TestUnit"), repo),
            [],
        )
        cases = {
            "TestWrongSignature": "func TestWrongSignature(t *testing.T, x int) {}\n",
            "TestNoTestingT": "func TestNoTestingT(x int) {}\n",
            "TestReturnsValue": "func TestReturnsValue(t *testing.T) error { return nil }\n",
            "TestCommented": "// func TestCommented(t *testing.T) {}\n",
        }
        tests = [
            f"{checker.MODULE}/internal/pkg::TestUnit",
            f"{checker.MODULE}/contract::TestContract",
        ]
        for name, body in cases.items():
            path = repo / "internal" / "pkg" / f"{name.lower()}_test.go"
            path.write_text("package pkg\n\n" + body, encoding="utf-8")
            (repo / "required_go_tests.json").write_text(
                json.dumps({"tests": tests + [f"{checker.MODULE}/internal/pkg::{name}"]}), encoding="utf-8"
            )
            problems = checker.validate_rows(
                requirements, self._matrix_for_artifact(f"internal/pkg/{path.name}::{name}"), repo
            )
            self.assertTrue(problems, f"expected failure for {name}")
            path.unlink()
            (repo / "required_go_tests.json").write_text(json.dumps({"tests": tests}), encoding="utf-8")
        # Non-Test helper rejected.
        helper = repo / "internal" / "pkg" / "helper_test.go"
        helper.write_text("package pkg\n\nfunc helper(t *testing.T) {}\n", encoding="utf-8")
        problems = checker.validate_rows(
            requirements, self._matrix_for_artifact("internal/pkg/helper_test.go::helper"), repo
        )
        self.assertTrue(any("not a Test function" in p for p in problems), problems)
        # Duplicate Go symbol in same package rejected.
        dup = repo / "internal" / "pkg" / "dup_test.go"
        dup.write_text("package pkg\n\nfunc TestUnit(t *testing.T) {}\n", encoding="utf-8")
        problems = checker.validate_rows(
            requirements, self._matrix_for_artifact("internal/pkg/pkg_test.go::TestUnit"), repo
        )
        self.assertTrue(any("duplicate Go symbol" in p for p in problems), problems)

    def test_python_signature_and_duplicate_validation(self):
        root, repo = self.make_workspace()
        requirements = self._requirement_with_single_artifact(root, "e2e")
        cases = {
            "test_nested.py": ("def test_outer():\n    def test_nested():\n        pass\n", "test_nested"),
            "test_async.py": ("async def test_async():\n    pass\n", "test_async"),
            "test_dup.py": ("def test_dup():\n    pass\n\ndef test_dup():\n    pass\n", "test_dup"),
            "test_class.py": ("class TestX:\n    def test_method(self):\n        pass\n", "test_method"),
            "test_helper.py": ("def helper():\n    pass\n", "helper"),
        }
        e2e_manifest = json.loads((repo / "e2e" / "required_tests.json").read_text(encoding="utf-8"))
        for filename, (_body, symbol) in cases.items():
            e2e_manifest["unit"].append(f"{filename}::{symbol}")
        (repo / "e2e" / "required_tests.json").write_text(json.dumps(e2e_manifest), encoding="utf-8")
        for filename, (body, symbol) in cases.items():
            (repo / "e2e" / filename).write_text(body, encoding="utf-8")
            problems = checker.validate_rows(
                requirements, self._matrix_for_artifact(f"e2e/{filename}::{symbol}"), repo
            )
            self.assertTrue(problems, f"expected failure for {filename}::{symbol}")
        # Missing manifest key rejected.
        (repo / "e2e" / "test_extra.py").write_text("def test_extra():\n    pass\n", encoding="utf-8")
        problems = checker.validate_rows(
            requirements, self._matrix_for_artifact("e2e/test_extra.py::test_extra"), repo
        )
        self.assertTrue(any("not in e2e/required_tests.json" in p for p in problems), problems)

    def test_bad_artifact_tokens_rejected(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        bad_artifacts = [
            "internal/pkg/*_test.go",
            "internal/pkg/../pkg/pkg_test.go::TestUnit",
            "/internal/pkg/pkg_test.go::TestUnit",
            "internal/pkg/pkg_test.go::Test Unit",
            "internal/pkg/{pkg_test.go}::TestUnit",
            "internal/pkg/pkg_test.go::TestUnit;",
            "internal/pkg/pkg_test.go::TestMissing",
            "internal/pkg/pkg.go::TestUnit",
            "internal/pkg/pkg_test.go",
        ]
        for artifact in bad_artifacts:
            matrix = self.base_matrix(artifact)
            problems = checker.validate_rows(requirements, matrix, repo)
            self.assertTrue(problems, f"expected failure for {artifact}")

    def test_manifest_coverage_allows_extra_tests(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        self.assertEqual(checker.validate_rows(requirements, self.base_matrix(), repo), [])
        # Manifest tests that are not mapped to any requirement do not need a table.
        matrix = self.build_matrix(
            [
                (
                    "ABC-001",
                    "`requirements/abc.md`",
                    "Test requirement",
                    "internal/pkg/pkg_test.go::TestUnit; contract/c_test.go::TestContract; e2e/live/test_live.py::test_live",
                )
            ]
        )
        self.assertEqual(checker.validate_rows(requirements, matrix, repo), [])
        # Requirement mapping validations still apply.
        matrix = self.build_matrix(
            [
                (
                    "ABC-001",
                    "`requirements/abc.md`",
                    "Test requirement",
                    "internal/pkg/pkg_test.go::TestUnit; contract/c_test.go::TestContract",
                )
            ]
        )
        problems = checker.validate_rows(requirements, matrix, repo)
        self.assertTrue(any("Verify requires e2e tier" in p for p in problems), problems)
        matrix = self.build_matrix(
            [
                (
                    "ABC-001",
                    "`requirements/abc.md`",
                    "Test requirement",
                    "internal/pkg/pkg_test.go::TestUnit; contract/c_test.go::TestContract; e2e/live/test_live.py::test_stale",
                )
            ]
        )
        problems = checker.validate_rows(requirements, matrix, repo)
        self.assertTrue(any("test_stale" in p for p in problems), problems)

    def test_unknown_row_unknown_tier_and_missing_verify(self):
        root, repo = self.make_workspace()
        requirements = checker.load_requirements(root)
        matrix = self.build_matrix(
            [
                ("ABC-001", "`requirements/abc.md`", "Test requirement", "internal/pkg/pkg_test.go::TestUnit"),
                ("ZZZ-999", "`requirements/zzz.md`", "Unknown", "contract/c_test.go::TestContract"),
            ],
            self.base_nonreq()
            + [
                ("contract/c_test.go::TestContract", "contract", "contract proof"),
                ("e2e/live/test_live.py::test_live", "live", "e2e proof"),
            ],
        )
        self.assertTrue(any("without requirements" in p for p in checker.validate_rows(requirements, matrix, repo)))
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** integration\n"
            "**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        problems = checker.validate_rows(requirements, self.base_matrix(), repo)
        self.assertTrue(any("unknown Verify tier" in p for p in problems), problems)
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Stories:** US-001\n**Decision:** ADR-0001\n",
        )
        requirements = checker.load_requirements(root)
        problems = checker.validate_rows(requirements, self.base_matrix(), repo)
        self.assertTrue(any("missing Verify tag" in p for p in problems), problems)

    def test_missing_decision_tag_rejected(self):
        root, repo = self.make_workspace()
        self.write_requirement(
            root,
            "### ABC-001 — Test requirement\n**Verify:** unit, contract, e2e\n**Stories:** US-001\n",
        )
        requirements = checker.load_requirements(root)
        problems = checker.validate_rows(requirements, self.base_matrix(), repo)
        self.assertTrue(any("missing Decision tag" in p for p in problems), problems)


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
        cls.iac_dir = cls.workspace / "fudgedr" / "e2e" / "iac"
        cls.root_readme = cls.workspace / "fudgedr" / "README.md"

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
