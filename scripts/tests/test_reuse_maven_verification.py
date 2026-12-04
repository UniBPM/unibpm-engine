import contextlib
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import gitlab_release_evidence as gitlab  # noqa: E402
import reuse_maven_verification as reuse  # noqa: E402


COMMIT = "a" * 40
TAG_OBJECT = "b" * 40
SOURCE_ID = 101
DESTINATION_ID = "999"
JOB_ID = 201
POLICY_ID = 202
PUBLISH_ID = 203
JAR = PurePosixPath("engine/target/engine.jar")
POM = PurePosixPath("engine/pom.xml")
GITHUB = "https://github.com/example/engine"


class MavenVerificationReuseTest(unittest.TestCase):
    def setUp(self):
        context = contextlib.ExitStack()
        self.addCleanup(context.close)
        self.root = Path(context.enter_context(tempfile.TemporaryDirectory()))
        self.reports = self.root / "build/reports"
        self.reports.mkdir(parents=True)
        allowlist = self.root / "allowlist.txt"
        allowlist.write_text("synthetic allowlist")
        (self.root / POM.parent).mkdir()
        (self.root / POM).write_text("<project/>")
        self.environment = {
            "CI_SERVER_HOST": "scm.reunico.com",
            "CI_PROJECT_PATH": "reunico/unibpm-engine",
            "CI_COMMIT_REF_PROTECTED": "true",
            "CI_COMMIT_SHA": COMMIT,
            "CI_COMMIT_TAG": reuse.maven.FORK_VERSION,
            "CI_PIPELINE_ID": DESTINATION_ID,
            "PUBLIC_SOURCE_GITHUB_URL": GITHUB,
        }
        context.enter_context(patch.dict(os.environ, self.environment, clear=True))
        context.enter_context(patch.multiple(reuse.inputs, ROOT=self.root, ALLOWLIST=allowlist,
                                            ARCHIVE=self.reports / "publication-inputs.tar.gz",
                                            MANIFEST=self.root / reuse.INPUTS_MANIFEST,
                                            REACTOR_REPORT=self.root / reuse.REACTOR_REPORT))
        context.enter_context(patch.object(reuse.inputs, "allowlisted_paths", return_value=([JAR], {POM})))
        context.enter_context(patch.multiple(reuse.maven, ROOT=self.root, BUNDLE_DIR=self.root / "target/public-maven"))
        context.enter_context(patch.object(
            reuse.maven.subprocess, "check_output",
            side_effect=lambda command, **kwargs: TAG_OBJECT if command[-1].startswith("refs/tags/") else COMMIT,
        ))

        self.branch = {"name": "development", "protected": True}
        self.pipeline = {"id": SOURCE_ID, "ref": "development", "sha": COMMIT, "source": "web"}
        self.jobs = [{
            "id": job_id, "name": name, "status": "success", "allow_failure": False, "ref": "development",
            "pipeline": {"id": SOURCE_ID, "project_id": 14, "ref": "development", "sha": COMMIT},
        } for name, job_id in ((reuse.BUILD_JOB, JOB_ID), (reuse.POLICY_JOB, POLICY_ID),
                               (reuse.PUBLISH_JOB, PUBLISH_ID))]
        self.jobs[0]["finished_at"] = "2026-12-03T08:00:00.001Z"
        self.jobs[1]["started_at"] = "2026-12-03T08:00:01.000Z"
        self.payload = {name: f"verified {name}".encode() for name in reuse.FILES}
        self.payload[reuse.REACTOR_REPORT] = b"UniBPM supported-scope verification reactor\nResult: SUCCESS\n"
        jar = b"original verified runtime jar"
        archive = BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            member = tarfile.TarInfo(str(JAR))
            member.size = len(jar)
            tar.addfile(member, BytesIO(jar))
        self.payload["build/reports/publication-inputs.tar.gz"] = archive.getvalue()
        self.jar = jar
        self.payload[reuse.INPUTS_MANIFEST] = json.dumps({
            "format": 2,
            "pipeline": {"CI_COMMIT_SHA": COMMIT, "CI_PIPELINE_ID": str(SOURCE_ID)},
            "allowlist_sha256": reuse.inputs.sha256(allowlist),
            "reactor_report_sha256": self.digest(self.payload[reuse.REACTOR_REPORT]),
            "poms": {str(POM): reuse.inputs.sha256(self.root / POM)},
            "files": {str(JAR): self.digest(jar)},
        }).encode()
        self.marker = {
            **reuse.candidate_identity(COMMIT, str(SOURCE_ID), str(JOB_ID)),
            "files": {name: self.digest(contents) for name, contents in self.payload.items()},
        }
        self.receipt = {
            "gitCommitSha": COMMIT, "pipelineId": str(SOURCE_ID), "forkVersion": reuse.maven.FORK_VERSION,
            "candidateZipSha256": self.marker["files"][reuse.PUBLIC_ZIP],
        }
        self.transfers = []

    def digest(self, content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

    def get(self, resource, *, destination=None):
        if resource == "repository/branches/development":
            return json.dumps(self.branch).encode()
        if resource.startswith("pipelines?"):
            return json.dumps([self.pipeline]).encode()
        if resource.startswith(f"pipelines/{SOURCE_ID}/jobs?"):
            return json.dumps(self.jobs).encode()
        if resource == f"jobs/{PUBLISH_ID}/artifacts/{reuse.CANDIDATE_REPORT}":
            return json.dumps(self.marker).encode()
        if resource == f"jobs/{PUBLISH_ID}/artifacts/{reuse.PUBLICATION_RECEIPT}":
            return json.dumps(self.receipt).encode()
        self.assertEqual(f"jobs/{PUBLISH_ID}/artifacts", resource)
        self.transfers.append(resource)
        with ZipFile(destination, "w") as archive:
            for name, content in self.payload.items():
                archive.writestr(name, content)
        return b""

    def test_reuses_exact_bytes_and_validates_rebound_manifest(self):
        self.assertTrue(reuse.reuse_candidate(COMMIT, self.get))
        self.assertEqual([f"jobs/{PUBLISH_ID}/artifacts"], self.transfers)
        bundle, inputs_digest = reuse.maven.checked_bundle(COMMIT)
        self.assertEqual(self.payload[reuse.PUBLIC_ZIP], bundle.read_bytes())
        self.assertEqual(reuse.inputs.sha256(self.root / reuse.INPUTS_MANIFEST), inputs_digest)
        manifest = json.loads((self.root / reuse.INPUTS_MANIFEST).read_text())
        self.assertEqual(DESTINATION_ID, manifest["pipeline"]["CI_PIPELINE_ID"])
        self.assertEqual({
            "ref": "development",
            "pipelineId": SOURCE_ID,
            "buildJobId": JOB_ID,
            "policyJobId": POLICY_ID,
            "publishJobId": PUBLISH_ID,
            "inputsManifestSha256": self.marker["files"][reuse.INPUTS_MANIFEST],
        }, manifest["reusedFrom"])
        reuse.inputs.restore()
        self.assertEqual(self.jar, (self.root / JAR).read_bytes())

    def test_rejects_artifacts_before_download_if_provenance_does_not_match(self):
        for data, key, wrong in (
            (self.branch, "protected", False),
            (self.pipeline, "sha", "c" * 40),
            (self.jobs[0]["pipeline"], "project_id", 99),
            (self.jobs[1], "status", "failed"),
            (self.jobs[1], "started_at", "2026-12-03T08:00:00.000Z"),
            (self.jobs[2], "status", "failed"),
            (self.marker, "pipelineId", "888"),
            (self.marker, "sourceUrl", "https://github.com/example/other"),
            (self.receipt, "candidateZipSha256", "9" * 64),
        ):
            with self.subTest(field=key), patch.dict(data, {key: wrong}):
                self.assertFalse(reuse.reuse_candidate(COMMIT, self.get))
                self.assertEqual([], self.transfers)

    def test_bad_checksum_leaves_existing_files_and_falls_back(self):
        prior = self.root / reuse.REACTOR_REPORT
        prior.write_text("original local report")
        self.payload[f"{reuse.RUN}.zip"] = b"corrupted archive"
        self.assertFalse(reuse.reuse_candidate(COMMIT, self.get))
        self.assertEqual("original local report", prior.read_text())
        self.assertFalse((self.root / reuse.PUBLIC_MANIFEST).exists())
        self.assertFalse((self.root / reuse.INPUTS_MANIFEST).exists())

    def test_gitlab_rejects_malformed_credentials_without_logging_them(self):
        with patch.object(gitlab.http.client, "HTTPSConnection") as connect:
            with self.assertRaisesRegex(gitlab.GitLabEvidenceError, "invalid header value") as error:
                gitlab.gitlab_get("dummy-token\nsensitive-test-value", "repository/branches/development")
            self.assertNotIn("sensitive-test-value", str(error.exception))
            connect.assert_not_called()
            connect.return_value.request.side_effect = ValueError("sensitive-test-value")
            with self.assertRaisesRegex(gitlab.GitLabEvidenceError, "GitLab evidence request failed") as error:
                gitlab.gitlab_get("dummy-token", "repository/branches/development")
            self.assertNotIn("sensitive-test-value", str(error.exception))

    def test_record_candidate_is_limited_to_protected_development_build(self):
        self.environment.update({
            "CI_COMMIT_TAG": "",
            "CI_COMMIT_BRANCH": "development",
            "CI_PIPELINE_SOURCE": "web",
            "CI_JOB_NAME": reuse.BUILD_JOB,
            "CI_JOB_ID": str(JOB_ID),
            "UNIBPM_PREPARE_RELEASE_CANDIDATE": "true",
        })
        for name, content in self.payload.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        with patch.dict(os.environ, self.environment, clear=True), patch.object(reuse.maven, "prepare_bundle") as bundle:
            with patch.dict(os.environ, {"CI_COMMIT_REF_PROTECTED": "false"}):
                with self.assertRaisesRegex(ValueError, "protected development"):
                    reuse.record_candidate()
                bundle.assert_not_called()
            reuse.record_candidate()
            bundle.assert_called_once_with(identity=reuse.maven.bundle_identity(COMMIT))
            reuse.verify_publication_handoff()
            (self.root / f"{reuse.RUN}.zip").write_bytes(b"corrupted archive")
            with self.assertRaisesRegex(ValueError, "candidate artifact checksum differs"):
                reuse.verify_publication_handoff()
        receipt = json.loads((self.root / reuse.CANDIDATE_REPORT).read_text())
        self.assertEqual(DESTINATION_ID, receipt["pipelineId"])
        self.assertEqual(set(reuse.FILES), set(receipt["files"]))
