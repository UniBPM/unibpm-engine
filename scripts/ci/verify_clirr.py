#!/usr/bin/env python3
"""Compare built UniBPM JARs with the Camunda API baseline."""

import argparse
from copy import deepcopy
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from publication_input_bundle import sha256

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from fork_release import BASE_VERSION, NS, ROOT, child_text, pom_identity, read_allowlist


MODULES = (
    "model-api/bpmn-model",
    "model-api/cmmn-model",
    "model-api/dmn-model",
    "engine-dmn/engine",
    "engine",
)
MOJO = "org.codehaus.mojo:clirr-maven-plugin"
EFFECTIVE_POM = "org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom"
COPY_ARTIFACT = "org.apache.maven.plugins:maven-dependency-plugin:3.9.0:copy"
LOCAL_GROUP = "org.unibpm.verification.clirr"
EXTERNAL_TASK_QUERY = "org.camunda.bpm.engine.externaltask.ExternalTaskQuery"
CONTROL_METHOD = "matchVariableNamesIgnoreCase"
INCOMPLETE_COMPARISON = (
    "Impossible to find previous version",
    "No previous version was found",
    "Unable to locate enclosing class",
)
ET.register_namespace("", NS["m"])


def tag(name: str) -> str:
    return f"{{{NS['m']}}}{name}"


def set_value(parent: ET.Element, name: str, value: str | Path) -> None:
    node = parent.find(tag(name))
    if node is None:
        node = ET.SubElement(parent, tag(name))
    node.text = str(value)


def write_pom(pom: ET.Element, output: Path) -> None:
    ET.indent(pom, space="  ")
    ET.ElementTree(pom).write(output, encoding="UTF-8", xml_declaration=True)


def create_pom(artifact: str, version: str) -> ET.Element:
    pom = ET.Element(tag("project"))
    for key, value in (("modelVersion", "4.0.0"), ("groupId", LOCAL_GROUP),
                       ("artifactId", artifact), ("version", version)):
        set_value(pom, key, value)
    return pom


def copy_non_test_dependencies(model: ET.Element, pom: ET.Element) -> None:
    dependencies = ET.SubElement(pom, tag("dependencies"))
    for dependency in model.findall("m:dependencies/m:dependency", NS):
        if child_text(dependency, "scope") != "test":
            dependencies.append(deepcopy(dependency))

    web_spec = dependencies.find(
        "m:dependency[m:groupId='org.jboss.spec'][m:artifactId='jboss-javaee-web-6.0'][m:scope='provided']",
        NS,
    )
    if web_spec is None:
        return
    # Xalan implements XML transformations for the legacy JSTL runtime.
    # Clirr resolves the provided Web APIs to compare Java signatures.
    exclusions = web_spec.find(tag("exclusions"))
    if exclusions is None:
        exclusions = ET.SubElement(web_spec, tag("exclusions"))
    if exclusions.find("m:exclusion[m:groupId='xalan'][m:artifactId='xalan']", NS) is None:
        exclusion = ET.SubElement(exclusions, tag("exclusion"))
        set_value(exclusion, "groupId", "xalan")
        set_value(exclusion, "artifactId", "xalan")


def run_maven(maven: list[str], pom: Path, log: Path, *args: str, expect_failure: bool = False) -> str:
    with log.open("w", encoding="utf-8") as output:
        result = subprocess.run([*maven, "-f", str(pom), *args], cwd=ROOT, stdout=output, stderr=subprocess.STDOUT)
    messages = log.read_text(encoding="utf-8", errors="replace")
    if bool(result.returncode) != expect_failure:
        outcome = "unexpectedly passed" if expect_failure else "failed"
        raise ValueError(f"Maven {outcome} in {log.name}\n" + "\n".join(messages.splitlines()[-25:]))
    return messages


def verify_report(report: Path, messages: str) -> None:
    if any(marker in messages for marker in INCOMPLETE_COMPARISON) or not report.is_file():
        raise ValueError(f"Clirr did not complete the comparison for {report.parent.name}/{report.stem}")


