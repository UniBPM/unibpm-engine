#!/usr/bin/env python3
"""Move exact allowlisted runtime build outputs between isolated CI jobs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import tarfile
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = ROOT / "ci/maven-publication-allowlist.txt"
REPORT_DIR = ROOT / "build/reports"
ARCHIVE = REPORT_DIR / "publication-inputs.tar.gz"
MANIFEST = REPORT_DIR / "publication-inputs.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def runtime_paths() -> list[PurePosixPath]:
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
    return paths


def create() -> None:
    expected = runtime_paths()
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
        "format": 1,
        "runtime_file_count": len(expected),
        "files": {
            str(relative): sha256(ROOT / relative)
            for relative in expected
        },
    }
    MANIFEST.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("PASS: packaged exactly 31 allowlisted runtime build outputs for isolated CI jobs")


def restore() -> None:
    expected = {str(path) for path in runtime_paths()}
    if not ARCHIVE.is_file() or not MANIFEST.is_file():
        raise SystemExit("publication input archive or integrity manifest is missing")
    evidence = json.loads(MANIFEST.read_text(encoding="utf-8"))
    recorded = evidence.get("files") if isinstance(evidence, dict) else None
    if not isinstance(recorded, dict) or set(recorded) != expected:
        raise SystemExit("publication input integrity manifest does not match the allowlist")

    with tarfile.open(ARCHIVE, "r:gz") as archive:
        members = archive.getmembers()
        names = {member.name for member in members}
        if names != expected or any(not member.isfile() for member in members):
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
            with temporary.open("wb") as output:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    output.write(chunk)
            temporary.replace(destination)
            if sha256(destination) != recorded[member.name]:
                raise SystemExit(f"restored publication input failed SHA-256 validation: {relative}")
    print("PASS: restored and verified exactly 31 allowlisted runtime build outputs")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("create", "restore"))
    args = parser.parse_args()
    if args.action == "create":
        create()
    else:
        restore()


if __name__ == "__main__":
    main()
