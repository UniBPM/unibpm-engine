#!/usr/bin/env python3
"""Transfer a verified Maven release candidate from protected development to its tag."""

import argparse
from functools import partial
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from zipfile import BadZipFile, ZipFile

from gitlab_release_evidence import ARTIFACT_LIMIT, POLICY_JOB, SOURCE_REF, gitlab_get, verified_development_jobs
import publication_input_bundle as inputs
import publish_maven_central as maven


BUILD_JOB = "fork:maven-verify"
PUBLISH_JOB = "release:maven-publish"
PUBLICATION_RECEIPT = "build/reports/maven-publication-receipt.json"
CANDIDATE_REPORT = "build/reports/maven-release-candidate.json"
PUBLIC_ZIP = f"target/public-maven/{maven.UNSIGNED_NAME}"
PUBLIC_MANIFEST = f"target/public-maven/{maven.MANIFEST_NAME}"
INPUTS_MANIFEST = "build/reports/publication-inputs.json"
REACTOR_REPORT = "build/reports/verification-reactor.txt"
RUN = f"distro/run-4/distro/target/unibpm-engine-run-boot4-{maven.FORK_VERSION}"
FILES = (
    PUBLIC_ZIP,
    INPUTS_MANIFEST,
    "build/reports/publication-inputs.tar.gz",
    REACTOR_REPORT,
    "build/reports/unibpm-run-4-sbom.cdx.json",
    "build/reports/webapp-dependencies.cdx.json",
    f"{RUN}.zip",
    f"{RUN}.tar.gz",
)


def candidate_identity(commit: str, pipeline_id: str, job_id: str) -> dict:
    return {
        "format": 1,
        "version": maven.FORK_VERSION,
        "commit": commit,
        "pipelineId": pipeline_id,
        "jobId": job_id,
        "sourceUrl": maven.github_project_url(),
    }


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def record_candidate() -> None:
    for name in (*maven.RELEASE_CREDENTIALS, "GITLAB_API_TOKEN"):
        os.environ.pop(name, None)
    commit = maven.verify_development_candidate_ref()
    if os.environ.get("CI_JOB_NAME") != BUILD_JOB:
        raise ValueError("only the Maven verification job can record a release candidate")
    job_id = os.environ.get("CI_JOB_ID", "")
    if not re.fullmatch(r"[1-9][0-9]*", job_id):
        raise ValueError("CI_JOB_ID must identify the verified build")
    identity = maven.bundle_identity(commit)
    maven.prepare_bundle(identity=identity)
    write_json(maven.ROOT / CANDIDATE_REPORT, {
        **candidate_identity(commit, identity["pipelineId"], job_id),
        "files": {name: inputs.sha256(maven.ROOT / name) for name in FILES},
    })
    print(f"PASS: prepared a Maven release candidate in development job {job_id}")


def candidate_digests(details: object, commit: str, pipeline_id: str, job_id: str | None) -> dict[str, str]:
    if not isinstance(job_id, str) or not re.fullmatch(r"[1-9][0-9]*", job_id):
        raise ValueError("the candidate manifest must name the build job")
    expected = candidate_identity(commit, pipeline_id, job_id)
    if not isinstance(details, dict) or any(details.get(key) != value for key, value in expected.items()):
        raise ValueError("candidate manifest does not match the verified build")
    digests = details.get("files")
    if (not isinstance(digests, dict) or set(digests) != set(FILES)
            or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in digests.values())):
        raise ValueError("candidate manifest does not describe the required files")
    return digests


def verify_publication_handoff() -> None:
    commit = maven.verify_development_candidate_ref()
    pipeline_id = maven.bundle_identity(commit)["pipelineId"]
    details = json.loads((maven.ROOT / CANDIDATE_REPORT).read_text(encoding="utf-8"))
    job_id = details.get("jobId") if isinstance(details, dict) else None
    for name, digest in candidate_digests(details, commit, pipeline_id, job_id).items():
        if inputs.sha256(maven.ROOT / name) != digest:
            raise ValueError(f"candidate artifact checksum differs: {name}")
    print("PASS: verified the complete Maven and Run release handoff for retention")


