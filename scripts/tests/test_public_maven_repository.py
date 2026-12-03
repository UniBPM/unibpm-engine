from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile


staging = runpy.run_path(str(Path(__file__).resolve().parents[1] / "prepare-public-maven-repository.py"))
tag = staging["tag"]


class PublicMavenRepositoryTest(unittest.TestCase):
    def test_mybatis_attachments_require_both_embedded_source_packages_and_keep_notices(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            runtime = root / "mybatis/target/mapper.jar"
            docs = runtime.parent / "public-docs"
            docs.mkdir(parents=True)

            def write_jar(path, entries):
                with ZipFile(path, "w") as archive:
                    for name, content in entries.items():
                        archive.writestr(name, content)

            notices = {
                "META-INF/LICENSE": "synthetic license",
                "META-INF/NOTICE": "synthetic notice",
                "META-INF/UNIBPM-MYBATIS-NOTICE": "synthetic backport attribution",
            }
            write_jar(runtime, notices)
            write_jar(docs / "mapper-sources.jar", {"org/apache/ibatis/Mapper.java": "synthetic"})
            write_jar(docs / "mapper-javadoc.jar", {"index.html": "synthetic"})
            donor = docs / "embedded-library-sources.jar"
            ognl = "org/apache/ibatis/ognl/Example.java"
            javassist = "org/apache/ibatis/javassist/Example.java"
            write_jar(donor, {ognl: "synthetic"})
            stem = root / "candidate"
            row = {
                "artifact_id": "unibpm-engine-mybatis", "group_id": "com.unibpm.engine",
                "expected_output": str(runtime.relative_to(root)),
            }
            args = (stem, row, ("com.unibpm.engine", "unibpm-engine-mybatis"), b"<project/>",
                    ET.Element(tag("project")), "https://github.com/example/engine")
            stage = staging["stage_attachments"]
            with patch.dict(stage.__globals__, {"ROOT": root}):
                with self.assertRaisesRegex(ValueError, "missing Java sources under .*javassist"):
                    stage(*args)
                write_jar(donor, {ognl: "synthetic", javassist: "synthetic"})
                stage(*args)
            with ZipFile(root / "candidate-sources.jar") as archive:
                self.assertIn(ognl, archive.namelist())
                self.assertIn(javassist, archive.namelist())
            for name in ("candidate-sources.jar", "candidate-javadoc.jar"):
                with ZipFile(root / name) as archive:
                    self.assertEqual(notices, {key: archive.read(key).decode() for key in notices})

    def test_public_names_use_the_product_prefix(self):
        allowlist = staging["read_allowlist"]()
        mapping = staging["read_coordinate_map"](allowlist)
        self.assertEqual("unibpm-engine", mapping["com.unibpm.engine", "unibpm-engine"]["target_artifact_id"])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "ci/public-maven-coordinate-map.txt"
            path.parent.mkdir()
            original = staging["ROOT"] / path.relative_to(root)
            path.write_text(original.read_text().replace(
                "|-|com.unibpm.engine|unibpm-engine-bom|-|shared",
                "|-|com.unibpm.engine|unibpm-bom|-|shared",
            ))
            with patch.dict(staging["read_coordinate_map"].__globals__, {"ROOT": root}):
                with self.assertRaisesRegex(ValueError, "invalid public coordinate"):
                    staging["read_coordinate_map"](allowlist)

    def test_public_boot4_parent_imports_the_reactor_bom_coordinate(self):
        rows = staging["read_allowlist"]()
        mapping = staging["read_coordinate_map"](rows)
        owned = staging["internal_coordinates"](staging["pom_roots"]())
        coordinate = ("com.unibpm.engine", "unibpm-engine-spring-boot-4-parent")
        row = next(row for row in rows if (row["group_id"], row["artifact_id"]) == coordinate)
        model = ET.Element(tag("project"))
        licenses = ET.SubElement(model, tag("licenses"))
        ET.SubElement(ET.SubElement(licenses, tag("license")), tag("name")).text = "Apache License 2.0"
        version = staging["FORK_VERSION"]
        pom = ET.fromstring(staging["make_pom"](
            row, coordinate, model, mapping, owned, "https://github.com/example/engine", version,
        ))

        self.assertEqual(coordinate, staging["coordinate"](pom))
        self.assertEqual(("org.springframework.boot", "spring-boot-starter-parent"),
                         staging["coordinate"](pom.find(tag("parent"))))
        dependency = pom.find(f"{tag('dependencyManagement')}/{tag('dependencies')}/{tag('dependency')}")
        self.assertEqual(("com.unibpm.engine", "unibpm-engine-bom-spring-boot-4"),
                         staging["coordinate"](dependency))
        self.assertEqual(version, dependency.findtext(tag("version")))

    def test_classified_dependency_becomes_primary_jar(self):
        source = ET.Element(tag("dependencies"))
        dependency = ET.SubElement(source, tag("dependency"))
        group = "com.unibpm.engine.webapp"
        artifact = "unibpm-engine-webapp-jakarta-classes"
        for name, value in {"groupId": group, "artifactId": artifact, "classifier": "classes"}.items():
            ET.SubElement(dependency, tag(name)).text = value
        spin = ("org.camunda.spin", "camunda-spin-core")
        exclusion = ET.SubElement(ET.SubElement(dependency, tag("exclusions")), tag("exclusion"))
        ET.SubElement(exclusion, tag("groupId")).text = spin[0]
        ET.SubElement(exclusion, tag("artifactId")).text = spin[1]
        output = ET.Element(tag("dependencies"))
        mapping = {
            (group, artifact): {
                "source_classifier": "classes",
                "target_group_id": "com.unibpm.engine.webapp",
                "target_artifact_id": "unibpm-engine-webapp-jakarta-classes",
            },
            spin: {"target_group_id": "com.unibpm.engine.spin", "target_artifact_id": "unibpm-engine-spin-core"},
        }

        staging["write_dependencies"](source, output, mapping, set(mapping))

        self.assertEqual("com.unibpm.engine.webapp", output[0].findtext(tag("groupId")))
        self.assertEqual("unibpm-engine-webapp-jakarta-classes", output[0].findtext(tag("artifactId")))
        self.assertIsNone(output[0].find(tag("classifier")))
        self.assertEqual("classes", source[0].findtext(tag("classifier")))
        exclusions = output[0].findall(f"{tag('exclusions')}/{tag('exclusion')}")
        self.assertEqual([spin, ("com.unibpm.engine.spin", "unibpm-engine-spin-core")],
                         [staging["coordinate"](entry) for entry in exclusions])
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
        mapping = {engine: {
            "source_classifier": "-", "target_group_id": "com.unibpm.engine", "target_artifact_id": "unibpm-engine",
        }}
        public_coordinate = ("com.unibpm.engine.extension", "unibpm-engine-keycloak-spring-7")
        url = "https://scm.reunico.com/reunico/unibpm-engine"
        version = staging["FORK_VERSION"]
        data = staging["make_pom"]({"kind": "runtime", "publication_reason": "Keycloak"}, public_coordinate,
                                   model, mapping, {boot3, engine}, url, version)
        result = ET.fromstring(data)
        self.assertEqual(public_coordinate, staging["coordinate"](result))
        self.assertEqual(url, result.findtext(tag("url")))
        scm = result.find(tag("scm"))
        self.assertEqual(url, scm.findtext(tag("url")))
        self.assertEqual(f"scm:git:{url}.git", scm.findtext(tag("connection")))
        self.assertEqual(f"scm:git:{url}.git", scm.findtext(tag("developerConnection")))
        self.assertEqual(version, scm.findtext(tag("tag")))
        self.assertIsNotNone(result.find(f"{tag('developers')}/{tag('developer')}"))
        self.assertNotIn(b"camunda-engine-spring-6", data)
        dependencies = result.findall(f".//{tag('dependency')}")
        self.assertEqual([("com.unibpm.engine", "unibpm-engine")],
                         [staging["coordinate"](entry) for entry in dependencies])

    def test_staging_replaces_only_own_maven_metadata(self):
        row = {"group_id": "org.camunda.bpm.model", "artifact_id": "camunda-bpmn-model"}
        public_coordinate = ("com.unibpm.engine.model", "unibpm-engine-bpmn-model")
        version = staging["FORK_VERSION"]
        old = "META-INF/maven/org.camunda.bpm.model/camunda-bpmn-model/"
        new = "META-INF/maven/com.unibpm.engine.model/unibpm-engine-bpmn-model/"
        third_party = "META-INF/maven/ognl/ognl/pom.properties"
        bytecode = "org/camunda/bpm/model/bpmn/Bpmn.class"
        raw_pom = (
            f'<project xmlns="{staging["MAVEN_NS"]}"><groupId>org.camunda.bpm.model</groupId>'
            f"<artifactId>camunda-bpmn-model</artifactId><version>{version}</version></project>"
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
            staging["stage_jar"](source, output, row, public_coordinate, b"new POM")
            with ZipFile(output) as archive:
                self.assertEqual(b"class bytes", archive.read(bytecode))
                self.assertEqual(b"version=3.4.2", archive.read(third_party))
                self.assertEqual(b"new POM", archive.read(new + "pom.xml"))
                self.assertIn(b"groupId=com.unibpm.engine.model", archive.read(new + "pom.properties"))
                self.assertFalse(any(name.startswith(old) for name in archive.namelist()))
            with ZipFile(source, "a") as archive:
                archive.writestr("META-INF/TEST.SF", b"signature")
            with self.assertRaisesRegex(ValueError, "signed JAR"):
                staging["stage_jar"](source, output, row, public_coordinate, b"new POM")

    def test_staging_updates_metadata_when_reactor_and_public_coordinates_match(self):
        group, artifact = "com.unibpm.engine", "unibpm-engine"
        version = staging["FORK_VERSION"]
        row = {"group_id": group, "artifact_id": artifact}
        prefix = f"META-INF/maven/{group}/{artifact}/"
        raw_pom = (
            f'<project xmlns="{staging["MAVEN_NS"]}"><groupId>{group}</groupId>'
            f"<artifactId>{artifact}</artifactId><version>{version}</version></project>"
        )
        third_party = "META-INF/maven/org.mybatis/mybatis/pom.properties"
        bytecode = "org/camunda/bpm/engine/ProcessEngine.class"
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "reactor.jar"
            output = Path(folder) / "public.jar"
            with ZipFile(source, "w") as archive:
                archive.writestr(prefix, b"")
                archive.writestr(prefix + "pom.xml", raw_pom)
                archive.writestr(prefix + "pom.properties", b"reactor metadata")
                archive.writestr(third_party, b"third-party metadata")
                archive.writestr(bytecode, b"class bytes")
            staging["stage_jar"](source, output, row, (group, artifact), b"public POM")
            with ZipFile(output) as archive:
                self.assertEqual(1, archive.namelist().count(prefix + "pom.xml"))
                self.assertEqual(b"public POM", archive.read(prefix + "pom.xml"))
                self.assertEqual(f"artifactId={artifact}\ngroupId={group}\nversion={version}\n".encode(),
                                 archive.read(prefix + "pom.properties"))
                self.assertEqual(b"third-party metadata", archive.read(third_party))
                self.assertEqual(b"class bytes", archive.read(bytecode))


if __name__ == "__main__":
    unittest.main()
