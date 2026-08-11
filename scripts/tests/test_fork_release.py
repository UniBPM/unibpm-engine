#!/usr/bin/env python3
"""Focused regression tests for fork release validation helpers."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("fork_release", ROOT / "scripts/lib/fork_release.py")
assert SPEC and SPEC.loader
FORK_RELEASE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FORK_RELEASE)


class ForkReleaseValidationTest(unittest.TestCase):

    def test_git_grep_accepts_no_matches(self) -> None:
        result = subprocess.CompletedProcess(["git", "grep"], 1, "", "")
        with mock.patch.object(FORK_RELEASE, "run_git", return_value=result):
            self.assertEqual("", FORK_RELEASE.git_grep("pattern"))

    def test_git_grep_rejects_operational_failure(self) -> None:
        result = subprocess.CompletedProcess(["git", "grep"], 2, "", "fatal: simulated failure")
        stderr = io.StringIO()
        with mock.patch.object(FORK_RELEASE, "run_git", return_value=result):
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                FORK_RELEASE.git_grep("pattern")
        self.assertIn("exit 2", stderr.getvalue())
        self.assertIn("simulated failure", stderr.getvalue())

    def test_missing_webjar_reports_propagating_edge(self) -> None:
        rows = [
            row for row in FORK_RELEASE.read_allowlist()
            if row["artifact_id"] != "camunda-webapp-webjar"
        ]
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
            FORK_RELEASE.validate_allowlist(rows)
        message = stderr.getvalue()
        self.assertIn("requires non-allowlisted fork dependency", message)
        self.assertIn("camunda-webapp-webjar:jar:-:7.24.0-unibpm.1", message)

    def test_database_inventory_contains_previous_blind_spot(self) -> None:
        inventory = FORK_RELEASE.database_resource_paths(None)
        self.assertIn(
            "spring-boot-starter/starter/src/test/resources/db/sql/insert-history-data.sql",
            inventory,
        )

    def test_database_inventory_contains_act_xml_mapping(self) -> None:
        inventory = FORK_RELEASE.database_resource_inventory(None)
        path = "engine/src/main/resources/org/camunda/bpm/engine/impl/mapping/entity/Attachment.xml"
        self.assertEqual("xml-act", inventory[path])


if __name__ == "__main__":
    unittest.main()
