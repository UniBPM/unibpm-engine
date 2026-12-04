"""Read evidence from successful jobs on the engine project's development ref."""

from datetime import datetime
import http.client
import json
from pathlib import Path
import re
from urllib.parse import urlencode


PROJECT_ID = 14
SOURCE_REF = "development"
POLICY_JOB = "release:maven-policy"
METADATA_LIMIT = 1024 * 1024
ARTIFACT_LIMIT = 1024 * 1024 * 1024


class GitLabEvidenceError(OSError):
    pass


def gitlab_get(token: str, resource: str, *, destination: Path | None = None) -> bytes:
    if not re.fullmatch(r"[!-~]+", token):
        raise GitLabEvidenceError("GITLAB_API_TOKEN contains an invalid header value")
    connection = http.client.HTTPSConnection("scm.reunico.com", timeout=30 if destination else 10)
    try:
        connection.request("GET", f"/api/v4/projects/{PROJECT_ID}/{resource}",
                           headers={"Authorization": f"Bearer {token}"})
        response = connection.getresponse()
        if response.status == 404:
            return b""
        if response.status != 200:
            raise GitLabEvidenceError(f"GitLab evidence request failed with HTTP {response.status}")
        if destination is not None:
            remaining = ARTIFACT_LIMIT
            with destination.open("wb") as file:
                while chunk := response.read(METADATA_LIMIT):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise GitLabEvidenceError("GitLab build artifact exceeds the download limit")
                    file.write(chunk)
            return b""
        payload = response.read(METADATA_LIMIT + 1)
        if len(payload) > METADATA_LIMIT:
            raise GitLabEvidenceError("GitLab evidence response is too large")
        return payload
    except GitLabEvidenceError:
        raise
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise GitLabEvidenceError(f"GitLab evidence request failed ({type(error).__name__})") from None
    finally:
        connection.close()


def verified_jobs(jobs: list, pipeline_id: int, commit: str, build_job: str, *additional_jobs: str) -> dict[str, int]:
    required = {build_job, POLICY_JOB, *additional_jobs}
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
        verified[name] = job
    if verified.keys() != required:
        return {}
    try:
        finished = datetime.fromisoformat(verified[build_job]["finished_at"].replace("Z", "+00:00"))
        checked = datetime.fromisoformat(verified[POLICY_JOB]["started_at"].replace("Z", "+00:00"))
    except (AttributeError, KeyError, ValueError):
        return {}
    if finished.tzinfo is None or checked.tzinfo is None or checked < finished:
        return {}
    return {name: job["id"] for name, job in verified.items()}


def verified_development_jobs(commit: str, get, build_job: str, *additional_jobs: str):
    query = urlencode({"ref": SOURCE_REF, "sha": commit, "order_by": "id", "sort": "desc", "per_page": 10})
    for pipeline in json.loads(get(f"pipelines?{query}") or b"[]"):
        if (not isinstance(pipeline, dict) or pipeline.get("ref") != SOURCE_REF
                or pipeline.get("sha") != commit or pipeline.get("source") not in ("push", "web")):
            continue
        pipeline_id = pipeline.get("id")
        if type(pipeline_id) is not int or pipeline_id <= 0:
            continue
        jobs = json.loads(get(f"pipelines/{pipeline_id}/jobs?per_page=100&include_retried=false") or b"[]")
        verified = verified_jobs(jobs, pipeline_id, commit, build_job, *additional_jobs)
        if verified:
            yield pipeline_id, verified