def stage_files(archive_path: Path, directory: Path, digests: dict) -> None:
    with ZipFile(archive_path) as archive:
        members = [member for member in archive.infolist() if member.filename in FILES]
        if (len(members) != len(FILES) or {member.filename for member in members} != set(FILES)
                or sum(member.file_size for member in members) > ARTIFACT_LIMIT):
            raise ValueError("candidate archive has missing, duplicate or oversized files")
        for member in members:
            path = directory / member.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, path.open("wb") as target:
                shutil.copyfileobj(source, target, 1024 * 1024)
            if inputs.sha256(path) != digests[member.filename]:
                raise ValueError(f"candidate artifact checksum differs: {member.filename}")


def install_candidate(directory: Path, commit: str, pipeline_id: int, jobs: dict[str, int], digests: dict) -> None:
    manifest_path = directory / INPUTS_MANIFEST
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inputs.verify_manifest(manifest, {"CI_COMMIT_SHA": commit, "CI_PIPELINE_ID": str(pipeline_id)},
                           directory / REACTOR_REPORT)
    manifest["pipeline"] = inputs.pipeline_context()
    manifest["reusedFrom"] = {
        "ref": SOURCE_REF,
        "pipelineId": pipeline_id,
        "buildJobId": jobs[BUILD_JOB],
        "policyJobId": jobs[POLICY_JOB],
        "publishJobId": jobs[PUBLISH_JOB],
        "inputsManifestSha256": digests[INPUTS_MANIFEST],
    }
    write_json(manifest_path, manifest)
    write_json(directory / PUBLIC_MANIFEST, maven.bundle_manifest(
        maven.release_identity(commit), digests[PUBLIC_ZIP], inputs.sha256(manifest_path),
        maven.github_project_url(),
    ))
    for name in (*FILES, PUBLIC_MANIFEST):
        destination = maven.ROOT / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        (directory / name).replace(destination)


def reuse_candidate(commit: str, get) -> bool:
    branch = json.loads(get(f"repository/branches/{SOURCE_REF}") or b"null")
    if not isinstance(branch, dict) or branch.get("name") != SOURCE_REF or branch.get("protected") is not True:
        return False
    for pipeline_id, jobs in verified_development_jobs(commit, get, BUILD_JOB, PUBLISH_JOB):
        job_id = jobs[BUILD_JOB]
        resource = f"jobs/{jobs[PUBLISH_JOB]}/artifacts"
        try:
            details = json.loads(get(f"{resource}/{CANDIDATE_REPORT}") or b"null")
            digests = candidate_digests(details, commit, str(pipeline_id), str(job_id))
            receipt = json.loads(get(f"{resource}/{PUBLICATION_RECEIPT}") or b"null")
            published = {
                "gitCommitSha": commit,
                "pipelineId": str(pipeline_id),
                "forkVersion": maven.FORK_VERSION,
                "candidateZipSha256": digests[PUBLIC_ZIP],
            }
            if not isinstance(receipt, dict) or any(receipt.get(key) != value for key, value in published.items()):
                raise ValueError("GitLab publication receipt does not match the candidate ZIP")
            with tempfile.TemporaryDirectory(prefix=".release-candidate-", dir=maven.ROOT) as temp:
                directory = Path(temp)
                archive_path = directory / "job-artifacts.zip"
                get(resource, destination=archive_path)
                stage_files(archive_path, directory, digests)
                install_candidate(directory, commit, pipeline_id, jobs, digests)
        except (OSError, http.client.HTTPException, BadZipFile, ValueError, SystemExit) as error:
            print(f"Cannot reuse Maven candidate from pipeline {pipeline_id}, job {job_id}: {error}")
            continue
        print(f"PASS: reused the verified Maven build for {commit} from pipeline {pipeline_id}, job {job_id}")
        return True
    return False


def main(record: bool = False, *, verify_handoff: bool = False) -> int:
    if record:
        record_candidate()
        return 0
    if verify_handoff:
        verify_publication_handoff()
        return 0
    token = os.environ.pop("GITLAB_API_TOKEN", "")
    try:
        if token and reuse_candidate(maven.verify_release_ref(), partial(gitlab_get, token)):
            return 0
    except (OSError, http.client.HTTPException, ValueError, TypeError, subprocess.CalledProcessError) as error:
        print(f"Could not check the development Maven candidate: {error}")
    print("ERROR: no verified GitLab Maven publication is available for this tag's commit. "
          "Restore the original release:maven-publish artifacts or publish the verified candidate first.",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--record", action="store_true")
    operation.add_argument("--verify-handoff", action="store_true")
    arguments = parser.parse_args()
    try:
        raise SystemExit(main(record=arguments.record, verify_handoff=arguments.verify_handoff))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"ERROR: {error}") from None
