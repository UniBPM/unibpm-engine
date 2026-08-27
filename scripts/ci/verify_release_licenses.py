#!/usr/bin/env python3
"""Fail closed on missing or unapproved supported-runtime SBOM licenses."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


PROHIBITED = re.compile(
    r"(?:AGPL|Affero|SSPL|Server Side Public|Commons Clause|"
    r"Business Source|BUSL|Elastic License)",
    re.IGNORECASE,
)


class LicenseComplianceError(RuntimeError):
    """The SBOM cannot be proven compliant with the accepted license policy."""


def read_approved(path: Path) -> set[str]:
    labels = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not labels:
        raise LicenseComplianceError("approved license policy is empty")
    if len(labels) != len(set(labels)):
        raise LicenseComplianceError("approved license policy contains duplicates")
    prohibited = sorted(label for label in labels if PROHIBITED.search(label))
    if prohibited:
        raise LicenseComplianceError(
            f"approved license policy contains prohibited labels: {prohibited}"
        )
    return set(labels)


def component_license_labels(component: dict[str, object]) -> set[str]:
    choices = component.get("licenses")
    if not isinstance(choices, list) or not choices:
        return set()
    labels: set[str] = set()
    for choice in choices:
        if not isinstance(choice, dict):
            raise LicenseComplianceError("SBOM contains a malformed license choice")
        expression = choice.get("expression")
        license_object = choice.get("license")
        if isinstance(expression, str) and expression.strip():
            labels.add(expression.strip())
            continue
        if not isinstance(license_object, dict):
            raise LicenseComplianceError("SBOM license choice has no license or expression")
        identifier = license_object.get("id")
        name = license_object.get("name")
        label = identifier if isinstance(identifier, str) and identifier.strip() else name
        if not isinstance(label, str) or not label.strip():
            raise LicenseComplianceError("SBOM license object has no usable id or name")
        labels.add(label.strip())
    return labels


def verify(document: object, approved: set[str]) -> tuple[int, set[str]]:
    if not isinstance(document, dict):
        raise LicenseComplianceError("SBOM root must be an object")
    components = document.get("components")
    if not isinstance(components, list) or not components:
        raise LicenseComplianceError("SBOM components array is missing or empty")

    observed: set[str] = set()
    missing: list[str] = []
    for component in components:
        if not isinstance(component, dict):
            raise LicenseComplianceError("SBOM contains a malformed component")
        labels = component_license_labels(component)
        if not labels:
            reference = component.get("purl") or component.get("bom-ref") or "<unknown>"
            missing.append(str(reference))
        observed.update(labels)

    if missing:
        raise LicenseComplianceError(
            f"{len(missing)} SBOM components have no license metadata: {sorted(missing)}"
        )
    prohibited = sorted(label for label in observed if PROHIBITED.search(label))
    if prohibited:
        raise LicenseComplianceError(f"prohibited runtime licenses detected: {prohibited}")
    unapproved = sorted(observed - approved)
    stale = sorted(approved - observed)
    if unapproved or stale:
        raise LicenseComplianceError(
            f"license policy mismatch: unapproved={unapproved} stale_approved={stale}"
        )
    return len(components), observed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("sbom", type=Path)
    parser.add_argument("approved", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()

    try:
        document = json.loads(args.sbom.read_text(encoding="utf-8"))
        approved = read_approved(args.approved)
        component_count, observed = verify(document, approved)
    except (OSError, json.JSONDecodeError, LicenseComplianceError) as exc:
        print(
            f"ERROR: release license compliance is unknown or unsafe: {exc}",
            file=sys.stderr,
        )
        return 1

    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = (
        "UniBPM supported-runtime license compliance\n"
        "Result: SUCCESS\n"
        f"SBOM components reviewed: {component_count}\n"
        f"Approved license labels observed: {len(observed)}\n"
        "Components without license metadata: 0\n"
        "Unapproved license labels: 0\n"
        "Prohibited license labels: 0\n"
    )
    args.report.write_text(report, encoding="utf-8")
    print(
        f"PASS: {component_count} SBOM components use exactly "
        f"{len(observed)} approved license labels"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
