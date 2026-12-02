#!/usr/bin/env python3
"""Use successful PostgreSQL 16 evidence from development for the same release commit."""

import http.client
import json
import os
import re
import subprocess
from functools import partial
from urllib.parse import urlencode

from publish_maven_central import FORK_VERSION, ROOT, verify_release_ref


PROJECT_ID = 14
SOURCE_REF = "development"
POSTGRES_JOB = "fork:postgresql16"
POLICY_JOB = "release:maven-policy"
REPORT = "build/reports/postgresql16.txt"


def gitlab_get(token: str, resource: str) -> bytes:
    connection = http.client.HTTPSConnection("scm.reunico.com", timeout=10)
    try:
        connection.request("GET", f"/api/v4/projects/{PROJECT_ID}/{resource}",
                           headers={"Authorization": f"Bearer {token}"})
        response = connection.getresponse()
        if response.status == 404:
            return b""
        if response.status != 200:
            raise OSError("GitLab evidence request failed")
        payload = response.read(1024 * 1024 + 1)
        if len(payload) > 1024 * 1024:
            raise ValueError("GitLab evidence response is too large")
        return payload
    finally:
        connection.close()


def verified_jobs(jobs: list, pipeline_id: int, commit: str) -> dict[str, int]:
    required = {POSTGRES_JOB, POLICY_JOB}
    verified = {}
    for job in jobs:
        if not isinstance(job, dict) or job.get("name") not in required:
            continue
        pipeline = job.get("pipeline")
        name, job_id = job["name"], job.get("id")
        if (name in verified or type(job_id) is not int or job_id <= 0
                or job.get("status") != "success" or job.get("allow_failure") is not False
                or job.get("ref") != SOURCE_REF or not isinstance(pipeline, dict)
                or pipeline.get("id") != pipeline_id or pipeline.get("project_id") != PROJECT_ID
                or pipeline.get("sha") != commit or pipeline.get("ref") != SOURCE_REF):
            return {}
        verified[name] = job_id
    return verified if verified.keys() == required else {}


def find_report(commit: str, get) -> tuple[int, dict[str, int], str] | None:
    query = urlencode({"ref": SOURCE_REF, "sha": commit, "order_by": "id", "sort": "desc", "per_page": 10})
    for pipeline in json.loads(get(f"pipelines?{query}") or b"[]"):
        if (not isinstance(pipeline, dict) or pipeline.get("ref") != SOURCE_REF
                or pipeline.get("sha") != commit or pipeline.get("source") not in ("push", "web")):
            continue
        pipeline_id = pipeline.get("id")
        if type(pipeline_id) is not int or pipeline_id <= 0:
            continue
        jobs = json.loads(get(f"pipelines/{pipeline_id}/jobs?per_page=100&include_retried=false") or b"[]")
        verified = verified_jobs(jobs, pipeline_id, commit)
        if not verified:
            continue
        report = get(f"jobs/{verified[POSTGRES_JOB]}/artifacts/{REPORT}").decode("utf-8")
        lines = report.splitlines()
        if (lines[:2] == ["UniBPM PostgreSQL 16 engine verification", "Result: SUCCESS"]
                and any(re.fullmatch(r"PostgreSQL server_version_num: 16[0-9]{4}", line) for line in lines)):
            return pipeline_id, verified, report
    return None


def main() -> int:
    if (os.environ.get("CI_COMMIT_TAG") != FORK_VERSION or os.environ.get("CI_COMMIT_BRANCH")
            or os.environ.get("CI_COMMIT_REF_PROTECTED") != "true"):
        return 1
    token = os.environ.pop("GITLAB_API_TOKEN", "")
    try:
        commit = verify_release_ref()
        previous = find_report(commit, partial(gitlab_get, token)) if token else None
    except (OSError, http.client.HTTPException, subprocess.CalledProcessError, ValueError, TypeError):
        previous = None
    if previous is None:
        print("No verified PostgreSQL 16 result for this release commit is available in GitLab. Running the tests.")
        return 1
    pipeline_id, jobs, report = previous
    result = ROOT / REPORT
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text(
        f"{report.rstrip()}\n"
        f"Reused from protected development commit: {commit}\n"
        f"Source pipeline: {pipeline_id}\n"
        f"PostgreSQL 16 job: {jobs[POSTGRES_JOB]}\n"
        f"Maven policy job: {jobs[POLICY_JOB]}\n",
        encoding="utf-8",
    )
    print(f"PASS: reused PostgreSQL 16 verification from development pipeline {pipeline_id} "
          f"job {jobs[POSTGRES_JOB]} for {commit}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
