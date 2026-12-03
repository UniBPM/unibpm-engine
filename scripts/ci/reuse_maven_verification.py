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
    if (os.environ.get("CI_SERVER_HOST") != "scm.reunico.com"
            or os.environ.get("CI_PROJECT_PATH") != "reunico/unibpm-engine"
            or os.environ.get("CI_COMMIT_BRANCH") != SOURCE_REF or os.environ.get("CI_COMMIT_TAG")
            or os.environ.get("CI_COMMIT_REF_PROTECTED") != "true" or os.environ.get("CI_PIPELINE_SOURCE") != "web"
            or os.environ.get("UNIBPM_PREPARE_RELEASE_CANDIDATE") != "true"
            or os.environ.get("CI_JOB_NAME") != BUILD_JOB):
        raise ValueError("Maven release candidates require the build job on a protected development web pipeline")
    commit = os.environ.get("CI_COMMIT_SHA", "")
    job_id = os.environ.get("CI_JOB_ID", "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(r"[1-9][0-9]*", job_id):
        raise ValueError("CI_COMMIT_SHA and CI_JOB_ID must identify the verified build")
    actual = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=maven.ROOT, text=True).strip()
    if actual != commit:
        raise ValueError("the candidate commit does not match the checkout")
    identity = maven.bundle_identity(commit)
    maven.prepare_bundle(identity=identity)
    write_json(maven.ROOT / CANDIDATE_REPORT, {
        **candidate_identity(commit, identity["pipelineId"], job_id),
        "files": {name: inputs.sha256(maven.ROOT / name) for name in FILES},
    })
    print(f"PASS: prepared a Maven release candidate in development job {job_id}")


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
    for pipeline_id, jobs in verified_development_jobs(commit, get, BUILD_JOB):
        job_id = jobs[BUILD_JOB]
        resource = f"jobs/{job_id}/artifacts"
        try:
            details = json.loads(get(f"{resource}/{CANDIDATE_REPORT}") or b"null")
            expected = candidate_identity(commit, str(pipeline_id), str(job_id))
            if not isinstance(details, dict) or any(details.get(key) != value for key, value in expected.items()):
                continue
            digests = details.get("files")
            if (not isinstance(digests, dict) or set(digests) != set(FILES)
                    or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                           for value in digests.values())):
                raise ValueError("candidate manifest does not describe the required files")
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


def main(record: bool = False) -> int:
    if record:
        record_candidate()
        return 0
    token = os.environ.pop("GITLAB_API_TOKEN", "")
    try:
        if token and reuse_candidate(maven.verify_release_ref(), partial(gitlab_get, token)):
            return 0
    except (OSError, http.client.HTTPException, ValueError, TypeError, subprocess.CalledProcessError) as error:
        print(f"Could not check the development Maven candidate: {error}")
    print("No verified Maven candidate is available for this release. Running the full Maven verification.")
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    try:
        raise SystemExit(main(record=parser.parse_args().record))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"ERROR: {error}") from None
