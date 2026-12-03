from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
from verify_clirr import NS, copy_non_test_dependencies, create_pom, verify_report


class VerifyClirrTest(unittest.TestCase):
    def test_api_classpath_keeps_provided_dependencies_and_omits_tests(self):
        model = ET.fromstring(f'''<project xmlns="{NS['m']}">
          <dependencies>
            <dependency><artifactId>compiler-lib</artifactId></dependency>
            <dependency><artifactId>container-api</artifactId><scope>provided</scope></dependency>
            <dependency><artifactId>test-lib</artifactId><scope>test</scope></dependency>
          </dependencies>
        </project>''')
        pom = create_pom("comparison", "1")
        copy_non_test_dependencies(model, pom)
        self.assertEqual(["compiler-lib", "container-api"],
                         [node.text for node in pom.findall("m:dependencies/m:dependency/m:artifactId", NS)])

    def test_incomplete_comparison_rejects_even_a_green_maven_run_with_a_report(self):
        with tempfile.TemporaryDirectory() as work:
            report = Path(work) / "restrictive.txt"
            report.touch()
            verify_report(report, "[INFO] BUILD SUCCESS")
            verify_report(report, "[ERROR] 7012: A method was added\n[INFO] BUILD SUCCESS")
            for message in (
                "[WARNING] Impossible to find previous version",
                "[INFO] No previous version was found. Use 'comparisonArtifacts' for explicit configuration",
                "[ERROR] Unable to locate enclosing class com.example.Outer for nested class com.example.Outer$1",
            ):
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, "did not complete"):
                    verify_report(report, f"{message}\n[INFO] BUILD SUCCESS")

    def test_maven_success_without_a_clirr_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaisesRegex(ValueError, "did not complete"):
                verify_report(Path(work) / "restrictive.txt", "[INFO] BUILD SUCCESS")


if __name__ == "__main__":
    unittest.main()
