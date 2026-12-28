#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stdlib-only tests for the action wrapper, parser, and metadata."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import post_comment  # noqa: E402
import run_scan  # noqa: E402


class ActionMetadataTest(unittest.TestCase):
    def test_action_yml_declares_contract(self):
        text = (ROOT / "action.yml").read_text(encoding="utf-8")
        for required in (
            "using: 'composite'",
            "trust_score:",
            "cert_id:",
            "tier_met:",
            "icon: 'shield'",
            "tier:",
            "reviewer:",
            "node-url:",
            "tools/bcos_engine.py",
        ):
            self.assertIn(required, text)

    def test_no_hardcoded_secrets_in_action(self):
        for path in (ROOT / "src").glob("*.py"):
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotIn("ghp_", text)
            self.assertNotIn("github_pat_", text)
            self.assertNotIn("x-admin-key: rc_", text)


class OutputParserTest(unittest.TestCase):
    def test_write_outputs_uses_github_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output.txt"
            previous = os.environ.get("GITHUB_OUTPUT")
            os.environ["GITHUB_OUTPUT"] = str(output)
            try:
                run_scan.write_outputs({
                    "trust_score": "72",
                    "cert_id": "BCOS-deadbeef",
                    "tier_met": "true",
                })
            finally:
                if previous is None:
                    del os.environ["GITHUB_OUTPUT"]
                else:
                    os.environ["GITHUB_OUTPUT"] = previous
            self.assertEqual(
                output.read_text(encoding="utf-8"),
                "trust_score=72\ncert_id=BCOS-deadbeef\ntier_met=true\n",
            )

    def test_write_outputs_rejects_multiline_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous = os.environ.get("GITHUB_OUTPUT")
            os.environ["GITHUB_OUTPUT"] = str(Path(tmp) / "output.txt")
            try:
                with self.assertRaises(ValueError):
                    run_scan.write_outputs({"cert_id": "BCOS-x\nforged=true"})
            finally:
                if previous is None:
                    del os.environ["GITHUB_OUTPUT"]
                else:
                    os.environ["GITHUB_OUTPUT"] = previous


class CommentRenderingTest(unittest.TestCase):
    def report(self):
        return {
            "trust_score": 72,
            "tier": "L1",
            "tier_met": True,
            "cert_id": "BCOS-0123abcd",
            "commit_sha": "a" * 40,
            "score_breakdown": {
                "license_compliance": 20,
                "vulnerability_scan": 25,
                "static_analysis": 12,
                "sbom_completeness": 7,
                "dependency_freshness": 3,
                "test_evidence": 5,
                "review_attestation": 0,
            },
        }

    def test_comment_contains_badge_and_breakdown(self):
        body = post_comment.render_comment(self.report(), "https://rustchain.org")
        self.assertIn(post_comment.MARKER, body)
        self.assertIn("https://img.shields.io/badge/BCOS-72%2F100-green", body)
        self.assertIn("`BCOS-0123abcd`", body)
        self.assertIn("| License compliance | 20 / 20 |", body)
        self.assertIn("| Review attestation | 0 / 10 |", body)
        self.assertIn("L1 (passed)", body)
        self.assertIn("https://rustchain.org/bcos/verify/BCOS-0123abcd", body)

    def test_comment_marks_unmet_tier(self):
        report = self.report()
        report["tier_met"] = False
        report["trust_score"] = 35
        body = post_comment.render_comment(report, "https://rustchain.org/")
        self.assertIn("L1 (not met)", body)
        self.assertIn("BCOS-35%2F100-red", body)
        self.assertNotIn("rustchain.org//bcos", body)


class EngineIntegrationTest(unittest.TestCase):
    """Runs the real bcos_engine.py against a fixture when BCOS_ENGINE_PATH is set."""

    def test_real_engine_report_is_machine_parseable(self):
        engine_path = os.environ.get("BCOS_ENGINE_PATH")
        if not engine_path:
            self.skipTest("BCOS_ENGINE_PATH is not set")
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "fixture"
            repo.mkdir()
            (repo / "LICENSE").write_text("MIT License\n", encoding="utf-8")
            (repo / "README.md").write_text("# Fixture\n", encoding="utf-8")
            (repo / "tests").mkdir()
            (repo / "tests" / "test_fixture.py").write_text(
                "# SPDX-License-Identifier: MIT\ndef test_ok():\n    assert True\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(
                ["git", "-c", "user.email=ci@example.invalid", "-c",
                 "user.name=CI", "commit", "-q", "-m", "fixture"],
                cwd=repo,
                check=True,
            )
            out = Path(tmp) / "github_output.txt"
            report_path = Path(tmp) / "bcos-report.json"
            env = dict(os.environ)
            env.update({
                "INPUT_TIER": "L1",
                "INPUT_REVIEWER": "",
                "INPUT_PATH": str(repo),
                "RUNNER_TEMP": tmp,
                "GITHUB_SHA": "",
                "GITHUB_OUTPUT": str(out),
                "BCOS_ENGINE_PATH": engine_path,
            })
            result = subprocess.run(
                [sys.executable, str(ROOT / "src" / "run_scan.py")],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
            report = json.loads((Path(tmp) / "bcos-report.json").read_text(encoding="utf-8"))
            for field in ("trust_score", "cert_id", "tier_met", "commitment",
                          "score_breakdown", "engine_version"):
                self.assertIn(field, report)
            self.assertEqual(report["schema"], "bcos-attestation/v2")
            self.assertTrue(str(report["cert_id"]).startswith("BCOS-"))
            self.assertEqual(len(report["commitment"]), 64)
            outputs = dict(
                line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines()
            )
            self.assertEqual(outputs["trust_score"], str(report["trust_score"]))
            self.assertEqual(outputs["cert_id"], report["cert_id"])
            self.assertEqual(outputs["tier_met"], "true" if report["tier_met"] else "false")
            self.assertTrue(report_path.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