def compile_removal_control(jar: Path, work: Path) -> None:
    source = ROOT / "engine/src/main/java" / Path(*EXTERNAL_TASK_QUERY.split(".")).with_suffix(".java")
    declaration = f"  ExternalTaskQuery {CONTROL_METHOD}();\n"
    original = source.read_text(encoding="utf-8")
    if original.count(declaration) != 1:
        raise ValueError(f"Clirr control declaration {CONTROL_METHOD}() must occur exactly once")
    fixture = work / source.name
    fixture.write_text(original.replace(declaration, ""), encoding="utf-8")
    javac = str(Path(os.environ["JAVA_HOME"]) / "bin/javac") if os.environ.get("JAVA_HOME") else "javac"
    subprocess.run([javac, "-proc:none", "-cp", str(jar), "-d", str(work / "classes"), str(fixture)],
                   cwd=ROOT, check=True)


def verify_removal_report(report: Path, messages: str) -> None:
    verify_report(report, messages)
    if not any(line.startswith(f"ERROR: 7002: {EXTERNAL_TASK_QUERY}:") and f" {CONTROL_METHOD}()" in line
               for line in report.read_text(encoding="utf-8").splitlines()):
        raise ValueError(f"Clirr control did not detect removal of {EXTERNAL_TASK_QUERY}.{CONTROL_METHOD}()")


def extract_classes(jar: Path, destination: Path) -> None:
    with ZipFile(jar) as archive:
        classes = [entry for entry in archive.namelist() if entry.endswith(".class")]
        if not classes:
            raise ValueError(f"candidate JAR has no classes: {jar.name}")
        archive.extractall(destination, classes)


