#!/usr/bin/env python3
"""Write a non-secret receipt after all Maven coordinates are verified remotely."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from check_maven_repository import sha256_file  # noqa: E402


def validate_https_url(value: str, name: str, optional: bool = False) -> str | None:
    if optional and not value:
        return None
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise SystemExit(f"ERROR: {name} must be an absolute credential-free HTTPS URL")
    return value


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Write the Maven publication receipt")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--candidate-zip", type=Path, required=True)
    parser.add_argument("--repository-url", required=True)
    parser.add_argument("--fork-version", required=True)
    parser.add_argument("--git-commit-sha", required=True)
    parser.add_argument("--git-ref", required=True)
    parser.add_argument("--pipeline-id", required=True)
    parser.add_argument("--pipeline-url", default="")
    parser.add_argument("--coordinate-count", type=int, required=True)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--text-output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    arguments = parse_args()
    if arguments.fork_version != "7.25.3":
        raise SystemExit("ERROR: receipt fork version is not the approved release version")
    if not re.fullmatch(r"[0-9a-f]{40}", arguments.git_commit_sha):
        raise SystemExit("ERROR: receipt Git commit SHA is invalid")
    if arguments.git_ref != "development":
        raise SystemExit("ERROR: receipt Git ref must be development")
    if not arguments.pipeline_id.isdigit():
        raise SystemExit("ERROR: receipt pipeline ID must be numeric")
    if arguments.coordinate_count != 47:
        raise SystemExit("ERROR: receipt must describe exactly 47 coordinates")
    if not arguments.manifest.is_file() or arguments.manifest.stat().st_size == 0:
        raise SystemExit("ERROR: publication manifest is absent")
    if not arguments.candidate_zip.is_file() or arguments.candidate_zip.stat().st_size == 0:
        raise SystemExit("ERROR: release candidate ZIP is absent")

    repository_url = validate_https_url(arguments.repository_url, "repository URL")
    pipeline_url = validate_https_url(arguments.pipeline_url, "pipeline URL", optional=True)
    manifest_sha256 = sha256_file(arguments.manifest)
    candidate_sha256 = sha256_file(arguments.candidate_zip)
    publication_time = (
        datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    )
    receipt: dict[str, object] = {
        "schemaVersion": 1,
        "forkVersion": arguments.fork_version,
        "gitCommitSha": arguments.git_commit_sha,
        "gitRef": arguments.git_ref,
        "pipelineId": arguments.pipeline_id,
        "repositoryUrl": repository_url,
        "publicationManifestSha256": manifest_sha256,
        "candidateZipSha256": candidate_sha256,
        "publishedCoordinateCount": arguments.coordinate_count,
        "publicationTime": publication_time,
    }
    if pipeline_url is not None:
        receipt["pipelineUrl"] = pipeline_url

    arguments.json_output.parent.mkdir(parents=True, exist_ok=True)
    arguments.text_output.parent.mkdir(parents=True, exist_ok=True)
    arguments.json_output.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    lines = [
        "UniBPM Maven publication receipt",
        f"Fork version: {arguments.fork_version}",
        f"Git commit SHA: {arguments.git_commit_sha}",
        f"Git ref: {arguments.git_ref}",
        f"Pipeline ID: {arguments.pipeline_id}",
    ]
    if pipeline_url is not None:
        lines.append(f"Pipeline URL: {pipeline_url}")
    lines.extend(
        [
            f"Repository URL: {repository_url}",
            f"Publication manifest SHA-256: {manifest_sha256}",
            f"Release candidate ZIP SHA-256: {candidate_sha256}",
            f"Published coordinate count: {arguments.coordinate_count}",
            f"Publication time: {publication_time}",
        ]
    )
    arguments.text_output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("PASS: wrote non-secret Maven publication receipt for 47 verified coordinates")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
