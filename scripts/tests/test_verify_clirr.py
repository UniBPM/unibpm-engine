from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
from verify_clirr import (
    BASE_VERSION,
    CONTROL_METHOD,
    COPY_ARTIFACT,
    EFFECTIVE_POM,
    EXTERNAL_TASK_QUERY,
    LOCAL_GROUP,
    NS,
    compare,
    copy_non_test_dependencies,
    create_pom,
    verify_removal_report,
    verify_report,
)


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

    def test_comparison_keeps_provided_web_apis_without_the_legacy_xalan_implementation(self):
        model = ET.fromstring(f'''<project xmlns="{NS['m']}">
          <dependencies>
            <dependency>
              <groupId>org.jboss.spec</groupId><artifactId>jboss-javaee-web-6.0</artifactId>
              <version>3.0.2.Final</version><type>pom</type><scope>provided</scope>
              <exclusions>
                <exclusion><groupId>org.example</groupId><artifactId>existing</artifactId></exclusion>
              </exclusions>
            </dependency>
          </dependencies>
        </project>''')
        pom = create_pom("comparison", BASE_VERSION)
        copy_non_test_dependencies(model, pom)
        dependency = pom.find("m:dependencies/m:dependency", NS)
        self.assertEqual("jboss-javaee-web-6.0", dependency.findtext("m:artifactId", namespaces=NS))
        self.assertEqual("provided", dependency.findtext("m:scope", namespaces=NS))
        exclusions = dependency.findall("m:exclusions/m:exclusion", NS)
        self.assertEqual(
            [("org.example", "existing"), ("xalan", "xalan")],
            [(node.findtext("m:groupId", namespaces=NS), node.findtext("m:artifactId", namespaces=NS))
             for node in exclusions],
        )
        self.assertEqual(1, len(model.findall("m:dependencies/m:dependency/m:exclusions/m:exclusion", NS)))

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

    def test_compare_overrides_inherited_baseline_in_artifacts_and_plugin(self):
        baseline = f"org.camunda.bpm.model:camunda-bpmn-model:{BASE_VERSION}"
        model = ET.fromstring(f'''<project xmlns="{NS['m']}">
          <build><plugins><plugin>
            <groupId>org.codehaus.mojo</groupId><artifactId>clirr-maven-plugin</artifactId><version>2.8</version>
            <configuration><comparisonArtifacts><comparisonArtifact>
              <groupId>org.camunda.bpm.model</groupId><artifactId>camunda-bpmn-model</artifactId>
              <version>7.23.0</version>
            </comparisonArtifact></comparisonArtifacts></configuration>
            <executions>
              <execution><id>all</id><configuration/></execution>
              <execution><id>restrictive</id><configuration/></execution>
            </executions>
          </plugin></plugins></build>
        </project>''')
        row = dict(group_id="com.example", artifact_id="engine-model", version="7.25.3", module_path="model-api/bpmn-model")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            work, reports, cache = root / "work", root / "reports", root / "cache"
            jar = root / "repo/com/example/engine-model/7.25.3/engine-model-7.25.3.jar"
            jar.parent.mkdir(parents=True)
            with ZipFile(jar, "w") as archive:
                archive.writestr("Example.class", b"fixture")

            def fake_maven(maven, pom, log, goal, *args):
                if goal == COPY_ARTIFACT:
                    self.assertIn(f"-Dartifact={baseline}:jar", args)
                    (work / f"camunda-bpmn-model-{BASE_VERSION}.jar").write_bytes(b"baseline JAR")
                elif goal == EFFECTIVE_POM:
                    self.assertIn(f"-Dartifact={baseline}", args)
                    (work / "effective-baseline.xml").write_text(f'''<project xmlns="{NS['m']}">
                      <groupId>org.camunda.bpm.model</groupId><artifactId>camunda-bpmn-model</artifactId>
                      <version>{BASE_VERSION}</version>
                    </project>''', encoding="utf-8")
                else:
                    plugin = ET.parse(pom).find("m:build/m:plugins/m:plugin", NS)
                    artifact = plugin.find("m:configuration/m:comparisonArtifacts/m:comparisonArtifact", NS)
                    self.assertEqual(LOCAL_GROUP, artifact.findtext("m:groupId", namespaces=NS))
                    self.assertEqual(BASE_VERSION, artifact.findtext("m:version", namespaces=NS))
                    (reports / f"{goal.rsplit('@', 1)[1]}.txt").touch()
                return "[INFO] BUILD SUCCESS"

            with patch("verify_clirr.run_maven", side_effect=fake_maven):
                compare(row, model, [], root / "repo", cache, work, reports, root / "bootstrap.xml")

            alias = cache.joinpath(*LOCAL_GROUP.split("."), "baseline-camunda-bpmn-model", BASE_VERSION)
            self.assertEqual(b"baseline JAR", (alias / f"baseline-camunda-bpmn-model-{BASE_VERSION}.jar").read_bytes())
            self.assertIn(baseline, (reports / "artifacts.txt").read_text(encoding="utf-8"))

    def test_negative_control_requires_the_specific_removed_method(self):
        with tempfile.TemporaryDirectory() as temporary:
            report = Path(temporary) / "negative-control.txt"
            for result in ("", f"ERROR: 7002: {EXTERNAL_TASK_QUERY}: anotherMethod()",
                           f"ERROR: 7012: {EXTERNAL_TASK_QUERY}: {CONTROL_METHOD}()"):
                with self.subTest(result=result), self.assertRaisesRegex(ValueError, "did not detect removal"):
                    report.write_text(result, encoding="utf-8")
                    verify_removal_report(report, "[INFO] BUILD FAILURE")
            report.write_text(
                f"ERROR: 7002: {EXTERNAL_TASK_QUERY}: Method 'public {EXTERNAL_TASK_QUERY} "
                f"{CONTROL_METHOD}()' has been removed\n", encoding="utf-8",
            )
            verify_removal_report(report, "[INFO] BUILD FAILURE")


if __name__ == "__main__":
    unittest.main()
