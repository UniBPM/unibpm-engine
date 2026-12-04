#!/usr/bin/env python3
"""Regression checks for the separate Boot 4 publication and dependency policy."""

import contextlib
import copy
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load("release", "scripts/lib/fork_release.py")
sboms = load("sboms", "scripts/ci/merge_release_sboms.py")
verify_sbom = load("verify_sbom", "scripts/ci/verify_release_sbom.py")
reactor_report = load("reactor_report", "scripts/lib/create_reactor_report.py")


class Boot4ReleaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roots = release.pom_roots()

    def test_public_sbom_uses_shared_and_boot4_runtime_coordinates(self):
        expected = verify_sbom.expected_runtime(public=True)
        self.assertEqual(31, len(expected))
        shared = ("com.unibpm.engine", "unibpm-engine-mybatis", release.FORK_VERSION)
        legacy = ("org.camunda.bpm", "camunda-engine-spring-6", release.FORK_VERSION)
        boot4 = ("com.unibpm.engine", "unibpm-engine-spring-7", release.FORK_VERSION)
        self.assertIn(shared, expected)
        self.assertIn(boot4, expected)
        self.assertNotIn(legacy, expected)
        self.assertNotIn(legacy, verify_sbom.expected_runtime())
        self.assertIn(("com.unibpm.engine.connect", "unibpm-engine-connect-soap-http-client", release.FORK_VERSION), expected)
        self.assertIn(("com.unibpm.engine.spin", "unibpm-engine-spin-dataformat-xml-dom-jakarta", release.FORK_VERSION), expected)

    def test_missing_spring7_is_rejected_as_propagating_dependency(self):
        rows = [r for r in release.read_allowlist() if r["artifact_id"] != "unibpm-engine-spring-7"]
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            release.validate_allowlist(rows)
        self.assertIn("requires non-allowlisted fork dependency com.unibpm.engine:unibpm-engine-spring-7", errors.getvalue())

    def test_retired_boot_version_property_is_rejected(self):
        snapshots = [
            ({}, {}),
            ({"version.spring-boot": {"4.1.3"}, "version.spring-boot4": {"4.1.3"}}, {}),
        ]
        errors = io.StringIO()
        with mock.patch.object(release, "third_party_snapshot", side_effect=snapshots), \
                mock.patch.object(release, "pom_roots", return_value=self.roots), \
                contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            release.verify_third_party(write_report=False)
        self.assertIn("version property version.spring-boot:", errors.getvalue())

    def test_unapproved_boot4_bom_is_rejected(self):
        roots = copy.deepcopy(self.roots)
        path = "bom/camunda-bom-spring-boot-4/pom.xml"
        for dep in roots[path].findall("m:dependencyManagement/m:dependencies/m:dependency", release.NS):
            if dep.findtext("m:artifactId", namespaces=release.NS) == "spring-boot-dependencies":
                dep.find("m:version", release.NS).text = "4.0.8"
        errors = io.StringIO()
        with mock.patch.object(release, "third_party_snapshot", side_effect=[({}, {}), ({"version.spring-boot4": {"4.1.3"}}, {})]), \
                mock.patch.object(release, "pom_roots", return_value=roots), \
                contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            release.verify_third_party(write_report=False)
        self.assertIn("unapproved Boot 4 dependency declarations", errors.getvalue())

    def test_removed_or_downgraded_optional_tomcat_override_is_rejected(self):
        for mutation in ("remove", "downgrade"):
            with self.subTest(mutation=mutation):
                roots = copy.deepcopy(self.roots)
                path = "bom/camunda-bom-spring-boot-4/pom.xml"
                deps = roots[path].find("m:dependencyManagement/m:dependencies", release.NS)
                dep = next(d for d in deps if d.findtext("m:artifactId", namespaces=release.NS) == "tomcat-jdbc")
                if mutation == "remove":
                    deps.remove(dep)
                else:
                    dep.find("m:version", release.NS).text = "11.0.24"
                errors = io.StringIO()
                with mock.patch.object(release, "third_party_snapshot", side_effect=[({}, {}), ({"version.spring-boot4": {"4.1.3"}}, {})]), \
                        mock.patch.object(release, "pom_roots", return_value=roots), \
                        contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                    release.verify_third_party(write_report=False)
                self.assertIn("unapproved Boot 4 dependency declarations", errors.getvalue())

    def test_public_platform_bom_http_pins_cannot_be_removed_or_downgraded(self):
        for artifact, previous in (("httpclient5", "5.5.2"), ("httpcore5", "5.3.6"),
                                   ("httpcore5-h2", "5.3.6")):
            for mutation in ("remove", "downgrade"):
                with self.subTest(artifact=artifact, mutation=mutation):
                    roots = copy.deepcopy(self.roots)
                    deps = roots["bom/camunda-bom-spring-boot-4/pom.xml"].find(
                        "m:dependencyManagement/m:dependencies", release.NS)
                    dep = next(d for d in deps if d.findtext("m:artifactId", namespaces=release.NS) == artifact)
                    if mutation == "remove":
                        deps.remove(dep)
                    else:
                        dep.find("m:version", release.NS).text = previous
                    errors = io.StringIO()
                    with mock.patch.object(release, "third_party_snapshot", side_effect=[({}, {}), ({"version.spring-boot4": {"4.1.3"}}, {})]), \
                            mock.patch.object(release, "pom_roots", return_value=roots), \
                            contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                        release.verify_third_party(write_report=False)
                    self.assertIn("unapproved Boot 4 dependency declarations", errors.getvalue())

    def test_public_platform_bom_cannot_be_omitted_from_publication(self):
        rows = [r for r in release.read_allowlist() if r["artifact_id"] != "unibpm-engine-bom-spring-boot-4"]
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            release.validate_allowlist(rows)
        self.assertIn("unibpm-engine-bom-spring-boot-4", errors.getvalue())

    def test_application_parent_rejects_inherited_dependency_downgrades(self):
        for xpath, value in (("m:parent/m:version", "4.0.7"),
                             ("m:properties/m:tomcat.version", "11.0.26"),
                             ("m:properties/m:httpclient5.version", "5.5.2"),
                             ("m:properties/m:httpcore5.version", "5.3.6")):
            with self.subTest(xpath=xpath):
                roots = copy.deepcopy(self.roots)
                path = "bom/camunda-spring-boot-4-parent/pom.xml"
                roots[path].find(xpath, release.NS).text = value
                errors = io.StringIO()
                with mock.patch.object(release, "third_party_snapshot", side_effect=[({}, {}), ({"version.spring-boot4": {"4.1.3"}}, {})]), \
                        mock.patch.object(release, "pom_roots", return_value=roots), \
                        contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                    release.verify_third_party(write_report=False)
                self.assertIn("unapproved Boot 4 dependency declarations", errors.getvalue())

    def test_third_party_check_rejects_unreviewed_tomcat_override(self):
        baseline = release.pom_roots(release.BASE_REF)
        roots = copy.deepcopy(self.roots)
        deps = roots["parent/pom.xml"].find("m:dependencyManagement/m:dependencies", release.NS)
        ns = "{" + release.NS["m"] + "}"
        dep = release.ET.SubElement(deps, f"{ns}dependency")
        for name, value in (("groupId", "org.apache.tomcat.embed"),
                            ("artifactId", "tomcat-embed-core"), ("version", "11.0.26")):
            release.ET.SubElement(dep, f"{ns}{name}").text = value
        errors = io.StringIO()
        with mock.patch.object(release, "pom_roots", side_effect=lambda ref=None: baseline if ref else roots), \
                contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            release.verify_third_party(write_report=False)
        self.assertIn("tomcat-embed-core", errors.getvalue())

    def test_consumer_tomcat_matches_boot4_and_ignores_omitted(self):
        tree = "\n".join(f"+- org.apache.tomcat.embed:tomcat-embed-{a}:jar:11.0.29:compile"
                         for a in ("core", "el", "websocket"))
        tree += "\n+- (org.apache.tomcat.embed:tomcat-embed-core:jar:11.0.24:compile - omitted for conflict with 11.0.29)"
        release.verify_consumer_tomcat(tree)

    def test_consumer_tomcat_downgrade_or_mixed_optional_module_is_rejected(self):
        tree = "\n".join(f"+- org.apache.tomcat.embed:tomcat-embed-{a}:jar:11.0.29:compile"
                         for a in ("core", "el", "websocket"))
        for version in ("11.0.26", "11.0.25"):
            for group, artifact in (("org.apache.tomcat.embed", "tomcat-embed-core"),
                                    ("org.apache.tomcat", "tomcat-jdbc"),
                                    ("org.apache.tomcat.embed", "tomcat-embed-jasper"),
                                    ("org.apache.tomcat", "tomcat-juli")):
                with self.subTest(artifact=artifact, version=version), \
                        self.assertRaisesRegex(ValueError, "unexpected Boot 4 Tomcat"):
                    release.verify_consumer_tomcat(tree + f"\n+- {group}:{artifact}:jar:{version}:runtime")

    def test_consumer_tomcat_missing_server_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            release.verify_consumer_tomcat("")

    def test_keycloak_http_versions_reject_consumer_bom_downgrades(self):
        tree = ("org.apache.httpcomponents.client5:httpclient5:jar:5.6.5:compile\n"
                "org.apache.httpcomponents.core5:httpcore5:jar:5.4.4:compile\n"
                "org.apache.httpcomponents.core5:httpcore5-h2:jar:5.4.4:compile")
        release.verify_keycloak_http_components(tree)
        release.verify_keycloak_http_components(tree +
            "\n(org.apache.httpcomponents.client5:httpclient5:jar:5.5.2:compile - omitted for conflict)")
        for current, previous in (("5.6.5", "5.6.4"), ("5.4.4", "5.4.3"),
                                  ("5.6.5", "5.5.2"), ("5.4.4", "5.3.6")):
            with self.subTest(version=previous), self.assertRaisesRegex(ValueError, "unexpected Keycloak HTTP"):
                release.verify_keycloak_http_components(tree.replace(current, previous))
        with self.assertRaisesRegex(ValueError, "missing"):
            release.verify_keycloak_http_components("")

    def test_reactor_report_does_not_double_count_surefire_3_class_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ci").mkdir()
            (root / "ci/maven-verify-roots.txt").write_text(":example\n")
            (root / "build/reports").mkdir(parents=True)
            log = root / "maven.log"
            log.write_text(
                "[INFO] Tests run: 2, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 1 s - in LegacyTest\n"
                "[INFO] Tests run: 3, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 1 s -- in ModernTest\n"
                "[INFO] Tests run: 5, Failures: 0, Errors: 0, Skipped: 0\n"
            )
            arguments = ["report", "--log", str(log), "--exit-code", "0",
                         "--duration-seconds", "2", "--started-at", "start", "--finished-at", "end"]
            with mock.patch.object(reactor_report, "ROOT", root), mock.patch.object(sys, "argv", arguments):
                reactor_report.main()
            report = (root / "build/reports/verification-reactor.txt").read_text()
            self.assertIn("Aggregated tests run: 5\n", report)
            self.assertIn("Module-level test result lines (1):", report)


