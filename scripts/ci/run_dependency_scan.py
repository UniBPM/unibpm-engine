#!/usr/bin/env python3
"""Enforce the release severity policy on a pinned OSV scan of a runtime SBOM."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, NamedTuple


ROOT = Path(__file__).resolve().parents[2]
SCANNER_NAME = "OSV-Scanner"
SCANNER_VERSION = "2.4.0"
RELEASE_BASE_URL = (
    "https://github.com/google/osv-scanner/releases/download/v2.4.0"
)
CHECKSUM_MANIFEST = ROOT / "ci/osv-scanner-2.4.0.sha256"
# SHA-256 published by GitHub for the v2.4.0 osv-scanner_SHA256SUMS asset.
CHECKSUM_MANIFEST_SHA256 = (
    "9d6fff9bac4d77269c8b04a1b74b72cd087842106abd11d8e0426ab07b2dd441"
)
DEFAULT_SBOM = ROOT / "build/reports/unibpm-public-maven-sbom.cdx.json"
INTERNAL_SBOM = ROOT / "build/reports/unibpm-release-sbom.cdx.json"
DEFAULT_OUTPUT_DIRECTORY = ROOT / "build/reports"
DEFAULT_SCANNER_DIRECTORY = ROOT / "build/tools/osv-scanner-2.4.0"
RAW_RESULT_NAME = "fork-dependency-scan-osv.json"
SUMMARY_NAME = "fork-dependency-scan-summary.txt"
TRIAGE_NAME = "fork-dependency-scan-triage.json"
EXCEPTIONS_PATH = ROOT / "ci/dependency-scan-exceptions.json"
EXCEPTION_APPROVAL = "DEPENDENCY_SCAN_EXCEPTION_APPROVAL"
SCOPES = {None: "maven", "maven": "run4", "npm": "webapp"}
SEVERITIES = ("Critical", "High", "Medium", "Low", "Unknown")
VENDOR_SEVERITIES = {"CRITICAL": "Critical", "HIGH": "High", "MODERATE": "Medium", "MEDIUM": "Medium", "LOW": "Low"}
ADVISORY_PATTERN = re.compile(r"(?:CVE-\d{4}-\d{4,}|GHSA-[a-z0-9]{4}(?:-[a-z0-9]{4}){2})")
VERSION_PATTERN = re.compile(r"^osv-scanner version: ([0-9]+\.[0-9]+\.[0-9]+)$")


class OperationalError(RuntimeError):
    """An integrity, input, scanner, network, or output failure."""


class Finding(NamedTuple):
    ecosystem: str
    package: str
    version: str
    advisories: tuple[str, ...]
    severity: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def platform_asset_name() -> str:
    operating_system = platform.system().lower()
    machine = platform.machine().lower()
    system_name = {"linux": "linux", "darwin": "darwin"}.get(operating_system)
    architecture = {
        "x86_64": "amd64",
        "amd64": "amd64",
        "aarch64": "arm64",
        "arm64": "arm64",
    }.get(machine)
    if system_name is None or architecture is None:
        raise OperationalError(
            f"OSV-Scanner 2.4.0 has no approved asset for {operating_system}/{machine}"
        )
    return f"osv-scanner_{system_name}_{architecture}"


def expected_asset_checksum(asset_name: str) -> str:
    if not CHECKSUM_MANIFEST.is_file():
        raise OperationalError("the pinned OSV checksum manifest is absent")
    if sha256_file(CHECKSUM_MANIFEST) != CHECKSUM_MANIFEST_SHA256:
        raise OperationalError("the pinned OSV checksum manifest failed integrity verification")

    expected: str | None = None
    for line in CHECKSUM_MANIFEST.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9_.-]+)", line)
        if match is None:
            raise OperationalError("the pinned OSV checksum manifest is malformed")
        if match.group(2) == asset_name:
            if expected is not None:
                raise OperationalError("the pinned OSV checksum manifest is ambiguous")
            expected = match.group(1)
    if expected is None:
        raise OperationalError(f"no pinned checksum exists for {asset_name}")
    return expected


def verify_downloaded_asset(binary: Path, asset_name: str) -> None:
    expected = expected_asset_checksum(asset_name)
    if not binary.is_file() or sha256_file(binary) != expected:
        raise OperationalError("the downloaded OSV-Scanner binary failed SHA-256 verification")


def download_scanner(destination_directory: Path) -> Path:
    asset_name = platform_asset_name()
    # Verify the committed official manifest before making the network request.
    expected_asset_checksum(asset_name)
    destination_directory.mkdir(parents=True, exist_ok=True)
    destination = destination_directory / asset_name
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{asset_name}.", dir=destination_directory, delete=False
        ) as output:
            temporary = Path(output.name)
            request = urllib.request.Request(
                f"{RELEASE_BASE_URL}/{asset_name}",
                headers={"User-Agent": "UniBPM-CI"},
            )
            with urllib.request.urlopen(request, timeout=90) as response:
                shutil.copyfileobj(response, output, length=1024 * 1024)
        verify_downloaded_asset(temporary, asset_name)
        temporary.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
        os.replace(temporary, destination)
        return destination
    except (OSError, urllib.error.URLError, TimeoutError) as error:
        raise OperationalError("the pinned OSV-Scanner binary download failed") from error
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def scanner_version(scanner: Path) -> str:
    try:
        result = subprocess.run(
            [str(scanner), "--version"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise OperationalError("OSV-Scanner could not execute") from error
    if result.returncode != 0:
        raise OperationalError("OSV-Scanner version verification failed")
    first_line = result.stdout.splitlines()[0] if result.stdout.splitlines() else ""
    match = VERSION_PATTERN.fullmatch(first_line)
    if match is None or match.group(1) != SCANNER_VERSION:
        raise OperationalError("OSV-Scanner did not report the pinned version 2.4.0")
    return match.group(1)


def validate_sbom(path: Path, ecosystem: str = "maven", archive_sha256: str | None = None) -> int:
    if not path.is_file() or path.stat().st_size == 0:
        raise OperationalError("the fork publication dependency-exposure SBOM is absent")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise OperationalError("the fork publication dependency-exposure SBOM is malformed") from error
    if not isinstance(payload, dict) or payload.get("bomFormat") != "CycloneDX":
        raise OperationalError("the dependency scan input is not a CycloneDX SBOM")
    if archive_sha256:
        try:
            hashes = payload["metadata"]["component"]["hashes"]
        except (KeyError, TypeError) as error:
            raise OperationalError("the public Maven SBOM is missing the verified ZIP digest") from error
        if not isinstance(hashes, list) or {"alg": "SHA-256", "content": archive_sha256} not in hashes:
            raise OperationalError("the public Maven SBOM does not match the verified ZIP")
    components = payload.get("components")
    if not isinstance(components, list):
        raise OperationalError("the CycloneDX SBOM has no component list")

    relevant_components = 0
    for component in components:
        if not isinstance(component, dict):
            raise OperationalError("the CycloneDX SBOM contains a malformed component")
        purl = component.get("purl")
        if isinstance(purl, str) and purl.startswith(f"pkg:{ecosystem}/"):
            if not all(
                isinstance(component.get(field), str) and component[field]
                for field in ("name", "version")
            ):
                raise OperationalError(f"a {ecosystem} SBOM component lacks identity metadata")
            relevant_components += 1
    if relevant_components == 0:
        label = "Maven" if ecosystem == "maven" else ecosystem
        raise OperationalError(f"the CycloneDX SBOM contains zero relevant {label} components")
    return relevant_components


def severity_bucket(value: Any) -> str:
    if type(value) not in (int, float, str):
        return "Unknown"
    try:
        score = float(value)
    except (OverflowError, ValueError):
        return "Unknown"
    if not math.isfinite(score) or score < 0.0 or score > 10.0:
        return "Unknown"
    if score >= 9.0:
        return "Critical"
    if score >= 7.0:
        return "High"
    if score >= 4.0:
        return "Medium"
    return "Low"


def identified(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def finding_severity(group: dict, vulnerabilities: list[dict]) -> str:
    ratings = {severity_bucket(group.get("max_severity"))}
    for vulnerability in vulnerabilities:
        database = vulnerability.get("database_specific", {})
        severity = database.get("severity") if isinstance(database, dict) else None
        if isinstance(severity, str) and severity.upper() in VENDOR_SEVERITIES:
            ratings.add(VENDOR_SEVERITIES[severity.upper()])
        scored = vulnerability.get("severity", [])
        affected = vulnerability.get("affected", [])
        if not isinstance(scored, list) or not isinstance(affected, list):
            raise OperationalError("OSV-Scanner JSON contains malformed advisory severity data")
        for item in affected:
            if not isinstance(item, dict) or not isinstance(item.get("severity", []), list):
                raise OperationalError("OSV-Scanner JSON contains malformed affected-package severity data")
            # OSV 2.4.0 does not include these additional vectors in max_severity.
            if any(vector not in scored for vector in item.get("severity", [])):
                ratings.add("Unknown")
    if "Critical" in ratings:
        return "Critical"
    if "Unknown" in ratings:
        return "Unknown"
    return min(ratings, key=SEVERITIES.index)


def parse_result(path: Path) -> list[Finding]:
    if not path.is_file() or path.stat().st_size == 0:
        raise OperationalError("OSV-Scanner did not produce a machine-readable result")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise OperationalError("OSV-Scanner output cannot be parsed as JSON") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise OperationalError("OSV-Scanner JSON has an unexpected result shape")

    findings = []
    for result in payload["results"]:
        if not isinstance(result, dict) or not isinstance(result.get("packages"), list):
            raise OperationalError("OSV-Scanner JSON contains a malformed result")
        for package in result["packages"]:
            if not isinstance(package, dict):
                raise OperationalError("OSV-Scanner JSON contains a malformed package")
            vulnerabilities = package.get("vulnerabilities", [])
            groups = package.get("groups", [])
            if not isinstance(vulnerabilities, list) or not isinstance(groups, list):
                raise OperationalError("OSV-Scanner JSON contains malformed findings")
            identity = package.get("package")
            fields = ("ecosystem", "name", "version")
            if not isinstance(identity, dict) or not all(identified(identity.get(key)) for key in fields):
                raise OperationalError("OSV-Scanner JSON contains an unidentified package")
            advisories = {}
            for vulnerability in vulnerabilities:
                if not isinstance(vulnerability, dict) or not identified(vulnerability.get("id")):
                    raise OperationalError("OSV-Scanner JSON contains an unidentified advisory")
                if vulnerability["id"] in advisories:
                    raise OperationalError("OSV-Scanner JSON contains a duplicate advisory")
                advisories[vulnerability["id"]] = vulnerability
            grouped = set()
            for group in groups:
                if not isinstance(group, dict):
                    raise OperationalError("OSV-Scanner JSON contains a malformed finding group")
                ids = group.get("ids")
                aliases = group.get("aliases", [])
                if (not isinstance(ids, list) or not ids or not isinstance(aliases, list)
                        or not all(identified(value) for value in ids + aliases)):
                    raise OperationalError("OSV-Scanner JSON contains an unidentified finding group")
                if len(ids) != len(set(ids)) or grouped.intersection(ids) or set(ids) - advisories.keys():
                    raise OperationalError("OSV-Scanner returned invalid or overlapping severity groups")
                grouped.update(ids)
                findings.append(Finding(
                    identity["ecosystem"].lower(), identity["name"], identity["version"],
                    tuple(sorted(set(ids + aliases))), finding_severity(group, [advisories[key] for key in ids]),
                ))
            if grouped != advisories.keys():
                raise OperationalError("OSV-Scanner severity groups do not cover the reported advisories")
    return findings


def approved_exceptions(path: Path, today: date) -> dict[tuple[str, ...], str]:
    try:
        contents = path.read_bytes()
        entries = json.loads(contents)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise OperationalError("dependency scan exception registry cannot be read") from error
    if not isinstance(entries, list):
        raise OperationalError("dependency scan exception registry must contain a list")
    approval = os.environ.get(EXCEPTION_APPROVAL, "")
    approved = False
    if approval and os.environ.get("CI_COMMIT_REF_PROTECTED") == "true":
        if not re.fullmatch(r"[a-f0-9]{40}:[a-f0-9]{64}", approval):
            raise OperationalError("dependency scan approval must identify the candidate and registry digest")
        commit, digest = approval.split(":")
        if commit == os.environ.get("CI_COMMIT_SHA"):
            if digest != hashlib.sha256(contents).hexdigest():
                raise OperationalError("approved dependency scan exception registry digest does not match")
            try:
                actual = subprocess.check_output(
                    ["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, text=True,
                    stderr=subprocess.DEVNULL, timeout=30,
                ).strip()
            except (OSError, subprocess.SubprocessError) as error:
                raise OperationalError("dependency scan could not verify the checked-out candidate") from error
            if actual != commit:
                raise OperationalError("dependency scan approval does not match the checked-out candidate")
            approved = True
    identity_fields = ("scope", "ecosystem", "package", "version", "advisory")
    required_fields = (*identity_fields, "kind", "reason")
    allowed = {}
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict) or not all(identified(entry.get(field)) for field in required_fields):
            raise OperationalError("dependency scan exception registry has an incomplete entry")
        kind = entry["kind"]
        if (entry["scope"] not in SCOPES.values() or entry["ecosystem"] not in {"maven", "npm"}
                or not ADVISORY_PATTERN.fullmatch(entry["advisory"])
                or any("*" in entry[field] for field in identity_fields)
                or kind not in {"backport", "risk-acceptance"}):
            raise OperationalError("dependency scan exception registry has an invalid entry")
        if kind == "backport":
            if (not all(identified(entry.get(field)) for field in ("patch", "patchSha256", "verification"))
                    or not re.fullmatch(r"[a-f0-9]{64}", entry["patchSha256"])):
                raise OperationalError("a backport exception requires the applied patch hash and verifying test")
        key = tuple(entry[field] for field in identity_fields)
        if key in seen:
            raise OperationalError("dependency scan exception registry has a duplicate entry")
        seen.add(key)
        if "approval" in entry and entry["approval"] is None and "expires" in entry and entry["expires"] is None:
            # A proposed exception records review evidence without granting a waiver.
            continue
        if not identified(entry.get("approval")) or not identified(entry.get("expires")):
            raise OperationalError("dependency scan exception requires an approval reference and expiry")
        try:
            expires = date.fromisoformat(entry["expires"])
        except ValueError as error:
            raise OperationalError("dependency scan exception expiry must be an ISO date") from error
        if approved and today <= expires:
            if kind == "backport":
                try:
                    patch = (ROOT / entry["patch"]).resolve()
                    matches = (patch.is_relative_to(ROOT.resolve()) and patch.is_file()
                               and sha256_file(patch) == entry["patchSha256"])
                except (OSError, RuntimeError) as error:
                    raise OperationalError("the approved backport patch cannot be verified") from error
                if not matches:
                    raise OperationalError("the approved backport patch digest does not match")
            allowed[key] = entry["approval"]
    return allowed


def triage_findings(findings: list[Finding], scope: str, exceptions: dict[tuple[str, ...], str]) -> list[dict]:
    triage = []
    for finding in findings:
        entry = finding._asdict()
        severity = finding.severity
        if severity == "High":
            identity = (scope, finding.ecosystem, finding.package, finding.version)
            advisory_ids = tuple(advisory for advisory in finding.advisories if advisory.startswith("CVE-"))
            advisory_ids = advisory_ids or finding.advisories
            approvals = [exceptions.get((*identity, advisory)) for advisory in advisory_ids]
            approvals = sorted(set(approvals)) if approvals and all(approvals) else []
            entry["action"] = "APPROVED_EXCEPTION" if approvals else "BLOCK_RELEASE"
            if approvals:
                entry["approvals"] = approvals
        elif severity in {"Critical", "Unknown"}:
            entry["action"] = "BLOCK_RELEASE"
        elif severity == "Medium":
            entry["action"] = "REGISTER_DEFECT"
        else:
            entry["action"] = "INFORMATION"
        triage.append(entry)
    return triage


def run_scan(scanner: Path, sbom: Path, raw_result: Path, *, offline: bool = False) -> int:
    raw_result.parent.mkdir(parents=True, exist_ok=True)
    raw_result.unlink(missing_ok=True)
    command = [
        str(scanner),
        "scan",
        "source",
        "--format=json",
        "--verbosity=error",
        f"--output-file={raw_result}",
        f"--lockfile={sbom}",
        f"--config={ROOT / 'ci/osv-release-scan.toml'}",
    ]
    if offline:
        command.extend(("--offline", "--download-offline-databases"))
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=900,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise OperationalError("OSV-Scanner could not execute correctly") from error
    # Official v2 contract: 0 is clean, 1 is findings. Every other code is an
    # operational/result error for this job and must fail closed.
    if result.returncode not in (0, 1):
        raise OperationalError(
            f"OSV-Scanner failed operationally with exit code {result.returncode}"
        )
    if result.stderr.strip():
        raise OperationalError("OSV-Scanner reported an error while scanning the SBOM")
    return result.returncode


def write_summary(
    path: Path,
    version: str,
    scan_time: str,
    sbom: Path,
    component_count: int,
    counts: dict[str, int],
    blocked: int,
    policy_error: str | None,
    internal_inventory: bool,
) -> None:
    try:
        display_sbom = sbom.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        display_sbom = str(sbom.resolve())
    lines = [
        "FORK PUBLICATION DEPENDENCY-EXPOSURE SBOM dependency scan",
        f"Scanner: {SCANNER_NAME}",
        f"Version: {version}",
        f"Scan time: {scan_time}",
        f"SBOM: {display_sbom}",
        f"Components scanned: {component_count}",
        f"Critical: {counts['Critical']}",
        f"High: {counts['High']}",
        f"Medium: {counts['Medium']}",
        f"Low: {counts['Low']}",
        f"Unknown: {counts['Unknown']}",
        "Policy: INTERNAL_INVENTORY" if internal_inventory else "Policy: BLOCK_CRITICAL_HIGH_AND_UNCLASSIFIED",
        f"Blocking findings: {blocked}",
        "Scanner operational failures fail closed: YES",
    ]
    if policy_error:
        lines.append(f"Policy error: {policy_error}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def execute(
    scanner: Path, sbom: Path, output_directory: Path, *, offline_ecosystem: str | None = None,
    internal_inventory: bool = False, public_archive: Path | None = None,
) -> int:
    for name in (SUMMARY_NAME, TRIAGE_NAME, RAW_RESULT_NAME):
        (output_directory / name).unlink(missing_ok=True)
    archive_sha256 = sha256_file(public_archive) if public_archive else None
    component_count = validate_sbom(sbom, offline_ecosystem or "maven",
                                    archive_sha256 if offline_ecosystem is None else None)
    version = scanner_version(scanner)
    raw_result = output_directory / RAW_RESULT_NAME
    exit_code = run_scan(scanner, sbom, raw_result, offline=offline_ecosystem is not None)
    findings = parse_result(raw_result)
    if exit_code == 0 and findings:
        raise OperationalError("OSV-Scanner exit code and findings are inconsistent")
    if exit_code == 1 and not findings:
        raise OperationalError("OSV-Scanner reported findings without parseable finding groups")

    now = datetime.now(timezone.utc)
    scan_time = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    scope = SCOPES[offline_ecosystem]
    policy_error = None
    try:
        exceptions = {} if internal_inventory else approved_exceptions(EXCEPTIONS_PATH, now.date())
    except OperationalError as error:
        exceptions = {}
        policy_error = str(error)
    triage = triage_findings(findings, scope, exceptions)
    counts = {severity: 0 for severity in SEVERITIES}
    for finding in findings:
        counts[finding.severity] += 1
    blocked = sum(entry["action"] == "BLOCK_RELEASE" for entry in triage)
    output_directory.mkdir(parents=True, exist_ok=True)
    (output_directory / TRIAGE_NAME).write_text(json.dumps({
        "scope": "internal" if internal_inventory else scope, "sbomSha256": sha256_file(sbom),
        "findings": triage, "policyError": policy_error, "blockingFindings": blocked,
        "publicZipSha256": archive_sha256,
    }, indent=2) + "\n", encoding="utf-8")
    write_summary(
        output_directory / SUMMARY_NAME,
        version,
        scan_time,
        sbom,
        component_count,
        counts,
        blocked,
        policy_error,
        internal_inventory,
    )
    if policy_error:
        raise OperationalError(policy_error)
    return blocked


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Enforce the release dependency policy on a pinned OSV scan of an SBOM"
    )
    parser.add_argument("--sbom", type=Path)
    parser.add_argument("--public-archive", type=Path, help="associate the scan result with the verified release ZIP")
    parser.add_argument("--output-directory", type=Path, default=DEFAULT_OUTPUT_DIRECTORY)
    parser.add_argument("--offline-ecosystem", choices=("maven", "npm"),
                        help="match packages against the ecosystem's public offline advisory database")
    parser.add_argument("--internal-inventory", action="store_true",
                        help="report findings for the internal Boot 3 and Boot 4 inventory")
    parser.add_argument(
        "--scanner",
        type=Path,
        help="use a pre-supplied scanner (deterministic tests only)",
    )
    return parser.parse_args()


def main() -> int:
    arguments = parse_args()
    try:
        if (arguments.internal_inventory and os.environ.get("CI_COMMIT_REF_PROTECTED") == "true"
                and re.fullmatch(r"7\.25\.[0-9]+", os.environ.get("CI_COMMIT_TAG", ""))):
            raise OperationalError("the public release tag requires the release dependency policy")
        scanner = arguments.scanner or download_scanner(DEFAULT_SCANNER_DIRECTORY)
        sbom = arguments.sbom or (INTERNAL_SBOM if arguments.internal_inventory else DEFAULT_SBOM)
        blocked = execute(
            scanner.resolve(), sbom.resolve(), arguments.output_directory.resolve(),
            offline_ecosystem=arguments.offline_ecosystem,
            internal_inventory=arguments.internal_inventory,
            public_archive=arguments.public_archive,
        )
    except (OSError, OperationalError) as error:
        print(f"ERROR: dependency scan failed closed: {error}", file=sys.stderr)
        return 1
    if arguments.internal_inventory:
        print(f"PASS: collected the internal dependency inventory. See {TRIAGE_NAME}.")
        return 0
    if blocked:
        print(f"ERROR: dependency policy blocked release with {blocked} finding(s). See {TRIAGE_NAME}.",
              file=sys.stderr)
        return 1
    print(f"PASS: dependency scan satisfied the release policy. See {TRIAGE_NAME}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