def compare(
    row: dict[str, str], model: ET.Element, maven: list[str], repository: Path, cache: Path,
    work: Path, reports: Path, bootstrap: Path,
) -> None:
    group, artifact, version = (row[key] for key in ("group_id", "artifact_id", "version"))
    staged = repository.joinpath(*group.split("."), artifact, version, f"{artifact}-{version}")
    reports.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True)
    for mode in ("all", "restrictive"):
        (reports / f"{mode}.txt").unlink(missing_ok=True)

    candidate_jar = Path(f"{staged}.jar")
    extract_classes(candidate_jar, work / "classes")

    plugin, = (plugin for plugin in model.findall("m:build/m:plugins/m:plugin", NS)
               if f"{child_text(plugin, 'groupId')}:{child_text(plugin, 'artifactId')}" == MOJO)
    configuration = plugin.find(tag("configuration"))
    comparison, = configuration.findall("m:comparisonArtifacts/m:comparisonArtifact", NS)
    old_artifact = child_text(comparison, "artifactId")
    baseline = (child_text(comparison, "groupId"), old_artifact, BASE_VERSION)
    baseline_gav = ":".join(baseline)
    run_maven(maven, bootstrap, reports / "baseline-jar.log", COPY_ARTIFACT,
              f"-Dartifact={baseline_gav}:jar", f"-DoutputDirectory={work}")

    baseline_xml = work / "effective-baseline.xml"
    run_maven(maven, bootstrap, reports / "baseline-model.log", EFFECTIVE_POM,
              f"-Dartifact={baseline_gav}", f"-Doutput={baseline_xml}")
    upstream = ET.parse(baseline_xml).getroot()
    if pom_identity(upstream)[:3] != baseline:
        raise ValueError(f"effective baseline POM does not match {baseline_gav}")

    # Clirr resolves all direct dependencies of comparison artifacts. Reuse the
    # upstream JAR with a local POM that keeps its API classpath and omits tests.
    alias = f"baseline-{old_artifact}"
    baseline_pom = create_pom(alias, BASE_VERSION)
    copy_non_test_dependencies(upstream, baseline_pom)
    alias_dir = cache.joinpath(*LOCAL_GROUP.split("."), alias, BASE_VERSION)
    alias_dir.mkdir(parents=True, exist_ok=True)
    write_pom(baseline_pom, alias_dir / f"{alias}-{BASE_VERSION}.pom")
    baseline_jar = work / f"{old_artifact}-{BASE_VERSION}.jar"
    shutil.copyfile(baseline_jar, alias_dir / f"{alias}-{BASE_VERSION}.jar")
    (reports / "artifacts.txt").write_text(
        f"{group}:{artifact}:{version} sha256={sha256(candidate_jar)}\n"
        f"{baseline_gav} sha256={sha256(baseline_jar)}\n", encoding="utf-8",
    )

    candidate = create_pom(artifact, version)
    management = model.find(tag("dependencyManagement"))
    if management is not None:
        candidate.append(deepcopy(management))
    copy_non_test_dependencies(model, candidate)
    plugins = ET.SubElement(ET.SubElement(candidate, tag("build")), tag("plugins"))
    plugins.append(plugin)
    set_value(comparison, "groupId", LOCAL_GROUP)
    set_value(comparison, "artifactId", alias)
    set_value(comparison, "version", BASE_VERSION)

    candidate_pom = work / "pom.xml"
    for mode in ("all", "restrictive"):
        execution = plugin.find(f"m:executions/m:execution[m:id='{mode}']/m:configuration", NS)
        # Maven also copies shared settings into the effective executions.
        # Let these executions inherit the rewritten comparison artifact.
        previous_comparison = execution.find(tag("comparisonArtifacts"))
        if previous_comparison is not None:
            execution.remove(previous_comparison)
        set_value(execution, "classesDirectory", work / "classes")
        report = reports / f"{mode}.txt"
        set_value(execution, "textOutputFile", report)
        if ignored := child_text(execution, "ignoredDifferencesFile"):
            ignore_file = ROOT / row["module_path"] / ignored
            if not ignore_file.is_file():
                raise ValueError(f"Clirr ignored differences file is missing: {ignore_file}")
            set_value(execution, "ignoredDifferencesFile", ignore_file)
        write_pom(candidate, candidate_pom)
        goal = f"{MOJO}:{child_text(plugin, 'version')}:check-no-fork@{mode}"
        messages = run_maven(maven, candidate_pom, reports / f"{mode}.log", goal)
        verify_report(report, messages)
        if row["module_path"] == "engine" and mode == "restrictive":
            # The fixture overlays only the temporary class directory, leaving the verified JAR intact.
            compile_removal_control(candidate_jar, work)
            control_report = reports / "negative-control.txt"
            control_report.unlink(missing_ok=True)
            set_value(execution, "textOutputFile", control_report)
            write_pom(candidate, candidate_pom)
            messages = run_maven(maven, candidate_pom, reports / "negative-control.log", goal, expect_failure=True)
            verify_removal_report(control_report, messages)
            print(f"PASS: Clirr restrictive rejected removal of {EXTERNAL_TASK_QUERY}.{CONTROL_METHOD}()")
    print(f"PASS: Clirr compared {group}:{artifact}:{version} against {baseline_gav}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--maven-cache", type=Path, required=True)
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--reports", type=Path, required=True)
    args = parser.parse_args()
    cache = args.maven_cache.resolve()
    repository = args.repository.resolve()
    reports = args.reports.resolve()
    maven = ["./mvnw", "-B", "-ntp", "--settings", str(args.settings.resolve()), f"-Dmaven.repo.local={cache}"]
    try:
        published = {row["module_path"]: row for row in read_allowlist() if row["kind"] == "runtime"}
        rows = [published[module] for module in MODULES]
        selectors = ",".join(f":{row['artifact_id']}" for row in rows)
        reports.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="unibpm-clirr.") as temporary:
            work = Path(temporary)
            bootstrap = work / "pom.xml"
            write_pom(create_pom("bootstrap", "1"), bootstrap)
            effective = work / "effective-candidates.xml"
            run_maven(maven, ROOT / "pom.xml", reports / "candidate-models.log", "-pl", selectors,
                      "-am", "-Pcheck-api-compatibility", EFFECTIVE_POM, f"-Doutput={effective}")
            models = {pom_identity(model)[:3]: model for model in ET.parse(effective).getroot()}
            for row in rows:
                artifact = row["artifact_id"]
                identity = (row["group_id"], artifact, row["version"])
                compare(row, models[identity], maven, repository, cache, work / artifact, reports / artifact, bootstrap)
    except (ValueError, KeyError, OSError, ET.ParseError, BadZipFile, subprocess.CalledProcessError) as error:
        sys.exit(f"ERROR: Clirr verification failed: {error}")


if __name__ == "__main__":
    main()
