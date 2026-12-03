import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import reuse_postgresql16_verification as reuse  # noqa: E402


COMMIT = "a" * 40
PIPELINE_ID = 101
POSTGRES_JOB_ID = 201
PIPELINE = {"id": PIPELINE_ID, "ref": "development", "sha": COMMIT, "source": "push", "status": "manual"}
REPORT = ("UniBPM PostgreSQL 16 engine verification\n"
          "Result: SUCCESS\n"
          "PostgreSQL server_version_num: 160014\n").encode()


class PostgreSQLVerificationReuseTest(unittest.TestCase):
    def setUp(self):
        context = {"id": PIPELINE_ID, "project_id": 14, "ref": "development", "sha": COMMIT}
        self.jobs = [
            {"id": POSTGRES_JOB_ID, "name": reuse.POSTGRES_JOB, "status": "success",
             "ref": "development", "allow_failure": False, "pipeline": context.copy(),
             "finished_at": "2026-12-03T08:00:00.001Z"},
            {"id": 202, "name": reuse.POLICY_JOB, "status": "success",
             "ref": "development", "allow_failure": False, "pipeline": context.copy(),
             "started_at": "2026-12-03T08:00:01.000Z"},
        ]
        self.pipeline = PIPELINE.copy()
        self.report = REPORT
        self.requests = []

    def fetch(self, resource):
        self.requests.append(resource)
        if resource.startswith("pipelines?"):
            query = parse_qs(urlsplit(resource).query)
            self.assertEqual(["development"], query["ref"])
            self.assertEqual([COMMIT], query["sha"])
            return json.dumps([self.pipeline]).encode()
        if resource == f"pipelines/{PIPELINE_ID}/jobs?per_page=100&include_retried=false":
            return json.dumps(self.jobs).encode()
        self.assertEqual(f"jobs/{POSTGRES_JOB_ID}/artifacts/build/reports/postgresql16.txt", resource)
        return self.report

    def test_records_original_execution_from_the_same_commit(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(reuse, "ROOT", Path(directory)), patch.dict(
            os.environ, {"CI_COMMIT_TAG": reuse.FORK_VERSION, "CI_COMMIT_REF_PROTECTED": "true",
                         "GITLAB_API_TOKEN": "example"}, clear=True,
        ), patch.object(reuse, "verify_release_ref", return_value=COMMIT), patch.object(
            reuse, "gitlab_get", side_effect=lambda token, path: self.fetch(path),
        ):
            self.assertEqual(0, reuse.main())
            logged = (Path(directory) / reuse.REPORT).read_text()
            self.assertTrue(logged.startswith(REPORT.decode()))
            self.assertIn(f"Source pipeline: {PIPELINE_ID}", logged)
            self.assertIn(f"PostgreSQL 16 job: {POSTGRES_JOB_ID}", logged)

    def test_unverified_source_pipeline_is_not_reused(self):
        for field, value in (("sha", "b" * 40), ("source", "merge_request_event"), ("ref", "other")):
            with self.subTest(field=field):
                self.pipeline = {**PIPELINE, field: value}
                self.requests.clear()
                self.assertIsNone(reuse.find_report(COMMIT, self.fetch))
                self.assertEqual(1, len(self.requests))

    def test_failed_or_mismatched_jobs_are_not_reused(self):
        for index in (0, 1):
            with self.subTest(index=index):
                self.jobs[index]["status"] = "failed"
                self.assertIsNone(reuse.find_report(COMMIT, self.fetch))
                self.jobs[index]["status"] = "success"
        self.jobs[0]["pipeline"]["project_id"] = 99
        self.assertIsNone(reuse.find_report(COMMIT, self.fetch))

    def test_missing_or_invalid_report_is_not_reused(self):
        for report in (b"", REPORT.replace(b"160014", b"170014"), REPORT.replace(b"SUCCESS", b"FAILED")):
            with self.subTest(report=report):
                self.report = report
                self.assertIsNone(reuse.find_report(COMMIT, self.fetch))

    def test_api_error_falls_back_to_real_postgresql_job(self):
        with patch.dict(os.environ, {"CI_COMMIT_TAG": reuse.FORK_VERSION, "CI_COMMIT_REF_PROTECTED": "true",
                                     "GITLAB_API_TOKEN": "example"}, clear=True), patch.object(
            reuse, "verify_release_ref", return_value=COMMIT,
        ), patch.object(reuse, "gitlab_get", side_effect=OSError):
            self.assertEqual(1, reuse.main())

    def test_only_a_protected_tag_can_use_the_previous_result(self):
        for variables in (
            {"CI_COMMIT_TAG": reuse.FORK_VERSION, "CI_COMMIT_REF_PROTECTED": "false"},
            {"CI_COMMIT_TAG": reuse.FORK_VERSION, "CI_COMMIT_REF_PROTECTED": "true",
             "CI_COMMIT_BRANCH": "development"},
        ):
            with self.subTest(variables=variables), patch.dict(os.environ, variables, clear=True), patch.object(
                reuse, "gitlab_get",
            ) as request:
                self.assertEqual(1, reuse.main())
                request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
