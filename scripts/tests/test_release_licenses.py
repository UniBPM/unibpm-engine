#!/usr/bin/env python3
"""Unit tests for supported-runtime SBOM license compliance."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "verify_release_licenses", ROOT / "scripts/ci/verify_release_licenses.py"
)
assert SPEC and SPEC.loader
LICENSES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LICENSES)


def document(*labels: str) -> dict[str, object]:
    return {
        "components": [
            {
                "bom-ref": f"component-{index}",
                "licenses": [{"license": {"name": label}}],
            }
            for index, label in enumerate(labels)
        ]
    }


class ReleaseLicenseComplianceTest(unittest.TestCase):
    def test_exact_approved_set_passes(self) -> None:
        count, observed = LICENSES.verify(document("Apache-2.0", "MIT"), {"MIT", "Apache-2.0"})
        self.assertEqual(2, count)
        self.assertEqual({"Apache-2.0", "MIT"}, observed)

    def test_missing_license_fails(self) -> None:
        with self.assertRaisesRegex(LICENSES.LicenseComplianceError, "no license metadata"):
            LICENSES.verify({"components": [{"bom-ref": "missing"}]}, {"MIT"})

    def test_unapproved_license_fails(self) -> None:
        with self.assertRaisesRegex(LICENSES.LicenseComplianceError, "unapproved"):
            LICENSES.verify(document("MIT", "Unknown"), {"MIT"})

    def test_prohibited_license_fails_even_if_approved(self) -> None:
        with self.assertRaisesRegex(LICENSES.LicenseComplianceError, "prohibited"):
            LICENSES.verify(document("AGPL-3.0"), {"AGPL-3.0"})

    def test_stale_approved_label_fails(self) -> None:
        with self.assertRaisesRegex(LICENSES.LicenseComplianceError, "stale_approved"):
            LICENSES.verify(document("MIT"), {"MIT", "Apache-2.0"})


if __name__ == "__main__":
    unittest.main()
