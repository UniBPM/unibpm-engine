#!/usr/bin/env python3
"""Run the pinned, report-only OSV scan for the fork publication SBOM."""

from __future__ import annotations

import argparse
import hashlib
import json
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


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
DEFAULT_SBOM = ROOT / "build/reports/unibpm-release-sbom.cdx.json"
DEFAULT_OUTPUT_DIRECTORY = ROOT / "build/reports"
DEFAULT_SCANNER_DIRECTORY = ROOT / "build/tools/osv-scanner-2.4.0"
RAW_RESULT_NAME = "fork-dependency-scan-osv.json"
SUMMARY_NAME = "fork-dependency-scan-summary.txt"
VERSION_PATTERN = re.compile(r"^osv-scanner version: ([0-9]+\.[0-9]+\.[0-9]+)$")


class OperationalError(RuntimeError):
    """An integrity, input, scanner, network, or output failure."""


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


def validate_sbom(path: Path, ecosystem: str = "maven") -> int:
    if not path.is_file() or path.stat().st_size == 0:
        raise OperationalError("the fork publication dependency-exposure SBOM is absent")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise OperationalError("the fork publication dependency-exposure SBOM is malformed") from error
    if not isinstance(payload, dict) or payload.get("bomFormat") != "CycloneDX":
        raise OperationalError("the dependency scan input is not a CycloneDX SBOM")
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
    try:
        score = float(value)
    except (TypeError, ValueError):
        return "Unknown"
    if score < 0.0 or score > 10.0:
        return "Unknown"
    if score >= 9.0:
        return "Critical"
    if score >= 7.0:
        return "High"
    if score >= 4.0:
        return "Medium"
    if score > 0.0:
        return "Low"
    return "Unknown"


def parse_result(path: Path) -> dict[str, int]:
    if not path.is_file() or path.stat().st_size == 0:
        raise OperationalError("OSV-Scanner did not produce a machine-readable result")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise OperationalError("OSV-Scanner output cannot be parsed as JSON") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise OperationalError("OSV-Scanner JSON has an unexpected result shape")

    counts = {name: 0 for name in ("Critical", "High", "Medium", "Low", "Unknown")}
    for result in payload["results"]:
        if not isinstance(result, dict) or not isinstance(result.get("packages", []), list):
            raise OperationalError("OSV-Scanner JSON contains a malformed result")
        for package in result.get("packages", []):
            if not isinstance(package, dict):
                raise OperationalError("OSV-Scanner JSON contains a malformed package")
            vulnerabilities = package.get("vulnerabilities", [])
            groups = package.get("groups", [])
            if not isinstance(vulnerabilities, list) or not isinstance(groups, list):
                raise OperationalError("OSV-Scanner JSON contains malformed findings")
            if vulnerabilities and not groups:
                raise OperationalError("OSV-Scanner findings are missing severity groups")
            for group in groups:
                if not isinstance(group, dict) or not isinstance(group.get("ids"), list):
                    raise OperationalError("OSV-Scanner JSON contains a malformed finding group")
                if not group["ids"]:
                    raise OperationalError("OSV-Scanner JSON contains an unidentified finding group")
                counts[severity_bucket(group.get("max_severity"))] += 1
    return counts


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
    return result.returncode


def write_summary(
    path: Path,
    version: str,
    scan_time: str,
    sbom: Path,
    component_count: int,
    counts: dict[str, int],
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
        "Policy: REPORT_ONLY_FOR_FINDINGS",
        "Scanner operational failures fail closed: YES",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def execute(
    scanner: Path, sbom: Path, output_directory: Path, *, offline_ecosystem: str | None = None,
) -> dict[str, int]:
    component_count = validate_sbom(sbom, offline_ecosystem or "maven")
    version = scanner_version(scanner)
    raw_result = output_directory / RAW_RESULT_NAME
    exit_code = run_scan(scanner, sbom, raw_result, offline=offline_ecosystem is not None)
    counts = parse_result(raw_result)
    finding_count = sum(counts.values())
    if exit_code == 0 and finding_count != 0:
        raise OperationalError("OSV-Scanner exit code and findings are inconsistent")
    if exit_code == 1 and finding_count == 0:
        raise OperationalError("OSV-Scanner reported findings without parseable finding groups")

    scan_time = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )
    output_directory.mkdir(parents=True, exist_ok=True)
    write_summary(
        output_directory / SUMMARY_NAME,
        version,
        scan_time,
        sbom,
        component_count,
        counts,
    )
    return counts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the pinned report-only OSV scan for a release SBOM"
    )
    parser.add_argument("--sbom", type=Path, default=DEFAULT_SBOM)
    parser.add_argument("--output-directory", type=Path, default=DEFAULT_OUTPUT_DIRECTORY)
    parser.add_argument("--offline-ecosystem", choices=("maven", "npm"),
                        help="match packages against the ecosystem's public offline advisory database")
    parser.add_argument(
        "--scanner",
        type=Path,
        help="use a pre-supplied scanner (deterministic tests only)",
    )
    return parser.parse_args()


def main() -> int:
    arguments = parse_args()
    try:
        scanner = arguments.scanner or download_scanner(DEFAULT_SCANNER_DIRECTORY)
        counts = execute(
            scanner.resolve(), arguments.sbom.resolve(), arguments.output_directory.resolve(),
            offline_ecosystem=arguments.offline_ecosystem,
        )
    except OperationalError as error:
        print(f"ERROR: dependency scan failed closed: {error}", file=sys.stderr)
        return 1
    print(
        "PASS: OSV-Scanner completed; findings are report-only "
        f"(Critical={counts['Critical']}, High={counts['High']}, "
        f"Medium={counts['Medium']}, Low={counts['Low']}, Unknown={counts['Unknown']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
