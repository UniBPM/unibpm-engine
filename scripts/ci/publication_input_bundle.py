#!/usr/bin/env python3
"""Move exact allowlisted runtime build outputs between isolated CI jobs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import tarfile
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = ROOT / "ci/maven-publication-allowlist.txt"
REPORT_DIR = ROOT / "build/reports"
ARCHIVE = REPORT_DIR / "publication-inputs.tar.gz"
MANIFEST = REPORT_DIR / "publication-inputs.json"
REACTOR_REPORT = REPORT_DIR / "verification-reactor.txt"
CONSUMER_REPORT = REPORT_DIR / "publication-consumer-smoke.txt"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def allowlisted_paths() -> tuple[list[PurePosixPath], set[PurePosixPath]]:
    lines = [
        line
        for line in ALLOWLIST.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    rows = list(csv.DictReader(lines, delimiter="|"))
    runtime = [row for row in rows if row["kind"] == "runtime"]
    if len(rows) != 47 or len(runtime) != 31:
        raise SystemExit(
            f"publication allowlist must contain 47 rows and 31 runtime rows; "
            f"found {len(rows)} and {len(runtime)}"
        )
    paths: list[PurePosixPath] = []
    for row in runtime:
        relative = PurePosixPath(row["expected_output"])
        if relative.is_absolute() or ".." in relative.parts or relative.suffix == ".war":
            raise SystemExit(f"unsafe publication input path: {relative}")
        paths.append(relative)
    if len(set(paths)) != 31:
        raise SystemExit("runtime publication input paths are not unique")
    poms = {PurePosixPath(row["module_path"]) / "pom.xml" for row in rows}
    if any(path.is_absolute() or ".." in path.parts for path in poms):
        raise SystemExit("unsafe publication POM path")
    return paths, poms


def pipeline_context() -> dict[str, str | None]:
    return {name: os.environ.get(name) for name in ("CI_COMMIT_SHA", "CI_PIPELINE_ID")}


def create() -> None:
    expected, poms = allowlisted_paths()
    missing = [str(path) for path in expected if not (ROOT / path).is_file()]
    if missing:
        raise SystemExit(f"allowlisted runtime build outputs are missing: {missing}")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    temporary = ARCHIVE.with_name(ARCHIVE.name + ".tmp")
    with tarfile.open(temporary, "w:gz") as archive:
        for relative in expected:
            archive.add(ROOT / relative, arcname=str(relative), recursive=False)
    temporary.replace(ARCHIVE)

    evidence = {
        "format": 2,
        "pipeline": pipeline_context(),
        "allowlist_sha256": sha256(ALLOWLIST),
        "reactor_report_sha256": sha256(REACTOR_REPORT),
        "poms": {str(path): sha256(ROOT / path) for path in poms},
        "files": {
            str(relative): sha256(ROOT / relative)
            for relative in expected
        },
    }
    MANIFEST.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"PASS: packaged exactly {len(expected)} allowlisted runtime build outputs for isolated CI jobs")


def verify_manifest(evidence: object, pipeline: dict, reactor_report: Path) -> dict[str, str]:
    paths, poms = allowlisted_paths()
    if not isinstance(evidence, dict) or evidence.get("format") != 2:
        raise SystemExit("unsupported publication input manifest format")
    if evidence.get("pipeline") != pipeline:
        raise SystemExit("publication inputs are from a different commit or pipeline")
    if evidence.get("allowlist_sha256") != sha256(ALLOWLIST):
        raise SystemExit("publication allowlist differs from the verified build inputs")
    recorded = evidence.get("files")
    if not isinstance(recorded, dict) or set(recorded) != {str(path) for path in paths}:
        raise SystemExit("publication input integrity manifest does not match the allowlist")
    if evidence.get("poms") != {str(path): sha256(ROOT / path) for path in poms}:
        raise SystemExit("publication POMs differ from the verified build inputs")
    if not reactor_report.is_file() or evidence.get("reactor_report_sha256") != sha256(reactor_report):
        raise SystemExit("verification reactor report differs from the verified build inputs")
    return recorded


def read_manifest() -> dict[str, str]:
    if not ARCHIVE.is_file() or not MANIFEST.is_file():
        raise SystemExit("publication input archive or integrity manifest is missing")
    evidence = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return verify_manifest(evidence, pipeline_context(), REACTOR_REPORT)


def consumer_marker() -> str:
    return f"Verified publication inputs SHA-256: {sha256(MANIFEST)}"


def verify_current_outputs() -> None:
    for relative, digest in read_manifest().items():
        output = ROOT / relative
        if not output.is_file() or sha256(output) != digest:
            raise SystemExit(f"publication output differs from the verified build: {relative}")


def successful_consumer_report() -> list[str]:
    lines = CONSUMER_REPORT.read_text(encoding="utf-8").splitlines() if CONSUMER_REPORT.is_file() else []
    if "Result: SUCCESS" not in lines:
        raise SystemExit("fresh-consumer success report is missing")
    return lines


def record_consumer() -> None:
    read_manifest()
    successful_consumer_report()
    with CONSUMER_REPORT.open("a", encoding="utf-8") as report:
        report.write(consumer_marker() + "\n")


def restore(require_consumer: bool = False) -> None:
    recorded = read_manifest()
    if require_consumer and consumer_marker() not in successful_consumer_report():
        raise SystemExit("fresh-consumer did not verify this publication bundle")

    with tarfile.open(ARCHIVE, "r:gz") as archive:
        members = archive.getmembers()
        names = {member.name for member in members}
        if len(members) != len(recorded) or names != set(recorded) or any(
            not member.isfile() for member in members
        ):
            raise SystemExit("publication input archive has missing, extra, or non-file members")
        for member in members:
            relative = PurePosixPath(member.name)
            if relative.is_absolute() or ".." in relative.parts:
                raise SystemExit(f"unsafe archive member: {relative}")
            source = archive.extractfile(member)
            if source is None:
                raise SystemExit(f"unable to read archive member: {relative}")
            destination = ROOT / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_name(destination.name + ".ci-restore")
            try:
                with source, temporary.open("wb") as output:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        output.write(chunk)
                if sha256(temporary) != recorded[member.name]:
                    raise SystemExit(f"restored publication input failed SHA-256 validation: {relative}")
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)
    print(f"PASS: restored and verified exactly {len(recorded)} allowlisted runtime build outputs")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("create", "restore", "record-consumer", "restore-for-publication"))
    args = parser.parse_args()
    if args.action == "create":
        create()
    elif args.action == "record-consumer":
        record_consumer()
    else:
        restore(require_consumer=args.action == "restore-for-publication")


if __name__ == "__main__":
    main()
