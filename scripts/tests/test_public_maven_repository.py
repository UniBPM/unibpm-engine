from pathlib import Path
import runpy
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile


staging = runpy.run_path(str(Path(__file__).resolve().parents[1] / "prepare-public-maven-repository.py"))
tag = staging["tag"]


class PublicMavenRepositoryTest(unittest.TestCase):
    def test_classified_dependency_becomes_primary_jar(self):
        source = ET.Element(tag("dependencies"))
        dependency = ET.SubElement(source, tag("dependency"))
        group = "org.camunda.bpm.webapp"
        artifact = "camunda-webapp-jakarta"
        for name, value in {"groupId": group, "artifactId": artifact, "classifier": "classes"}.items():
            ET.SubElement(dependency, tag(name)).text = value
        output = ET.Element(tag("dependencies"))
        mapping = {(group, artifact): {
            "source_classifier": "classes", "target_artifact_id": "unibpm-webapp-jakarta-classes"
        }}

        staging["write_dependencies"](source, output, mapping, set(mapping))

        self.assertEqual("com.reunico.unibpm", output[0].findtext(tag("groupId")))
        self.assertEqual("unibpm-webapp-jakarta-classes", output[0].findtext(tag("artifactId")))
        self.assertIsNone(output[0].find(tag("classifier")))
        self.assertEqual("classes", source[0].findtext(tag("classifier")))
        with self.assertRaisesRegex(ValueError, "outside the public Maven artifacts"):
            staging["write_dependencies"](source, output, {}, set(mapping))

    def test_public_pom_filters_boot3_management_and_contains_scm(self):
        model = ET.Element(tag("project"))
        licenses = ET.SubElement(model, tag("licenses"))
        ET.SubElement(ET.SubElement(licenses, tag("license")), tag("name")).text = "Apache License 2.0"
        management = ET.SubElement(model, tag("dependencyManagement"))
        dependencies = ET.SubElement(management, tag("dependencies"))
        boot3 = ("org.camunda.bpm", "camunda-engine-spring-6")
        engine = ("org.camunda.bpm", "camunda-engine")
        for group, artifact in (boot3, engine):
            dep = ET.SubElement(dependencies, tag("dependency"))
            ET.SubElement(dep, tag("groupId")).text = group
            ET.SubElement(dep, tag("artifactId")).text = artifact
        mapping = {engine: {"source_classifier": "-", "target_artifact_id": "unibpm-engine"}}
        url = "https://github.com/reunico/unibpm-engine"
        data = staging["make_pom"]({"kind": "runtime", "publication_reason": "Engine"}, "unibpm-engine",
                                   model, mapping, {boot3, engine}, url)
        result = ET.fromstring(data)
        self.assertEqual(url, result.findtext(tag("url")))
        self.assertEqual(url, result.findtext(f"{tag('scm')}/{tag('url')}"))
        self.assertIsNotNone(result.find(f"{tag('developers')}/{tag('developer')}"))
        self.assertNotIn(b"camunda-engine-spring-6", data)
        self.assertEqual(1, len(result.findall(f".//{tag('dependency')}")))

    def test_staging_replaces_only_own_maven_metadata(self):
        row = {"group_id": "org.camunda.bpm", "artifact_id": "camunda-engine"}
        version = staging["FORK_VERSION"]
        old = "META-INF/maven/org.camunda.bpm/camunda-engine/"
        new = "META-INF/maven/com.reunico.unibpm/unibpm-engine/"
        third_party = "META-INF/maven/ognl/ognl/pom.properties"
        bytecode = "org/camunda/bpm/engine/ProcessEngine.class"
        raw_pom = (
            f'<project xmlns="{staging["MAVEN_NS"]}"><groupId>org.camunda.bpm</groupId>'
            f"<artifactId>camunda-engine</artifactId><version>{version}</version></project>"
        )
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "old.jar"
            output = Path(folder) / "new.jar"
            with ZipFile(source, "w") as archive:
                archive.writestr(old, b"")
                archive.writestr(old + "pom.xml", raw_pom)
                archive.writestr(old + "pom.properties", b"old metadata")
                archive.writestr(third_party, b"version=3.4.2")
                archive.writestr(bytecode, b"class bytes")
            staging["stage_jar"](source, output, row, "unibpm-engine", b"new POM")
            with ZipFile(output) as archive:
                self.assertEqual(b"class bytes", archive.read(bytecode))
                self.assertEqual(b"version=3.4.2", archive.read(third_party))
                self.assertEqual(b"new POM", archive.read(new + "pom.xml"))
                self.assertIn(b"groupId=com.reunico.unibpm", archive.read(new + "pom.properties"))
                self.assertFalse(any(name.startswith(old) for name in archive.namelist()))
            with ZipFile(source, "a") as archive:
                archive.writestr("META-INF/TEST.SF", b"signature")
            with self.assertRaisesRegex(ValueError, "signed JAR"):
                staging["stage_jar"](source, output, row, "unibpm-engine", b"new POM")


if __name__ == "__main__":
    unittest.main()
