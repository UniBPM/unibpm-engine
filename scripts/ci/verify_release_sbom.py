#!/usr/bin/env python3
"""Validate that the release SBOM describes exactly the supported fork runtime."""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = ROOT / "ci/maven-publication-allowlist.txt"
FORBIDDEN = re.compile(
    r"(?:connect|(?:^|-)cdi(?:-|$)|javaee|ejb|wildfly|jboss|quarkus|"
    r"camunda-bpm-run|external-task-client|enterprise)",
    re.IGNORECASE,
)


def fork_owned(group: str) -> bool:
    return (
        group == "org.camunda.bpm"
        or group.startswith("org.camunda.bpm.")
        or group in {"org.camunda.commons", "org.camunda.spin"}
    )


def expected_runtime() -> set[tuple[str, str, str]]:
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
    if len(expected) != 24:
        raise SystemExit(f"expected 24 runtime allowlist coordinates, found {len(expected)}")
    return expected


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_release_sbom.py SBOM.json")
    document = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if document.get("bomFormat") != "CycloneDX" or document.get("specVersion") != "1.6":
        raise SystemExit("SBOM is not CycloneDX JSON schema version 1.6")
    components = document.get("components")
    if not isinstance(components, list):
        raise SystemExit("SBOM components array is missing")

    expected = expected_runtime()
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
        if fork_owned(group):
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

    jakarta_components = [
        component
        for component in components
        if component.get("group") == "org.camunda.bpm.webapp"
        and component.get("name") == "camunda-webapp-jakarta"
    ]
    if len(jakarta_components) != 1:
        raise SystemExit("SBOM must contain exactly one Jakarta Webapp classes component")
    purl = jakarta_components[0].get("purl", "")
    if not isinstance(purl, str) or "classifier=classes" not in purl:
        raise SystemExit("Jakarta Webapp SBOM component is not the required classes classifier")

    print(
        f"PASS: CycloneDX SBOM contains all {len(expected)} supported fork runtime "
        "coordinates and no unsupported fork module"
    )


if __name__ == "__main__":
    main()