class ReleaseSbomMergeTest(unittest.TestCase):
    def document(self, name, version):
        root = {"bom-ref": name, "type": "application", "name": name, "version": "1"}
        component = {"bom-ref": "spring-" + version, "type": "library", "name": "spring-core", "version": version}
        return {"bomFormat": "CycloneDX", "specVersion": "1.6", "metadata": {"component": root},
                "components": [component], "dependencies": [{"ref": name, "dependsOn": [component["bom-ref"]]}]}

    def test_preserves_consumer_framework_version(self):
        merged = sboms.merge([self.document("boot4", "7.0.11")])
        versions = {c["version"] for c in merged["components"] if c["name"] == "spring-core"}
        self.assertEqual({"7.0.11"}, versions)

    def test_conflicting_component_ref_is_rejected(self):
        first = self.document("bom", "7.0.11")
        second = self.document("parent", "7.0.11")
        second["components"][0]["version"] = "7.0.10"
        with self.assertRaisesRegex(ValueError, "conflicting"):
            sboms.merge([first, second])

    def test_dangling_dependency_is_rejected(self):
        doc = self.document("boot4", "7.0.11")
        doc["dependencies"][0]["dependsOn"].append("missing")
        with self.assertRaisesRegex(ValueError, "dangling"):
            sboms.merge([doc])


if __name__ == "__main__":
    unittest.main()
