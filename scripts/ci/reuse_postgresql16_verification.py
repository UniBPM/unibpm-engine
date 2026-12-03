#!/usr/bin/env python3
"""Use successful PostgreSQL 16 evidence from development for the same release commit."""

import http.client
import os
import re
import subprocess
from functools import partial
from gitlab_release_evidence import POLICY_JOB, gitlab_get, verified_development_jobs
from publish_maven_central import FORK_VERSION, ROOT, verify_release_ref


POSTGRES_JOB = "fork:postgresql16"
REPORT = "build/reports/postgresql16.txt"


def find_report(commit: str, get) -> tuple[int, dict[str, int], str] | None:
    for pipeline_id, verified in verified_development_jobs(commit, get, POSTGRES_JOB):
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
