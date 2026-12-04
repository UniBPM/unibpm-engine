#!/usr/bin/env python3
"""Deterministic release checks for the UniBPM Camunda fork."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


BASE_REF = "upstream/7.24"
BASE_VERSION = "7.24.0"
FORK_VERSION = "7.25.3"
NS = {"m": "http://maven.apache.org/POM/4.0.0"}
ROOT = Path(__file__).resolve().parents[2]
REBRANDED_POMS = {
    "pom.xml": ("com.unibpm.engine", "unibpm-engine-root"),
    "parent/pom.xml": ("com.unibpm.engine", "unibpm-engine-parent"),
    "bom/pom.xml": ("com.unibpm.engine", "unibpm-engine-bom-root"),
    "bom/camunda-bom/pom.xml": ("com.unibpm.engine", "unibpm-engine-bom"),
    "bom/camunda-only-bom/pom.xml": ("com.unibpm.engine", "unibpm-engine-only-bom"),
    "bom/camunda-bom-spring-boot-4/pom.xml": ("com.unibpm.engine", "unibpm-engine-bom-spring-boot-4"),
    "bom/camunda-spring-boot-4-parent/pom.xml": ("com.unibpm.engine", "unibpm-engine-spring-boot-4-parent"),
    "commons/bom/pom.xml": ("com.unibpm.engine.commons", "unibpm-engine-commons-bom"),
    "connect/bom/pom.xml": ("com.unibpm.engine.connect", "unibpm-engine-connect-bom"),
    "engine-dmn/bom/pom.xml": ("com.unibpm.engine.dmn", "unibpm-engine-dmn-bom"),
    "spin/bom/pom.xml": ("com.unibpm.engine.spin", "unibpm-engine-spin-bom"),
}
REMOVED_COMPONENT_DIRS = (
    "quarkus-extension", "spring-boot-starter", "distro/run", "engine-spring/core-6",
    "distro/jboss", "distro/tomcat", "distro/wildfly", "distro/wildfly26",
    "qa/wildfly-runtime", "qa/wildfly26-runtime",
    "qa/tomcat-runtime", "qa/tomcat9-runtime", "qa/ensure-clean-db-plugin",
    "qa/integration-tests-engine", "qa/integration-tests-engine-jakarta",
    "qa/integration-tests-webapps/shared-engine",
    "engine-rest/assembly/src/main/runtime/jbossas7",
    "engine-rest/assembly/src/main/runtime/wildfly",
    "engine-rest/assembly-jakarta/src/main/runtime/wildfly",
)
REMOVED_VERSION_PROPERTIES = {
    "version.quarkus", "version.spring-boot", "version.spring.framework6", "version.db2", "version.db2-11.5", "version.mysql",
    "version.oracle", "version.sqlserver", "version.tomcat9",
    "version.wildfly", "version.wildfly.core", "version.wildfly26",
    "version.wildfly26.core", "wildfly.container.adapter.version",
}
REMOVED_DATABASE_DEPENDENCIES = {
    ("com.ibm.db2", "jcc"),
    ("com.microsoft.sqlserver", "mssql-jdbc"),
    ("com.mysql", "mysql-connector-j"),
    ("com.oracle.database.jdbc", "ojdbc11"),
    ("org.testcontainers", "mssqlserver"),
    ("org.testcontainers", "mysql"),
}
REMOVED_DEPENDENCIES = REMOVED_DATABASE_DEPENDENCIES | {
    ("org.codehaus.cargo", "cargo-maven3-plugin"),
    ("org.wildfly.arquillian", "wildfly-arquillian-container-managed"),
    ("${wildfly.container.adapter.groupId}", "wildfly-arquillian-container-domain-managed"),
    ("${wildfly.container.adapter.groupId}", "wildfly-arquillian-container-managed"),
    ("${wildfly.container.adapter.groupId}", "wildfly-arquillian-protocol-jmx"),
}
REMOVED_SOURCE_PATHS = {
    "engine/src/main/java/org/camunda/bpm/container/impl/deployment/scanning/VfsProcessApplicationScanner.java",
    "engine/src/test/java/org/camunda/bpm/container/impl/jmx/deployment/util/VfsProcessApplicationScannerTest.java",
    "engine/src/test/java/org/camunda/bpm/engine/test/api/runtime/VariableInstanceQueryForOracleTest.java",
    "engine/src/test/java/org/camunda/bpm/engine/test/jobexecutor/DeploymentAwareJobExecutorForOracleTest.java",
    "engine/src/test/java/org/camunda/bpm/engine/test/standalone/db/MetaDataTest.java",
    "test-utils/testcontainers/src/main/java/org/camunda/impl/test/utils/testcontainers/CamundaMSSQLContainerProvider.java",
    "test-utils/testcontainers/src/main/java/org/camunda/impl/test/utils/testcontainers/CamundaMySqlContainerProvider.java",
    "engine/src/test/resources/container-license-acceptance.txt",
    "qa/integration-tests-webapps/integration-tests/src/main/java/org/camunda/bpm/rest/EmbeddedEngineRest_WILDFLY.java",
    "qa/integration-tests-webapps/integration-tests/src/main/java/org/camunda/bpm/rest/beans/CustomProcessEngineProvider.java",
    "qa/integration-tests-webapps/integration-tests/src/main/java/org/camunda/bpm/rest/beans/CustomRestApplication.java",
}

RUNTIME_POMS = {
    "engine/pom.xml": ("com.unibpm.engine", "unibpm-engine"),
    "mybatis/pom.xml": ("com.unibpm.engine", "unibpm-engine-mybatis"),
    "model-api/bpmn-model/pom.xml": ("com.unibpm.engine.model", "unibpm-engine-bpmn-model"),
    "model-api/xml-model/pom.xml": ("com.unibpm.engine.model", "unibpm-engine-xml-model"),
    "model-api/cmmn-model/pom.xml": ("com.unibpm.engine.model", "unibpm-engine-cmmn-model"),
    "juel/pom.xml": ("com.unibpm.engine.juel", "unibpm-engine-juel"),
    "engine-dmn/engine/pom.xml": ("com.unibpm.engine.dmn", "unibpm-engine-dmn"),
    "model-api/dmn-model/pom.xml": ("com.unibpm.engine.model", "unibpm-engine-dmn-model"),
    "engine-dmn/feel-api/pom.xml": ("com.unibpm.engine.dmn", "unibpm-engine-feel-api"),
    "engine-dmn/feel-juel/pom.xml": ("com.unibpm.engine.dmn", "unibpm-engine-feel-juel"),
    "engine-dmn/feel-scala/pom.xml": ("com.unibpm.engine.dmn", "unibpm-engine-feel-scala"),
    "commons/logging/pom.xml": ("com.unibpm.engine.commons", "unibpm-engine-commons-logging"),
    "commons/utils/pom.xml": ("com.unibpm.engine.commons", "unibpm-engine-commons-utils"),
    "commons/typed-values/pom.xml": ("com.unibpm.engine.commons", "unibpm-engine-commons-typed-values"),
    "engine-rest/engine-rest-jakarta/pom.xml": ("com.unibpm.engine", "unibpm-engine-rest-core-jakarta"),
    "webapps/assembly-jakarta/pom.xml": ("com.unibpm.engine.webapp", "unibpm-engine-webapp-jakarta-classes"),
    "distro/webjar/pom.xml": ("com.unibpm.engine.webapp", "unibpm-engine-webapp-webjar"),
    "spin/dataformat-json-jackson/pom.xml": ("com.unibpm.engine.spin", "unibpm-engine-spin-dataformat-json-jackson"),
    "spin/core/pom.xml": ("com.unibpm.engine.spin", "unibpm-engine-spin-core"),
    "engine-plugins/spin-plugin/pom.xml": ("com.unibpm.engine", "unibpm-engine-plugin-spin"),
    "connect/core/pom.xml": ("com.unibpm.engine.connect", "unibpm-engine-connect-core"),
    "connect/http-client/pom.xml": ("com.unibpm.engine.connect", "unibpm-engine-connect-http-client"),
    "connect/soap-http-client/pom.xml": ("com.unibpm.engine.connect", "unibpm-engine-connect-soap-http-client"),
    "engine-plugins/connect-plugin/pom.xml": ("com.unibpm.engine", "unibpm-engine-plugin-connect"),
    "spin/dataformat-xml-dom-jakarta/pom.xml": ("com.unibpm.engine.spin", "unibpm-engine-spin-dataformat-xml-dom-jakarta"),
    "engine-spring/core-7/pom.xml": ("com.unibpm.engine", "unibpm-engine-spring-7"),
    "spring-boot-4-starter/starter/pom.xml": ("com.unibpm.engine.springboot", "unibpm-engine-spring-boot-starter-4"),
    "spring-boot-4-starter/starter-rest/pom.xml": ("com.unibpm.engine.springboot", "unibpm-engine-spring-boot-starter-4-rest"),
    "spring-boot-4-starter/starter-webapp-core/pom.xml": ("com.unibpm.engine.springboot", "unibpm-engine-spring-boot-starter-4-webapp-core"),
    "spring-boot-4-starter/starter-webapp/pom.xml": ("com.unibpm.engine.springboot", "unibpm-engine-spring-boot-starter-4-webapp"),
    "extensions/keycloak-spring-7/pom.xml": ("com.unibpm.engine.extension", "unibpm-engine-keycloak-spring-7"),
}
WEBAPP_ASSEMBLY_POM = "webapps/assembly-jakarta/pom.xml"
RUNTIME_ARTIFACTS = [
    (*coordinate, "jar", "classes" if path == WEBAPP_ASSEMBLY_POM else "")
    for path, coordinate in RUNTIME_POMS.items()
]

SUPPORTING_ARTIFACTS = [
    (*REBRANDED_POMS["pom.xml"], "pom", ""),
    (*REBRANDED_POMS["parent/pom.xml"], "pom", ""),
    ("org.camunda.bpm", "camunda-database-settings", "pom", ""),
    ("org.camunda.bpm.model", "camunda-model-apis", "pom", ""),
    ("org.camunda.commons", "camunda-commons-root", "pom", ""),
    ("org.camunda.bpm.dmn", "camunda-engine-dmn-root", "pom", ""),
    ("org.camunda.bpm", "camunda-engine-plugins", "pom", ""),
    ("org.camunda.bpm", "camunda-engine-rest-root", "pom", ""),
    ("org.camunda.connect", "camunda-connect-root", "pom", ""),
    ("org.camunda.spin", "camunda-spin-root", "pom", ""),
    ("org.camunda.bpm.webapp", "camunda-webapp-root", "pom", ""),
    (*REBRANDED_POMS["bom/pom.xml"], "pom", ""),
    (*REBRANDED_POMS["bom/camunda-bom/pom.xml"], "pom", ""),
    ("org.camunda.bpm.springboot.project", "camunda-bpm-spring-boot-4-starter-root", "pom", ""),
    (*REBRANDED_POMS["bom/camunda-bom-spring-boot-4/pom.xml"], "pom", ""),
    (*REBRANDED_POMS["bom/camunda-spring-boot-4-parent/pom.xml"], "pom", ""),
]

BOOT4_POMS = {
    "bom/camunda-bom-spring-boot-4/pom.xml",
    "bom/camunda-spring-boot-4-parent/pom.xml",
    "extensions/keycloak-spring-7/pom.xml",
    "engine-spring/core-7/pom.xml",
    "spring-boot-4-starter/pom.xml",
    *{f"spring-boot-4-starter/{module}/pom.xml" for module in (
        "starter", "starter-rest", "starter-webapp-core", "starter-webapp", "starter-test",
    )},
    "distro/run-4/pom.xml",
    *{f"distro/run-4/{module}/pom.xml" for module in (
        "core", "security", "assembly", "distro", "modules", "modules/rest",
        "modules/webapps", "modules/oauth2", "modules/example",
    )},
}

UNSUPPORTED_PATTERN = re.compile(
    r"(?:cdi|javaee|ejb|wildfly|jboss|tomcat|quarkus|camunda-run|"
    r"external-task-client|example|(?:^|[-/])qa(?:[-/]|$)|test-util|enterprise|"
    r"(?:^|[-/])camunda-webapp(?:-webjar)?(?:-ee)?$|(?:^|-)camunda-ee|[-.]ee$)",
    re.IGNORECASE,
)


def fail(messages: list[str] | str) -> None:
    if isinstance(messages, str):
        messages = [messages]
    for message in messages:
        print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def run_git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=False
    )


def git(*args: str, check: bool = True) -> str:
    result = run_git(*args)
    if check and result.returncode:
        fail(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def git_grep(*args: str) -> str:
    result = run_git("grep", *args)
    if result.returncode not in {0, 1}:
        fail(f"git grep {' '.join(args)} failed with exit {result.returncode}: {result.stderr.strip()}")
    return result.stdout


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_xml(text: str, source: str) -> ET.Element:
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        fail(f"cannot parse {source}: {exc}")
    raise AssertionError("unreachable")


def pom_paths(ref: str | None = None) -> list[str]:
    if ref:
        output = git("ls-tree", "-r", "--name-only", ref)
    else:
        output = git("ls-files", "--cached", "--others", "--exclude-standard", "--", "*pom.xml")
    return sorted(line for line in output.splitlines()
                  if line.endswith("pom.xml") and (ref or (ROOT / line).is_file()))


def removed_component_path(path: str) -> bool:
    return any(path == directory or path.startswith(directory + "/") for directory in REMOVED_COMPONENT_DIRS)


def read_at(path: str, ref: str | None = None) -> str:
    if ref:
        return git("show", f"{ref}:{path}")
    return (ROOT / path).read_text(encoding="utf-8")


def child_text(element: ET.Element, name: str, default: str = "") -> str:
    child = element.find(f"m:{name}", NS)
    return (child.text or "").strip() if child is not None else default


def pom_identity(root: ET.Element) -> tuple[str, str, str, str]:
    parent = root.find("m:parent", NS)
    group = child_text(root, "groupId")
    version = child_text(root, "version")
    if parent is not None:
        group = group or child_text(parent, "groupId")
        version = version or child_text(parent, "version")
    return group, child_text(root, "artifactId"), version, child_text(root, "packaging", "jar")


def pom_roots(ref: str | None = None) -> dict[str, ET.Element]:
    return {path: parse_xml(read_at(path, ref), f"{ref or 'worktree'}:{path}") for path in pom_paths(ref)}


def internal_coordinates(roots: dict[str, ET.Element]) -> set[tuple[str, str]]:
    return {(pom_identity(root)[0], pom_identity(root)[1]) for root in roots.values()}


def historical_dependency(path: str) -> bool:
    return bool(re.match(r"qa/test-db-instance-migration/test-fixture-[^/]+/pom\.xml$", path))


def dependency_records(root: ET.Element) -> list[tuple[str, str, str, str]]:
    records: list[tuple[str, str, str, str]] = []
    for dependency in root.findall(".//m:dependency", NS):
        group = child_text(dependency, "groupId")
        artifact = child_text(dependency, "artifactId")
        version = child_text(dependency, "version")
        records.append((group, artifact, version, "dependency"))
    for plugin in root.findall(".//m:plugin", NS):
        group = child_text(plugin, "groupId", "org.apache.maven.plugins")
        artifact = child_text(plugin, "artifactId")
        version = child_text(plugin, "version")
        records.append((group, artifact, version, "plugin"))
    for extension in root.findall(".//m:extension", NS):
        records.append((child_text(extension, "groupId"), child_text(extension, "artifactId"), child_text(extension, "version"), "extension"))
    return records


def verify_version() -> None:
    baseline = pom_roots(BASE_REF)
    current = pom_roots()
    errors: list[str] = []
    missing = sorted(path for path in set(baseline) - set(current) if not removed_component_path(path))
    if missing:
        errors.append("baseline POMs removed: " + ", ".join(missing))
    baseline_coords = internal_coordinates(baseline)
    removed_coordinates = REMOVED_DEPENDENCIES | internal_coordinates({
        path: root for path, root in baseline.items() if removed_component_path(path)
    })

    rebranded = REBRANDED_POMS | RUNTIME_POMS
    for path, coordinate in rebranded.items():
        packaging = "pom" if path in REBRANDED_POMS else "jar"
        if path == WEBAPP_ASSEMBLY_POM:
            packaging = "war"
        expected = (*coordinate, FORK_VERSION, packaging)
        actual = pom_identity(current[path]) if path in current else None
        if actual != expected:
            errors.append(f"{path}: expected UniBPM POM {expected}, found {actual}")

    for path in sorted(set(baseline) & set(current)):
        before = baseline[path]
        after = current[path]
        before_id = pom_identity(before)
        after_id = pom_identity(after)
        if path not in rebranded and before_id[:2] != after_id[:2]:
            errors.append(f"{path}: Maven coordinate changed from {before_id[:2]} to {after_id[:2]}")

        before_project_version = child_text(before, "version")
        after_project_version = child_text(after, "version")
        if before_project_version == BASE_VERSION and after_project_version != FORK_VERSION:
            errors.append(f"{path}: reactor project version is {after_project_version!r}, expected {FORK_VERSION}")

        before_parent = before.find("m:parent", NS)
        after_parent = after.find("m:parent", NS)
        if before_parent is not None and after_parent is not None:
            coordinate = (child_text(before_parent, "groupId"), child_text(before_parent, "artifactId"))
            if coordinate in baseline_coords and child_text(before_parent, "version") == BASE_VERSION:
                actual = child_text(after_parent, "version")
                if actual != FORK_VERSION:
                    errors.append(f"{path}: internal parent {coordinate[0]}:{coordinate[1]} is {actual!r}")

        before_dependencies = [record for record in dependency_records(before)
                               if record[:2] not in removed_coordinates]
        after_dependencies = dependency_records(after)
        for index, (group, artifact, version, kind) in enumerate(before_dependencies):
            if (group, artifact) not in baseline_coords or version != BASE_VERSION:
                continue
            if historical_dependency(path) and kind == "dependency":
                if index < len(after_dependencies) and after_dependencies[index][2] != BASE_VERSION:
                    errors.append(f"{path}: historical migration dependency {group}:{artifact} was changed")
                continue
            if index >= len(after_dependencies) or after_dependencies[index][2] != FORK_VERSION:
                actual = after_dependencies[index][2] if index < len(after_dependencies) else "<missing>"
                errors.append(f"{path}: internal {kind} {group}:{artifact} remains {actual!r}")

    root_version = pom_identity(current.get("pom.xml", ET.Element("missing")))[2]
    if root_version != FORK_VERSION:
        errors.append(f"root version is {root_version!r}, expected {FORK_VERSION}")
    backups = sorted(ROOT.rglob("pom.xml.versionsBackup"))
    if backups:
        errors.append("Maven Versions Plugin backup files exist: " + ", ".join(str(p.relative_to(ROOT)) for p in backups))
    if errors:
        fail(errors)
    print(f"PASS: {len(current)} tracked reactor POMs use controlled fork version {FORK_VERSION}")


def version_report() -> None:
    baseline = pom_roots(BASE_REF)
    current = pom_roots()
    changed = [p for p in pom_paths() if p not in baseline or read_at(p, BASE_REF) != read_at(p)]
    lines = [
        "UniBPM fork version change report",
        f"Baseline: {BASE_REF} ({BASE_VERSION})",
        f"Target: {FORK_VERSION}",
        f"Changed POM files: {len(changed)}",
        "",
        "Changed POM files and structured version fields:",
    ]
    property_changes: list[str] = []
    for path in changed:
        if path not in baseline:
            lines.append(f"- {path} (new module: {pom_identity(current[path])})")
            continue
        before, after = baseline[path], current[path]
        details: list[str] = []
        for label, xpath in (("project.version", "m:version"), ("parent.version", "m:parent/m:version")):
            old = before.find(xpath, NS)
            new = after.find(xpath, NS)
            old_text = (old.text or "").strip() if old is not None else ""
            new_text = (new.text or "").strip() if new is not None else ""
            if old_text != new_text:
                details.append(f"{label}: {old_text or '<inherited>'} -> {new_text or '<inherited>'}")
        before_props = {local_name(e.tag): (e.text or "").strip() for e in before.findall("m:properties/*", NS)}
        after_props = {local_name(e.tag): (e.text or "").strip() for e in after.findall("m:properties/*", NS)}
        for name in sorted(set(before_props) | set(after_props)):
            if before_props.get(name) != after_props.get(name):
                change = f"{path}: {name}: {before_props.get(name, '<missing>')} -> {after_props.get(name, '<missing>')}"
                details.append(f"property {name}: {before_props.get(name, '<missing>')} -> {after_props.get(name, '<missing>')}")
                property_changes.append(change)
        lines.append(f"- {path}" + (f" ({'; '.join(details)})" if details else " (dependency-management structure only)"))
    lines.extend(["", f"Changed version properties: {len(property_changes)}"])
    lines.extend(f"- {item}" for item in property_changes)
    lines.extend([
        "",
        "Historical references:",
        "- SCM tags and Camunda 7.24.0 descriptive text are intentionally preserved.",
        "- QA database-migration fixture dependency versions are intentionally preserved.",
    ])
    output = ROOT / "build/reports/version-change-report.txt"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {output.relative_to(ROOT)}")


def third_party_snapshot(ref: str | None, exclude_paths: set[str] | None = None) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    roots = pom_roots(ref)
    internal = internal_coordinates(pom_roots(BASE_REF)) | set((REBRANDED_POMS | RUNTIME_POMS).values())
    properties: dict[str, set[str]] = defaultdict(set)
    coordinates: dict[str, set[str]] = defaultdict(set)
    effective_cache: dict[str, dict[str, str]] = {}

    def effective_properties(path: str) -> dict[str, str]:
        if path in effective_cache:
            return effective_cache[path]
        root = roots[path]
        values: dict[str, str] = {}
        parent = root.find("m:parent", NS)
        if parent is not None:
            relative = child_text(parent, "relativePath", "../pom.xml")
            if relative:
                candidate = (ROOT / Path(path).parent / relative).resolve()
                if candidate.is_dir():
                    candidate /= "pom.xml"
                try:
                    parent_path = candidate.relative_to(ROOT).as_posix()
                except ValueError:
                    parent_path = ""
                if parent_path in roots and parent_path != path:
                    values.update(effective_properties(parent_path))
        for element in root.findall("m:properties/*", NS):
            values[local_name(element.tag)] = (element.text or "").strip()
        identity = pom_identity(root)
        values["project.groupId"] = identity[0]
        values["project.artifactId"] = identity[1]
        values["project.version"] = identity[2]
        values["version"] = identity[2]
        effective_cache[path] = values
        return values

    expression = re.compile(r"^\$\{([^}]+)}$")
    for path, root in roots.items():
        if path in (exclude_paths or set()) or (ref and removed_component_path(path)):
            continue
        for element in root.findall("m:properties/*", NS):
            name = local_name(element.tag)
            if "version" in name.lower() and not (ref and name in REMOVED_VERSION_PROPERTIES):
                properties[name].add((element.text or "").strip())
        for group, artifact, version, kind in dependency_records(root):
            if ref and (group, artifact) in REMOVED_DEPENDENCIES:
                continue
            if not ref and path == "clients/java/client/pom.xml" and (group, artifact, version, kind) == (
                "org.apache.tomcat.embed", "tomcat-embed-core", "10.1.60", "dependency"
            ) and any(
                child_text(dependency, "groupId") == group
                and child_text(dependency, "artifactId") == artifact
                and child_text(dependency, "scope") == "test"
                for dependency in root.findall("m:dependencies/m:dependency", NS)
            ):
                continue
            values = effective_properties(path)
            group_match = expression.match(group)
            artifact_match = expression.match(artifact)
            if group_match:
                group = values.get(group_match.group(1), group)
            if artifact_match:
                artifact = values.get(artifact_match.group(1), artifact)
            if version and (group, artifact) not in internal and not group.startswith("org.camunda."):
                match = expression.match(version)
                if match:
                    version = values.get(match.group(1), version)
                coordinates[f"{kind}:{group}:{artifact}"].add(version)
    return properties, coordinates


def verify_consumer_tomcat(tree: str) -> None:
    """Check selected versions, including optional Tomcat modules when present."""
    expected = "11.0.29"
    resolved = set()
    for line in tree.splitlines():
        if "omitted for" in line:
            continue
        match = re.search(r"(org\.apache\.tomcat(?:\.embed)?):([^: ]+):jar:([^: ]+):", line)
        if match:
            group, artifact, version = match.groups()
            if version != expected:
                raise ValueError(f"unexpected Boot 4 Tomcat dependency: {line.strip()}; expected {expected}")
            resolved.add((group, artifact))
    required = {("org.apache.tomcat.embed", "tomcat-embed-" + name) for name in ("core", "el", "websocket")}
    if not required <= resolved:
        raise ValueError(f"required embedded Tomcat dependencies are missing: {sorted(required - resolved)}")


def verify_keycloak_http_components(tree: str) -> None:
    """Reject consumer BOM downgrades of the Keycloak HTTP transport."""
    expected = {"httpclient5": "5.6.5", "httpcore5": "5.4.4", "httpcore5-h2": "5.4.4"}
    resolved = set()
    for line in tree.splitlines():
        if "omitted for" in line:
            continue
        match = re.search(r"org\.apache\.httpcomponents\.(?:client5|core5):([^: ]+):jar:([^: ]+):", line)
        if match and match.group(1) in expected:
            artifact, version = match.groups()
            if version != expected[artifact]:
                raise ValueError(f"unexpected Keycloak HTTP dependency: {line.strip()}; expected {expected[artifact]}")
            resolved.add(artifact)
    if resolved != set(expected):
        raise ValueError(f"required Keycloak HTTP dependencies are missing: {sorted(set(expected) - resolved)}")


def verify_third_party(write_report: bool = True) -> None:
    before_props, before_coords = third_party_snapshot(BASE_REF)
    after_props, after_coords = third_party_snapshot(None, BOOT4_POMS)
    errors: list[str] = []
    if after_props.pop("version.spring-boot4", set()) != {"4.1.3"}:
        errors.append("the isolated Spring Boot 4 version must be exactly 4.1.3")
    # MyBatis is provided by the patched fork artifact.
    before_coords.pop("dependency:org.mybatis:mybatis", None)
    # The assertion tests no longer import a retired starter's dependency management.
    before_coords.pop("dependency:org.springframework.boot:spring-boot-dependencies", None)
    before_props["version.spring.framework7"] = {"7.0.11"}
    before_coords.setdefault("dependency:org.assertj:assertj-core", set()).add("3.27.7")
    before_coords.setdefault("dependency:org.junit:junit-bom", set()).add("5.12.2")
    for artifact in ("byte-buddy", "byte-buddy-agent"):
        before_coords.setdefault(f"dependency:net.bytebuddy:{artifact}", set()).add("1.17.8")
    approved_properties = {
        "version.jackson": {"2.15.2": "2.21.8"},
        "version.httpclient5": {"5.4.3": "5.6.5"},
        "version.httpcore5": {"5.3.4": "5.4.4"},
        "version.jakarta.xml.bind-api": {"4.0.2": "4.0.5"},
        "jaxb-runtime.version": {"4.0.1": "4.0.9"},
    }
    approved_coordinates = {
        "dependency:com.fasterxml.jackson:jackson-bom": approved_properties["version.jackson"],
        "dependency:org.apache.httpcomponents.client5:httpclient5": approved_properties["version.httpclient5"],
        "dependency:org.apache.httpcomponents.core5:httpcore5": approved_properties["version.httpcore5"],
        "dependency:org.apache.httpcomponents.core5:httpcore5-h2": approved_properties["version.httpcore5"],
        "dependency:jakarta.xml.bind:jakarta.xml.bind-api": approved_properties["version.jakarta.xml.bind-api"],
        "dependency:org.glassfish.jaxb:jaxb-runtime": approved_properties["jaxb-runtime.version"],
        "dependency:org.springframework:spring-framework-bom": {"6.2.10": "7.0.11"},
    }
    for baseline, approved in ((before_props, approved_properties), (before_coords, approved_coordinates)):
        for key, versions in approved.items():
            if key in baseline:
                baseline[key] = {versions.get(version, version) for version in baseline[key]}
    # The former REST WAR BOM supplied this same RESTEasy version to the client test server.
    before_coords.setdefault("dependency:org.jboss.resteasy:resteasy-core", set()).add("6.2.3.Final")
    # The retired standalone WAR copy in dev-e2e was its last 2.10 execution.
    before_coords.get("plugin:org.apache.maven.plugins:maven-dependency-plugin", set()).discard("2.10")
    # Existing Jakarta assembly and backport modules already use this plugin version.
    before_coords.setdefault("plugin:org.apache.maven.plugins:maven-dependency-plugin", set()).add("3.2.0")
    policy = json.loads((ROOT / "ci/spring-boot-4-dependencies.json").read_text(encoding="utf-8"))
    if set(policy) != BOOT4_POMS:
        errors.append("Boot 4 dependency policy must cover exactly the approved new modules")
    roots = pom_roots()
    internal = internal_coordinates(roots)
    for path in sorted(BOOT4_POMS):
        if path not in roots:
            errors.append(f"missing Boot 4 module: {path}")
            continue
        actual = boot4_dependency_declarations(roots[path], internal)
        if actual != policy.get(path):
            errors.append(f"unapproved Boot 4 dependency declarations in {path}")
    for name in sorted(set(before_props) | set(after_props)):
        if before_props.get(name, set()) != after_props.get(name, set()):
            errors.append(f"version property {name}: {sorted(before_props.get(name, set()))} -> {sorted(after_props.get(name, set()))}")
    for coordinate in sorted(set(before_coords) | set(after_coords)):
        if before_coords.get(coordinate, set()) != after_coords.get(coordinate, set()):
            errors.append(f"{coordinate}: {sorted(before_coords.get(coordinate, set()))} -> {sorted(after_coords.get(coordinate, set()))}")
    if errors:
        fail(["third-party version changes detected", *errors])
    if write_report:
        report = ROOT / "build/reports/third-party-version-report.txt"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(
            "UniBPM third-party dependency version report\n"
            f"Baseline: {BASE_REF}\n"
            f"Compared version properties: {len(before_props)}\n"
            f"Compared explicitly versioned external coordinates: {len(before_coords)}\n"
            "Unapproved existing-module third-party version changes: 0\n"
            "External Task Client: embedded Tomcat 10.1.60 in test scope\n"
            "Runtime MyBatis backport: unibpm-engine-mybatis\n"
            "Reviewed upgrades: Spring Framework 7.0.11, Jackson 2.21.8, HttpClient 5.6.5 and HttpCore 5.4.4\n"
            "Boot 4 modules: exact ci/spring-boot-4-dependencies.json policy verified\n",
            encoding="utf-8",
        )
    print("PASS: third-party versions match the baseline and reviewed upgrades")


def boot4_dependency_declarations(root: ET.Element, internal: set[tuple[str, str]]) -> dict:
    result = {
        "properties": {local_name(e.tag): (e.text or "").strip() for e in root.findall("m:properties/*", NS)},
        "externalDeclarations": [
            list(record) for record in dependency_records(root)
            if record[:2] not in internal and not record[0].startswith("org.camunda.")
            and record[0] not in {"${project.groupId}"}
        ],
    }
    parent = root.find("m:parent", NS)
    if parent is not None and (child_text(parent, "groupId"), child_text(parent, "artifactId")) not in internal:
        result["externalParent"] = [child_text(parent, name) for name in ("groupId", "artifactId", "version")]
    return result


def direct_dependency_management(root: ET.Element) -> list[tuple[str, str, str, str, str]]:
    result = []
    for dependency in root.findall("m:dependencyManagement/m:dependencies/m:dependency", NS):
        result.append((
            child_text(dependency, "groupId"), child_text(dependency, "artifactId"),
            child_text(dependency, "version"), child_text(dependency, "type", "jar"),
            child_text(dependency, "classifier"),
        ))
    return result


def verify_bom() -> None:
    path = "bom/camunda-bom/pom.xml"
    root = parse_xml(read_at(path), path)
    actual = direct_dependency_management(root)
    expected = [(g, a, "${project.version}", t, c) for g, a, t, c in RUNTIME_ARTIFACTS]
    errors: list[str] = []
    if actual != expected:
        missing = [item for item in expected if item not in actual]
        extra = [item for item in actual if item not in expected]
        if missing:
            errors.append("missing BOM entries: " + ", ".join(f"{g}:{a}:{t}:{c or '-'}" for g, a, _, t, c in missing))
        if extra:
            errors.append("unsupported/extra BOM entries: " + ", ".join(f"{g}:{a}:{t}:{c or '-'}" for g, a, _, t, c in extra))
        if not missing and not extra:
            errors.append("BOM entries are not in the approved order")
    if any("camunda-ee" in f"{g}:{a}" or a.endswith("-ee") for g, a, _, _, _ in actual):
        errors.append("Enterprise coordinate present in supported BOM")
    if errors:
        fail(errors)
    verify_third_party(write_report=False)
    report_lines = [
        "UniBPM supported BOM scope report",
        f"Coordinate: {':'.join(pom_identity(root)[:3])}",
        f"Approved runtime entries: {len(actual)}",
        "Unsupported entries: 0",
        "Enterprise entries: 0",
        "All fork versions: ${project.version}",
        "Reviewed third-party upgrades and isolated Boot 4 dependency policy verified",
        "",
        "Managed coordinates:",
    ]
    report_lines.extend(f"- {g}:{a}:{t}:{c or '-'}" for g, a, _, t, c in actual)
    output = ROOT / "build/reports/bom-scope-report.txt"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"PASS: supported BOM contains exactly {len(actual)} approved runtime artifacts")


ALLOWLIST_FIELDS = [
    "kind", "module_path", "group_id", "artifact_id", "version", "packaging",
    "classifier", "expected_output", "publication_reason", "consumer_dependency_path",
]


def read_allowlist() -> list[dict[str, str]]:
    path = ROOT / "ci/maven-publication-allowlist.txt"
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    if not lines:
        fail("publication allowlist is empty")
    header = lines[0].split("|")
    if header != ALLOWLIST_FIELDS:
        fail(f"publication allowlist header must be {'|'.join(ALLOWLIST_FIELDS)}")
    rows = []
    for number, line in enumerate(lines[1:], 2):
        values = line.split("|")
        if len(values) != len(header):
            fail(f"allowlist line {number} has {len(values)} fields, expected {len(header)}")
        rows.append(dict(zip(header, values)))
    return rows


PROPERTY = re.compile(r"\$\{([^}]+)}")


def resolve_properties(value: str, properties: dict[str, str]) -> str:
    """Resolve the simple Maven property expressions used by release POMs."""
    resolved = value
    for _ in range(20):
        updated = PROPERTY.sub(lambda match: properties.get(match.group(1), match.group(0)), resolved)
        if updated == resolved:
            return updated
        resolved = updated
    fail(f"cyclic Maven property expression: {value}")
    raise AssertionError("unreachable")


def local_parent_path(path: str, root: ET.Element, roots: dict[str, ET.Element]) -> str | None:
    parent = root.find("m:parent", NS)
    if parent is None:
        return None
    relative_path = child_text(parent, "relativePath", "../pom.xml")
    if not relative_path:
        return None
    candidate = (ROOT / Path(path).parent / relative_path).resolve()
    if candidate.is_dir():
        candidate /= "pom.xml"
    try:
        parent_path = candidate.relative_to(ROOT).as_posix()
    except ValueError:
        return None
    return parent_path if parent_path in roots else None


def effective_model_helpers(roots: dict[str, ET.Element]):
    """Return effective property and dependency-management resolvers for local POMs."""
    coordinate_paths = {
        (pom_identity(root)[0], pom_identity(root)[1]): path
        for path, root in roots.items()
    }
    properties_cache: dict[str, dict[str, str]] = {}
    management_cache: dict[str, dict[tuple[str, str, str, str], tuple[str, str, str]]] = {}
    management_stack: set[str] = set()

    def effective_properties(path: str) -> dict[str, str]:
        if path in properties_cache:
            return properties_cache[path]
        root = roots[path]
        values: dict[str, str] = {}
        parent_path = local_parent_path(path, root, roots)
        if parent_path:
            values.update(effective_properties(parent_path))
        parent = root.find("m:parent", NS)
        if parent is not None:
            values["project.parent.groupId"] = resolve_properties(child_text(parent, "groupId"), values)
            values["project.parent.artifactId"] = resolve_properties(child_text(parent, "artifactId"), values)
            values["project.parent.version"] = resolve_properties(child_text(parent, "version"), values)
        for element in root.findall("m:properties/*", NS):
            values[local_name(element.tag)] = (element.text or "").strip()
        group, artifact, version, _ = pom_identity(root)
        values.update({
            "project.groupId": resolve_properties(group, values),
            "project.artifactId": resolve_properties(artifact, values),
            "project.version": resolve_properties(version, values),
            "pom.groupId": resolve_properties(group, values),
            "pom.artifactId": resolve_properties(artifact, values),
            "pom.version": resolve_properties(version, values),
            "version": resolve_properties(version, values),
        })
        for _ in range(20):
            updated = {name: resolve_properties(value, values) for name, value in values.items()}
            if updated == values:
                break
            values = updated
        properties_cache[path] = values
        return values

    def effective_management(path: str) -> dict[tuple[str, str, str, str], tuple[str, str, str]]:
        if path in management_cache:
            return management_cache[path]
        if path in management_stack:
            fail(f"cyclic local dependencyManagement import/parent chain at {path}")
        management_stack.add(path)
        root = roots[path]
        properties = effective_properties(path)
        managed: dict[tuple[str, str, str, str], tuple[str, str, str]] = {}
        parent_path = local_parent_path(path, root, roots)
        if parent_path:
            managed.update(effective_management(parent_path))
        local_entries: list[tuple[tuple[str, str, str, str], tuple[str, str, str], str, str]] = []
        for dependency in root.findall("m:dependencyManagement/m:dependencies/m:dependency", NS):
            group = resolve_properties(child_text(dependency, "groupId"), properties)
            artifact = resolve_properties(child_text(dependency, "artifactId"), properties)
            dep_type = resolve_properties(child_text(dependency, "type", "jar"), properties)
            classifier = resolve_properties(child_text(dependency, "classifier"), properties)
            version = resolve_properties(child_text(dependency, "version"), properties)
            scope = resolve_properties(child_text(dependency, "scope"), properties)
            optional = resolve_properties(child_text(dependency, "optional"), properties)
            if dep_type == "pom" and scope == "import":
                imported_path = coordinate_paths.get((group, artifact))
                if imported_path:
                    managed.update(effective_management(imported_path))
                continue
            local_entries.append(((group, artifact, dep_type, classifier), (version, scope, optional), group, artifact))
        for key, value, _, _ in local_entries:
            managed[key] = value
        management_stack.remove(path)
        management_cache[path] = managed
        return managed

    return effective_properties, effective_management


def validate_allowlist(rows: list[dict[str, str]]) -> None:
    errors: list[str] = []
    current_roots = pom_roots()
    baseline_internal = internal_coordinates(pom_roots(BASE_REF)) | internal_coordinates(current_roots)
    effective_properties, effective_management = effective_model_helpers(current_roots)
    allowed_exact = {
        (row["group_id"], row["artifact_id"], row["packaging"], "" if row["classifier"] == "-" else row["classifier"])
        for row in rows
    }
    allowed_supporting = {(row["group_id"], row["artifact_id"]) for row in rows if row["kind"] == "supporting-pom"}
    actual_runtime = [(r["group_id"], r["artifact_id"], r["packaging"], "" if r["classifier"] == "-" else r["classifier"]) for r in rows if r["kind"] == "runtime"]
    actual_support = [(r["group_id"], r["artifact_id"], r["packaging"], "" if r["classifier"] == "-" else r["classifier"]) for r in rows if r["kind"] == "supporting-pom"]
    if actual_runtime != RUNTIME_ARTIFACTS:
        errors.append(f"runtime allowlist does not exactly match the approved ordered {len(RUNTIME_ARTIFACTS)}-coordinate list")
    if actual_support != SUPPORTING_ARTIFACTS:
        errors.append(f"supporting POM allowlist does not exactly match the approved ordered {len(SUPPORTING_ARTIFACTS)}-coordinate list")
    expected_total = len(RUNTIME_ARTIFACTS) + len(SUPPORTING_ARTIFACTS)
    if len(rows) != expected_total:
        errors.append(f"allowlist has {len(rows)} entries, expected {expected_total}")
    seen: set[tuple[str, str, str, str]] = set()
    for row in rows:
        key = (row["group_id"], row["artifact_id"], row["packaging"], row["classifier"])
        if key in seen:
            errors.append(f"duplicate allowlist entry {key}")
        seen.add(key)
        module_pom = ROOT / row["module_path"] / "pom.xml" if row["module_path"] != "." else ROOT / "pom.xml"
        if not module_pom.is_file():
            errors.append(f"missing module POM for {row['module_path']}")
            continue
        pom_path = "pom.xml" if row["module_path"] == "." else f"{row['module_path']}/pom.xml"
        pom = current_roots[pom_path]
        group, artifact, version, packaging = pom_identity(pom)
        if (group, artifact, version) != (row["group_id"], row["artifact_id"], FORK_VERSION):
            errors.append(f"{row['module_path']}: POM identity {(group, artifact, version)} does not match allowlist")
        special = pom_path == WEBAPP_ASSEMBLY_POM and packaging == "war" and row["classifier"] == "classes"
        if not special and packaging != row["packaging"]:
            errors.append(f"{row['module_path']}: POM packaging {packaging} does not match {row['packaging']}")
        if row["version"] != FORK_VERSION:
            errors.append(f"{group}:{artifact}: allowlist version is not {FORK_VERSION}")
        searchable = f"{row['module_path']}/{row['group_id']}/{row['artifact_id']}"
        approved_webapp = special or (group, artifact, row["packaging"], row["classifier"]) == (
            "com.unibpm.engine.webapp", "unibpm-engine-webapp-webjar", "jar", "-"
        )
        if UNSUPPORTED_PATTERN.search(searchable) and not approved_webapp:
            errors.append(f"unsupported artifact entered publication allowlist: {group}:{artifact}")
        if not row["expected_output"] or not row["publication_reason"] or not row["consumer_dependency_path"]:
            errors.append(f"{group}:{artifact}: incomplete publication metadata")
        parent = pom.find("m:parent", NS)
        if parent is not None:
            parent_coordinate = (child_text(parent, "groupId"), child_text(parent, "artifactId"))
            parent_version = child_text(parent, "version")
            if parent_coordinate in baseline_internal and parent_version == FORK_VERSION and parent_coordinate not in allowed_supporting:
                errors.append(f"{group}:{artifact}: published POM requires non-allowlisted parent {parent_coordinate[0]}:{parent_coordinate[1]}")
        for dependency in pom.findall("m:dependencyManagement/m:dependencies/m:dependency", NS):
            properties = effective_properties(pom_path)
            coordinate = (
                resolve_properties(child_text(dependency, "groupId"), properties),
                resolve_properties(child_text(dependency, "artifactId"), properties),
            )
            dep_type = resolve_properties(child_text(dependency, "type", "jar"), properties)
            scope = resolve_properties(child_text(dependency, "scope"), properties)
            is_import = dep_type == "pom" and scope == "import"
            if is_import and coordinate in baseline_internal and (*coordinate, "pom", "") not in allowed_exact:
                errors.append(f"{group}:{artifact}: published POM imports non-allowlisted fork BOM {coordinate[0]}:{coordinate[1]}")
        properties = effective_properties(pom_path)
        management = effective_management(pom_path)
        for dependency in pom.findall("m:dependencies/m:dependency", NS):
            dep_group = resolve_properties(child_text(dependency, "groupId"), properties)
            dep_artifact = resolve_properties(child_text(dependency, "artifactId"), properties)
            coordinate = (dep_group, dep_artifact)
            if coordinate not in baseline_internal:
                continue
            dep_type = resolve_properties(child_text(dependency, "type", "jar"), properties)
            classifier = resolve_properties(child_text(dependency, "classifier"), properties)
            managed = management.get((dep_group, dep_artifact, dep_type, classifier), ("", "", ""))
            dep_version = resolve_properties(child_text(dependency, "version") or managed[0], properties)
            scope = resolve_properties(child_text(dependency, "scope") or managed[1] or "compile", properties)
            optional = resolve_properties(child_text(dependency, "optional") or managed[2] or "false", properties).lower()
            if scope not in {"compile", "runtime"} or optional == "true":
                continue
            required = (dep_group, dep_artifact, dep_type, classifier)
            if not dep_version or PROPERTY.search(dep_version):
                errors.append(
                    f"{group}:{artifact}: cannot resolve version for propagating fork dependency "
                    f"{dep_group}:{dep_artifact}:{dep_type}:{classifier or '-'}"
                )
            elif dep_version != FORK_VERSION:
                errors.append(
                    f"{group}:{artifact}: propagating fork dependency {dep_group}:{dep_artifact} "
                    f"uses {dep_version}, expected {FORK_VERSION}"
                )
            elif required not in allowed_exact:
                errors.append(
                    f"{group}:{artifact}: requires non-allowlisted fork dependency "
                    f"{dep_group}:{dep_artifact}:{dep_type}:{classifier or '-'}:{dep_version}"
                )
    if errors:
        fail(errors)


def manifest_text(rows: list[dict[str, str]]) -> str:
    runtime_count = len(RUNTIME_ARTIFACTS)
    supporting_count = len(SUPPORTING_ARTIFACTS)
    lines = [
        "UniBPM Maven publication manifest",
        f"Version: {FORK_VERSION}",
        f"Runtime artifacts: {runtime_count}",
        f"Supporting POM artifacts: {supporting_count}",
        f"Total artifacts: {runtime_count + supporting_count}",
        "Publication executed: NO",
        "",
    ]
    for index, row in enumerate(rows, 1):
        coordinate = f"{row['group_id']}:{row['artifact_id']}:{row['packaging']}:{row['classifier']}:{row['version']}"
        lines.extend([
            f"{index:02d}. {row['kind']} {coordinate}",
            f"    module: {row['module_path']}",
            f"    output: {row['expected_output']}",
            f"    reason: {row['publication_reason']}",
            f"    consumer path: {row['consumer_dependency_path']}",
        ])
    return "\n".join(lines) + "\n"


def create_manifest() -> None:
    rows = read_allowlist()
    validate_allowlist(rows)
    payload = {
        "schemaVersion": 1,
        "forkVersion": FORK_VERSION,
        "publicationExecuted": False,
        "runtimeArtifactCount": len(RUNTIME_ARTIFACTS),
        "supportingPomArtifactCount": len(SUPPORTING_ARTIFACTS),
        "totalArtifactCount": len(RUNTIME_ARTIFACTS) + len(SUPPORTING_ARTIFACTS),
        "artifacts": rows,
    }
    text_path = ROOT / "build/reports/publication-manifest.txt"
    json_path = ROOT / "build/reports/publication-manifest.json"
    text_path.parent.mkdir(parents=True, exist_ok=True)
    text_path.write_text(manifest_text(rows), encoding="utf-8")
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"PASS: generated publication manifests for exactly {len(rows)} allowlisted artifacts")


def verify_manifest() -> None:
    rows = read_allowlist()
    validate_allowlist(rows)
    expected_text = manifest_text(rows)
    expected_json = json.dumps({
        "schemaVersion": 1,
        "forkVersion": FORK_VERSION,
        "publicationExecuted": False,
        "runtimeArtifactCount": len(RUNTIME_ARTIFACTS),
        "supportingPomArtifactCount": len(SUPPORTING_ARTIFACTS),
        "totalArtifactCount": len(RUNTIME_ARTIFACTS) + len(SUPPORTING_ARTIFACTS),
        "artifacts": rows,
    }, indent=2, sort_keys=True) + "\n"
    text_path = ROOT / "build/reports/publication-manifest.txt"
    json_path = ROOT / "build/reports/publication-manifest.json"
    if not text_path.is_file() or text_path.read_text(encoding="utf-8") != expected_text:
        fail("text publication manifest is absent or stale; run scripts/create-publication-manifest.sh")
    if not json_path.is_file() or json_path.read_text(encoding="utf-8") != expected_json:
        fail("JSON publication manifest is absent or stale; run scripts/create-publication-manifest.sh")
    print(
        f"PASS: publication manifest contains exactly {len(RUNTIME_ARTIFACTS)} runtime "
        f"and {len(SUPPORTING_ARTIFACTS)} supporting POM artifacts"
    )


def verify_supported_static() -> None:
    expected_roots = [
        ":unibpm-engine-bom",
        ":unibpm-engine-bom-spring-boot-4",
        ":unibpm-engine-spring-boot-4-parent",
        ":unibpm-engine-plugin-spin",
        ":unibpm-engine-spin-dataformat-json-jackson",
        ":unibpm-engine-spin-dataformat-xml-dom-jakarta",
        ":unibpm-engine-plugin-connect",
        ":unibpm-engine-connect-soap-http-client",
        ":unibpm-engine-bpmn-model",
        ":unibpm-engine-spring-boot-starter-4-rest",
        ":unibpm-engine-spring-boot-starter-4-webapp",
        ":camunda-bpm-run-4",
        ":unibpm-engine-keycloak-spring-7",
        ":camunda-external-task-client",
    ]
    roots_path = ROOT / "ci/maven-verify-roots.txt"
    actual_roots = [line for line in roots_path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    errors: list[str] = []
    if actual_roots != expected_roots:
        errors.append(f"verification roots are {actual_roots!r}, expected {expected_roots!r}")

    rows = read_allowlist()
    validate_allowlist(rows)
    def connect_dependencies(root: ET.Element) -> list[tuple[str, str, str, str]]:
        nodes = []
        for dependency in root.findall("m:dependencies/m:dependency", NS):
            group = child_text(dependency, "groupId")
            artifact = child_text(dependency, "artifactId")
            scope = child_text(dependency, "scope", "compile")
            if scope != "test" and "connect" in f"{group}:{artifact}".lower():
                nodes.append((group, artifact, scope, child_text(dependency, "optional", "false")))
        return nodes

    optional_plugin = ("com.unibpm.engine", "unibpm-engine-plugin-connect", "compile", "true")
    core = ("com.unibpm.engine.connect", "unibpm-engine-connect-core", "compile", "false")
    http = ("com.unibpm.engine.connect", "unibpm-engine-connect-http-client", "compile", "false")
    expected = {
        "spring-boot-4-starter/starter": [optional_plugin],
        "connect/http-client": [core],
        "connect/soap-http-client": [http],
        "engine-plugins/connect-plugin": [core],
    }
    baseline_starter = parse_xml(read_at("spring-boot-starter/starter/pom.xml", BASE_REF), "baseline starter")
    if connect_dependencies(baseline_starter) != [("org.camunda.bpm", "camunda-engine-plugin-connect", "compile", "true")]:
        errors.append("the baseline optional Connect declaration differs from the supported starter contract")
    for row in rows:
        if row["kind"] == "runtime":
            module_path = row["module_path"]
            root = parse_xml(read_at(f"{module_path}/pom.xml"), module_path)
            if connect_dependencies(root) != expected.get(module_path, []):
                errors.append(f"unexpected Connect dependencies in supported runtime POM {module_path}")
    if errors:
        fail(errors)
    print("PASS: supported roots and published Connect modules match the approved scope")


def files_at(ref: str | None, suffix: str | None = None) -> list[str]:
    paths = git("ls-tree", "-r", "--name-only", ref).splitlines() if ref else git(
        "ls-files", "--cached", "--others", "--exclude-standard"
    ).splitlines()
    return sorted(path for path in paths if suffix is None or path.endswith(suffix))


DATABASE_RESOURCE_SUFFIXES = {".sql", ".xml", ".json", ".properties", ".yaml", ".yml", ".cfg"}
ACT_TABLE = re.compile(r"(?<![A-Za-z0-9_])ACT_[A-Z0-9_]+(?![A-Za-z0-9_])")
ENGINE_RESOURCES = "engine/src/main/resources/org/camunda/bpm/engine/"
RETIRED_DIALECT = r"(?:db2|mssql|mysql|oracle|mariadb)"
RETIRED_SQL_PATH = re.compile(
    rf"(?:db/(?:create|drop)/activiti\.{RETIRED_DIALECT}\.[^/]+\.sql|"
    rf"db/upgrade/{RETIRED_DIALECT}_[^/]+\.sql|"
    rf"db/liquibase/baseline/liquibase\.{RETIRED_DIALECT}\.[^/]+\.sql)\Z"
)
RETIRED_STATEMENT_ID = re.compile(rf"_(?:{RETIRED_DIALECT}|oracleDb2)\Z")
RELOCATED_DATABASE_RESOURCES = {
    f"spring-boot-4-starter/starter/src/test/resources/{resource}":
        f"spring-boot-starter/starter/src/test/resources/{resource}"
    for resource in (
        "db/sql/insert-history-data.sql",
        "org/camunda/bpm/spring/boot/starter/configuration/impl/createSchema.sql",
    )
}
RETIRED_DATABASE_TEST_RESOURCES = {
    f"spring-boot-starter/starter-qa/integration-test-liquibase/src/test/resources/{resource}"
    for resource in ("application.properties", "logback-test.xml")
}


def read_blobs_at_ref(ref: str, paths: list[str]) -> dict[str, str]:
    """Read many Git blobs in one fail-closed cat-file batch."""
    if not paths:
        return {}
    requests = b"".join(f"{ref}:{path}\n".encode("utf-8") for path in paths)
    result = subprocess.run(
        ["git", "cat-file", "--batch"], cwd=ROOT, input=requests,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode:
        fail(f"git cat-file --batch failed: {result.stderr.decode('utf-8', 'replace').strip()}")

    cursor = 0
    blobs: dict[str, str] = {}
    for path in paths:
        line_end = result.stdout.find(b"\n", cursor)
        if line_end < 0:
            fail(f"git cat-file returned a truncated header for {ref}:{path}")
        header = result.stdout[cursor:line_end].decode("utf-8", "replace")
        cursor = line_end + 1
        parts = header.rsplit(" ", 2)
        if len(parts) != 3 or parts[1] != "blob":
            fail(f"git cat-file could not read blob {ref}:{path}: {header}")
        try:
            size = int(parts[2])
        except ValueError:
            fail(f"git cat-file returned an invalid size for {ref}:{path}: {header}")
        end = cursor + size
        if end >= len(result.stdout) or result.stdout[end:end + 1] != b"\n":
            fail(f"git cat-file returned truncated content for {ref}:{path}")
        blobs[path] = result.stdout[cursor:end].decode("utf-8", "replace")
        cursor = end + 1
    if cursor != len(result.stdout):
        fail("git cat-file returned unexpected trailing output")
    return blobs


def database_resource_inventory(ref: str | None) -> dict[str, str]:
    candidates = []
    for path in files_at(ref):
        lower = path.lower()
        if Path(path).suffix.lower() not in DATABASE_RESOURCE_SUFFIXES:
            continue
        if lower == "pom.xml" or lower.endswith("/pom.xml"):
            continue
        if ref is None and not (ROOT / path).is_file():
            continue
        candidates.append(path)

    if ref:
        contents = read_blobs_at_ref(ref, candidates)
    else:
        contents = {
            path: (ROOT / path).read_text(encoding="utf-8", errors="replace")
            for path in candidates
        }

    inventory: dict[str, str] = {}
    for path in candidates:
        lower = path.lower()
        suffix = Path(path).suffix.lower()
        documentation_or_example = lower.startswith(("docs/", "examples/"))
        all_tracked_sql = suffix == ".sql" and not documentation_or_example
        database_tree = (
            "/db/" in lower
            or lower.startswith("distro/sql-script/src/")
            or "liquibase" in lower
            or "/database-migration/" in lower
            or "/database-schema/" in lower
        )
        contains_act_identifier = bool(ACT_TABLE.search(contents[path]))
        act_resource = contains_act_identifier and not documentation_or_example
        if not (all_tracked_sql or database_tree or act_resource):
            continue

        if suffix == ".sql":
            category = "sql"
        elif suffix == ".xml" and contains_act_identifier:
            category = "xml-act"
        elif "liquibase" in lower:
            category = "liquibase"
        else:
            category = "other"
        inventory[path] = category
    return inventory


def database_resource_paths(ref: str | None) -> set[str]:
    return set(database_resource_inventory(ref))


def write_database_scope_report(inventory: dict[str, str]) -> None:
    counts = {category: 0 for category in ("sql", "xml-act", "liquibase", "other")}
    for category in inventory.values():
        counts[category] += 1
    report = ROOT / "build/reports/database-compatibility-scope.txt"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        "UniBPM database compatibility scope\n"
        f"Baseline: {BASE_REF}\n"
        f"Governed file count: {len(inventory)}\n"
        f"SQL file count: {counts['sql']}\n"
        f"XML/MyBatis ACT_* file count: {counts['xml-act']}\n"
        f"Liquibase resource count: {counts['liquibase']}\n"
        f"Other database resource count: {counts['other']}\n"
        "Paths: repository-relative only\n",
        encoding="utf-8",
    )


def verify_database_resources() -> None:
    before_inventory = database_resource_inventory(BASE_REF)
    before_inventory = {path: category for path, category in before_inventory.items()
                        if path not in RETIRED_DATABASE_TEST_RESOURCES
                        and not (path.startswith(ENGINE_RESOURCES)
                                 and RETIRED_SQL_PATH.fullmatch(path.removeprefix(ENGINE_RESOURCES)))}
    for destination, source in RELOCATED_DATABASE_RESOURCES.items():
        before_inventory[destination] = before_inventory.pop(source)
    after_inventory = database_resource_inventory(None)
    before = set(before_inventory)
    after = set(after_inventory)
    changed_paths = set(git("diff", "--name-only", "--diff-filter=ACDMRTUXB", BASE_REF, "--").splitlines())
    added = sorted(after - before)
    removed = sorted(before - after)
    changed = []
    for path in sorted(before & after):
        if path in RELOCATED_DATABASE_RESOURCES:
            baseline = read_at(RELOCATED_DATABASE_RESOURCES[path], BASE_REF)
            if read_at(path) != baseline:
                changed.append(path)
        elif path == ENGINE_RESOURCES + "db/liquibase/camunda-changelog.xml":
            baseline = read_at(path, BASE_REF)
            expected = re.sub(rf'^  <property name="db\.name" value="{RETIRED_DIALECT}" dbms="{RETIRED_DIALECT}"/>\n',
                              "", baseline, flags=re.M)
            if read_at(path) != expected:
                changed.append(path)
        elif path.startswith(ENGINE_RESOURCES + "impl/mapping/entity/") and path.endswith(".xml"):
            if not retained_database_mapping_matches(path):
                changed.append(path)
        elif path in changed_paths:
            changed.append(path)
    recategorized = sorted(path for path in before & after if before_inventory[path] != after_inventory[path])
    errors: list[str] = []
    if added:
        errors.append("added governed database resources: " + ", ".join(added))
    if removed:
        errors.append("removed/renamed governed database resources: " + ", ".join(removed))
    if changed:
        errors.append("modified governed database resources: " + ", ".join(changed))
    if recategorized:
        errors.append("recategorized governed database resources: " + ", ".join(recategorized))
    if errors:
        fail([f"database compatibility resources changed relative to {BASE_REF}", *errors])
    write_database_scope_report(after_inventory)
    print(f"PASS: {len(after)} governed database resources match the PostgreSQL and H2 baseline policy")


def retained_database_mapping_matches(path: str) -> bool:
    baseline = read_at(path, BASE_REF)
    if path.endswith("/Commons.xml"):
        # PostgreSQL and H2 always took the ordinary string comparison branch.
        baseline = re.sub(
            r'(?ms)^([ ]+)<choose>\n\1  <when test="valueCondition\.findNulledEmptyStrings">.*?'
            r'</when>\n\1  <otherwise>\n(.*?)^\1  </otherwise>\n\1</choose>\n',
            lambda match: "".join(line[4:] for line in match[2].splitlines(keepends=True)),
            baseline,
        )
    if path.endswith("/Authorization.xml"):
        baseline = baseline.replace(
            '.authCheckJoinWithoutOnClauseWithBinding${authCheckMethodSuffix}"',
            '.authCheckJoinWithoutOnClauseWithBinding"',
        )
    expected = parse_xml(baseline, f"{BASE_REF}:{path}")
    for statement in list(expected):
        name = statement.get("id", "")
        if RETIRED_STATEMENT_ID.search(name) and not name.endswith("_postgres_or_db2"):
            expected.remove(statement)
    actual_xml = read_at(path)
    doctype = r"(?m)^<!DOCTYPE\s[^>]+>"
    if re.findall(doctype, actual_xml) != re.findall(doctype, baseline):
        return False
    actual = parse_xml(actual_xml, path)
    for mapping in (expected, actual):
        for element in mapping.iter():
            element.text = (element.text or "").strip()
            element.tail = (element.tail or "").strip()
    return ET.tostring(actual) == ET.tostring(expected)


def compare_extracted(label: str, paths: set[str], extractor) -> None:
    errors = []
    for path in sorted(paths):
        try:
            before_text = read_at(path, BASE_REF)
        except SystemExit:
            before_text = ""
        current_path = ROOT / path
        after_text = current_path.read_text(encoding="utf-8", errors="replace") if current_path.is_file() else ""
        before = extractor(before_text)
        after = extractor(after_text)
        if before != after:
            errors.append(f"{path}: {before!r} -> {after!r}")
    if errors:
        fail([f"{label} changed relative to {BASE_REF}", *errors])
    print(f"PASS: {label} unchanged relative to {BASE_REF}")


def compare_git_grep(label: str, pattern: str, pathspecs: list[str], extractor, path_filter=lambda path: True) -> None:
    def snapshot(ref: str | None) -> dict[str, list[str]]:
        args = ["grep", "-n", "-E", pattern]
        if ref:
            args.append(ref)
        args.extend(["--", *pathspecs])
        output = git_grep(*args[1:])
        values: dict[str, list[str]] = defaultdict(list)
        prefix = f"{ref}:" if ref else ""
        for raw in output.splitlines():
            if prefix and raw.startswith(prefix):
                raw = raw[len(prefix):]
            parts = raw.split(":", 2)
            if len(parts) != 3:
                continue
            path, _, line = parts
            if path_filter(path):
                values[path].extend(extractor(line))
        return dict(values)

    before = snapshot(BASE_REF)
    after = snapshot(None)
    if before != after:
        errors = []
        for path in sorted(set(before) | set(after)):
            if before.get(path) != after.get(path):
                errors.append(f"{path}: {before.get(path, [])!r} -> {after.get(path, [])!r}")
        fail([f"{label} changed relative to {BASE_REF}", *errors])
    print(f"PASS: {label} unchanged relative to {BASE_REF}")


def original_java_path(path: str) -> str:
    relocations = {
        "spring-boot-4-starter/": "spring-boot-starter/",
        "distro/run-4/core/": "distro/run/core/",
        "distro/run-4/modules/example/": "distro/run/modules/example/",
        "distro/run-4/security/": "spring-boot-starter/starter-security/",
    }
    for current, original in relocations.items():
        if path.startswith(current):
            return original + path.removeprefix(current)
    return path


def verify_java_packages() -> None:
    package = re.compile(r"(?m)^\s*package\s+([A-Za-z_][\w.]*)\s*;")
    baseline = set(files_at(BASE_REF, ".java"))
    compare_git_grep(
        "Java package declarations", r"^[[:space:]]*package[[:space:]]+[A-Za-z_][A-Za-z0-9_.]*[[:space:]]*;",
        ["*.java"], lambda line: package.findall(line),
        path_filter=lambda path: path in baseline and not removed_component_path(path)
        and path not in REMOVED_SOURCE_PATHS
    )
    errors = []
    for path in sorted(set(files_at(None, ".java")) - baseline):
        original = original_java_path(path)
        if original != path and original in baseline:
            expected = package.findall(read_at(original, BASE_REF))
        elif path == ("distro/run-4/security/src/test/java/org/camunda/bpm/spring/boot/starter/"
                      "security/oauth2/CamundaOauth2FilterChainsTest.java"):
            expected = ["org.camunda.bpm.spring.boot.starter.security.oauth2"]
        elif path in {
            "qa/test-db-instance-migration/unibpm-724-smoke/MigrationSeed.java",
            "qa/test-db-instance-migration/unibpm-724-smoke/LegacyUpgradeDelegate.java",
            "scripts/tests/fixtures/public-maven/EmbeddedEngineSmokeTest.java",
            "scripts/tests/fixtures/public-maven/EmbeddedExtensionsSmokeTest.java",
            "mybatis/src/test/java/org/unibpm/verification/MyBatisBackportTest.java",
            "spring-boot-4-starter/starter-webapp/src/test/java/org/unibpm/verification/BootRuntimeSmokeTest.java",
            "spring-boot-4-starter/starter-webapp/src/test/java/org/unibpm/verification/CoreRuntimeSmokeTest.java",
            "spring-boot-4-starter/starter-webapp/src/test/java/org/unibpm/verification/PostgresqlUpgradeSmokeTest.java",
            "extensions/keycloak-spring-7/src/test/java/org/unibpm/verification/KeycloakHttpStub.java",
            "extensions/keycloak-spring-7/src/test/java/org/unibpm/verification/KeycloakHttpCompatibilityTest.java",
            "extensions/keycloak-spring-7/src/test/java/org/unibpm/verification/KeycloakRuntimeSmokeTest.java",
        }:
            expected = ["org.unibpm.verification"]
        elif path.startswith("extensions/keycloak-spring-7/src/main/java/org/camunda/bpm/extension/keycloak/"):
            # The imported extension keeps its upstream API packages. Do not permit
            # it to add classes to the engine or Spring integration packages.
            expected = [str(Path(path.split("/src/main/java/", 1)[1]).parent).replace("/", ".")]
        elif path == "clients/java/client/src/it/java/org/camunda/bpm/client/util/EmbeddedClientTestServer.java":
            expected = ["org.camunda.bpm.client.util"]
        else:
            errors.append(f"unapproved new Java source: {path}")
            continue
        if package.findall(read_at(path)) != expected:
            errors.append(f"new Java source has an unexpected package: {path}")
    if errors:
        fail(errors)
    print("PASS: new Boot 4 overrides preserve original packages; verification fixtures are test-only")


def verify_xml_namespaces() -> None:
    uri = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
    model_namespace = re.compile(r"bpmn|dmn|camunda|omg\.org/spec", re.IGNORECASE)

    def extract(text: str) -> list[str]:
        values = (value.rstrip(").,;") for value in uri.findall(text))
        # The upstream model POM descriptions included a support link.
        return sorted(value for value in values
                      if value != "https://camunda.com/contact/" and model_namespace.search(value))

    compare_git_grep(
        "BPMN/DMN XML namespace constants", r"https?://[^[:space:]\"'<>]+",
        ["model-api"], extract
    )


REST_ANNOTATIONS = {"Path", "GET", "POST", "PUT", "DELETE", "OPTIONS", "HEAD", "PATCH", "Produces", "Consumes"}
HTTP_ANNOTATIONS = {"GET", "POST", "PUT", "DELETE", "OPTIONS", "HEAD", "PATCH"}
JAVA_STRING_CONSTANT = re.compile(
    r"(?m)^\s*(?:(?:public|protected|private|static|final)\s+)*String\s+([A-Z][A-Z0-9_]*)\s*=\s*([^;]+);"
)
JAVA_TYPE = re.compile(r"(?m)^\s*(?:(?:public|protected|private|abstract|static|final)\s+)*(?:class|interface)\s+(\w+)")
JAVA_PACKAGE = re.compile(r"(?m)^\s*package\s+([\w.]+)\s*;")
JAVA_IMPORT = re.compile(r"(?m)^\s*import\s+(?!static\s+)([\w.]+)\s*;")
ANNOTATION_LINE = re.compile(r"(?m)^\s*@([A-Za-z_][\w.]*)(?:\(([^\n]*)\))?\s*$")
ANNOTATED_DECLARATION = re.compile(
    r"(?m)(?P<annotations>(?:^\s*@[A-Za-z_][\w.]*(?:\([^\n]*\))?\s*\n)+)"
    r"(?P<declaration>^\s*(?:(?:public|protected|private|abstract|static|final|default|synchronized|native)\s+)*"
    r"(?:(?:[\w.<>,?@\[\]]+)\s+)+(?P<name>\w+)\s*\()"
)


def strip_java_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", lambda match: "\n" * match.group(0).count("\n"), text, flags=re.DOTALL)
    return re.sub(r"(?m)//.*$", "", text)


def split_java_concat(expression: str) -> list[str]:
    parts: list[str] = []
    start = 0
    quoted = False
    escaped = False
    for index, character in enumerate(expression):
        if escaped:
            escaped = False
        elif character == "\\" and quoted:
            escaped = True
        elif character == '"':
            quoted = not quoted
        elif character == "+" and not quoted:
            parts.append(expression[start:index].strip())
            start = index + 1
    parts.append(expression[start:].strip())
    return [part for part in parts if part]


def rest_contract_snapshot(ref: str | None) -> list[str]:
    paths = [
        path for path in files_at(ref, ".java")
        if path.startswith("engine-rest/") and "/src/main/java/" in path
    ]
    sources = {path: strip_java_comments(read_at(path, ref)) for path in paths}
    metadata: dict[str, dict[str, object]] = {}
    simple_classes: dict[str, list[str]] = defaultdict(list)
    for path, source in sources.items():
        package_match = JAVA_PACKAGE.search(source)
        type_match = JAVA_TYPE.search(source)
        if not package_match or not type_match:
            continue
        package = package_match.group(1)
        class_name = type_match.group(1)
        fqcn = f"{package}.{class_name}"
        imports = {item.rsplit(".", 1)[-1]: item for item in JAVA_IMPORT.findall(source)}
        constants = {name: expression.strip() for name, expression in JAVA_STRING_CONSTANT.findall(source)}
        metadata[fqcn] = {
            "path": path,
            "source": source,
            "package": package,
            "class": class_name,
            "type_position": type_match.start(),
            "imports": imports,
            "constants": constants,
        }
        simple_classes[class_name].append(fqcn)

    constant_cache: dict[tuple[str, str], str] = {}
    constant_stack: set[tuple[str, str]] = set()

    def class_reference(context: str, name: str) -> str | None:
        details = metadata[context]
        if name == details["class"]:
            return context
        imports = details["imports"]
        if isinstance(imports, dict) and name in imports:
            return str(imports[name])
        same_package = f"{details['package']}.{name}"
        if same_package in metadata:
            return same_package
        candidates = simple_classes.get(name, [])
        return candidates[0] if len(candidates) == 1 else None

    def resolve_constant(context: str, name: str) -> str:
        key = (context, name)
        if key in constant_cache:
            return constant_cache[key]
        if key in constant_stack:
            fail(f"cyclic REST path constant {context}.{name}")
        constants = metadata[context]["constants"]
        if not isinstance(constants, dict) or name not in constants:
            fail(f"unresolved REST path constant {context}.{name}")
        constant_stack.add(key)
        value = resolve_path_expression(str(constants[name]), context)
        constant_stack.remove(key)
        constant_cache[key] = value
        return value

    def resolve_path_expression(expression: str, context: str) -> str:
        values: list[str] = []
        for term in split_java_concat(expression.strip()):
            if term.startswith('"') and term.endswith('"'):
                try:
                    values.append(json.loads(term))
                except json.JSONDecodeError as exc:
                    fail(f"invalid Java string literal in REST path {term}: {exc}")
            elif re.fullmatch(r"[A-Z][A-Z0-9_]*", term):
                values.append(resolve_constant(context, term))
            else:
                reference = re.fullmatch(r"([A-Za-z_][\w.]*)\.([A-Z][A-Z0-9_]*)", term)
                if not reference:
                    fail(f"unsupported REST @Path expression in {context}: {expression}")
                owner_name, constant_name = reference.groups()
                owner = owner_name if owner_name in metadata else class_reference(context, owner_name)
                if not owner or owner not in metadata:
                    fail(f"unresolved REST path class {owner_name} in {context}: {expression}")
                values.append(resolve_constant(owner, constant_name))
        return "".join(values)

    records: list[str] = []
    for fqcn, details in metadata.items():
        source = str(details["source"])
        type_position = int(details["type_position"])
        class_annotations: dict[str, list[str]] = defaultdict(list)
        for match in ANNOTATION_LINE.finditer(source[:type_position]):
            name = match.group(1).rsplit(".", 1)[-1]
            if name in REST_ANNOTATIONS:
                class_annotations[name].append((match.group(2) or "").strip())
        class_path = ""
        if class_annotations.get("Path"):
            class_path = resolve_path_expression(class_annotations["Path"][-1], fqcn)
            records.append(f"{fqcn}|<resource>|RESOURCE|class={class_path}|method=|resolved={class_path}")

        for match in ANNOTATED_DECLARATION.finditer(source[type_position:]):
            annotations: dict[str, list[str]] = defaultdict(list)
            for annotation in ANNOTATION_LINE.finditer(match.group("annotations")):
                name = annotation.group(1).rsplit(".", 1)[-1]
                if name in REST_ANNOTATIONS:
                    annotations[name].append((annotation.group(2) or "").strip())
            if not annotations:
                continue
            method_path = ""
            if annotations.get("Path"):
                method_path = resolve_path_expression(annotations["Path"][-1], fqcn)
            http_methods = sorted(set(annotations) & HTTP_ANNOTATIONS)
            http = ",".join(http_methods) if http_methods else "SUBRESOURCE"
            resolved = f"{class_path}{method_path}"
            produces = ",".join(annotations.get("Produces", []))
            consumes = ",".join(annotations.get("Consumes", []))
            records.append(
                f"{fqcn}|{match.group('name')}|{http}|class={class_path}|method={method_path}|"
                f"resolved={resolved}|produces={produces}|consumes={consumes}"
            )
    return sorted(records)


def verify_rest_contract() -> None:
    before = rest_contract_snapshot(BASE_REF)
    after = rest_contract_snapshot(None)
    if before != after:
        removed = sorted(set(before) - set(after))
        added = sorted(set(after) - set(before))
        errors = [f"public REST contract changed relative to {BASE_REF}"]
        errors.extend(f"removed: {record}" for record in removed)
        errors.extend(f"added: {record}" for record in added)
        fail(errors)
    print(f"PASS: {len(after)} resolved REST resource/method contract records are unchanged relative to {BASE_REF}")


def verify_no_module_removal() -> None:
    baseline = pom_roots(BASE_REF)
    current_paths = set(pom_paths())
    errors = [f"retired component source is present: {path}" for path in files_at(None)
              if removed_component_path(path) and (ROOT / path).is_file()]
    errors.extend(f"retired component source is present: {path}" for path in REMOVED_SOURCE_PATHS
                  if (ROOT / path).is_file())
    for path, root in pom_roots().items():
        for module in root.findall(".//m:modules/m:module", NS):
            value = (module.text or "").strip()
            module_dir = (ROOT / Path(path).parent / value).resolve()
            if module_dir.is_relative_to(ROOT) and removed_component_path(module_dir.relative_to(ROOT).as_posix()):
                errors.append(f"{path} declares retired module: {value}")
    for path, root in baseline.items():
        if removed_component_path(path):
            continue
        if path not in current_paths or not (ROOT / path).is_file():
            errors.append(f"baseline POM removed: {path}")
        base_dir = Path(path).parent
        for module in root.findall(".//m:modules/m:module", NS):
            value = (module.text or "").strip()
            if not value or "${" in value:
                continue
            module_dir = (ROOT / base_dir / value).resolve()
            try:
                relative_dir = module_dir.relative_to(ROOT)
            except ValueError:
                continue
            if removed_component_path(relative_dir.as_posix()):
                continue
            if not module_dir.is_dir():
                errors.append(f"module directory removed: {relative_dir}")
            if not (module_dir / "pom.xml").is_file():
                errors.append(f"module POM removed: {relative_dir}/pom.xml")
    if errors:
        fail(sorted(set(errors)))
    print("PASS: baseline modules remain outside the approved component removals")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=[
        "verify-version", "version-report", "verify-third-party", "verify-bom",
        "create-manifest", "verify-manifest", "verify-java-packages",
        "verify-xml-namespaces", "verify-rest-contract", "verify-database-resources", "verify-no-module-removal",
        "verify-supported-static",
    ])
    args = parser.parse_args()
    commands = {
        "verify-version": verify_version,
        "version-report": version_report,
        "verify-third-party": verify_third_party,
        "verify-bom": verify_bom,
        "create-manifest": create_manifest,
        "verify-manifest": verify_manifest,
        "verify-java-packages": verify_java_packages,
        "verify-xml-namespaces": verify_xml_namespaces,
        "verify-rest-contract": verify_rest_contract,
        "verify-database-resources": verify_database_resources,
        "verify-no-module-removal": verify_no_module_removal,
        "verify-supported-static": verify_supported_static,
    }
    commands[args.command]()


if __name__ == "__main__":
    main()
