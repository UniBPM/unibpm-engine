#!/usr/bin/env python3
"""Validate that the release SBOM describes exactly the supported fork runtime."""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = ROOT / "ci/maven-publication-allowlist.txt"
PUBLIC_MAP = ROOT / "ci/public-maven-coordinate-map.txt"
FORBIDDEN = re.compile(
    r"(?:(?:^|-)cdi(?:-|$)|javaee|ejb|wildfly|jboss|quarkus|"
    r"camunda-bpm-run|external-task-client|enterprise)",
    re.IGNORECASE,
)


def fork_owned(group: str) -> bool:
    return (
        group == "org.camunda.bpm"
        or group.startswith("org.camunda.bpm.")
        or group in {"org.camunda.commons", "org.camunda.connect", "org.camunda.spin"}
    )


def expected_runtime(public: bool = False) -> set[tuple[str, str, str]]:
    lines = [
        line
        for line in ALLOWLIST.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    rows = list(csv.DictReader(lines, delimiter="|"))
    expected = {
        (row["group_id"], row["artifact_id"], row["version"])
        for row in rows
        if row["kind"] == "runtime"
    }
    if len(expected) != 31:
        raise SystemExit(f"expected 31 runtime allowlist coordinates, found {len(expected)}")
    if public:
        coordinate_map = csv.DictReader(
            (line for line in PUBLIC_MAP.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")),
            delimiter="|",
        )
        public_coordinates = {
            (row["source_group_id"], row["source_artifact_id"]):
            (row["target_group_id"], row["target_artifact_id"])
            for row in coordinate_map if row["scope"] in {"shared", "boot4"}
        }
        expected = {
            (*public_coordinates[coordinate[:2]], coordinate[2])
            for coordinate in expected if coordinate[:2] in public_coordinates
        }
    return expected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sbom", type=Path)
    parser.add_argument("--public", action="store_true")
    args = parser.parse_args()
    document = json.loads(args.sbom.read_text(encoding="utf-8"))
    if document.get("bomFormat") != "CycloneDX" or document.get("specVersion") != "1.6":
        raise SystemExit("SBOM is not CycloneDX JSON schema version 1.6")
    components = document.get("components")
    if not isinstance(components, list):
        raise SystemExit("SBOM components array is missing")

    expected = expected_runtime(args.public)
    actual: set[tuple[str, str, str]] = set()
    forbidden: list[str] = []
    for component in components:
        if not isinstance(component, dict):
            raise SystemExit("SBOM contains a malformed component")
        group = component.get("group", "")
        name = component.get("name", "")
        version = component.get("version", "")
        if not all(isinstance(value, str) for value in (group, name, version)):
            raise SystemExit("SBOM component coordinates have an invalid type")
        if fork_owned(group) or group == "com.unibpm.engine" or group.startswith("com.unibpm.engine."):
            coordinate = (group, name, version)
            actual.add(coordinate)
            if FORBIDDEN.search(name):
                forbidden.append(f"{group}:{name}:{version}")

    missing = expected - actual
    extra = actual - expected
    if missing or extra or forbidden:
        raise SystemExit(
            f"unsupported SBOM fork surface: missing={sorted(missing)} "
            f"extra={sorted(extra)} forbidden={sorted(forbidden)}"
        )

    webapp = ("com.unibpm.engine.webapp", "unibpm-engine-webapp-jakarta-classes") if args.public else (
        "org.camunda.bpm.webapp", "camunda-webapp-jakarta",
    )
    jakarta_components = [
        component
        for component in components
        if (component.get("group"), component.get("name")) == webapp
    ]
    if len(jakarta_components) != 1:
        raise SystemExit("SBOM must contain exactly one Jakarta Webapp classes component")
    purl = jakarta_components[0].get("purl", "")
    if not isinstance(purl, str) or not purl:
        raise SystemExit("Jakarta Webapp SBOM component has no package URL")
    if args.public and "classifier=" in purl:
        raise SystemExit("public Jakarta Webapp SBOM component must use the primary JAR")
    if not args.public and "classifier=classes" not in purl:
        raise SystemExit("Jakarta Webapp SBOM component is not the required classes classifier")

    print(
        f"PASS: CycloneDX SBOM contains all {len(expected)} supported fork runtime "
        "coordinates and no unsupported fork module"
    )


if __name__ == "__main__":
    main()
