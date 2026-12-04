import base64
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlsplit
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import publish_maven_central as publisher  # noqa: E402
from maven_release_repository import artifact_stem, shared_coordinate  # noqa: E402


COMMIT = "a" * 40
TAG_OBJECT = "b" * 40
GITHUB = "https://github.com/example/engine"
DEPLOYMENT_ID = "42d95972-6e9d-4fc4-9b81-5b70bca0ac00"
DEPLOYMENT_NAME = f"unibpm-engine-{publisher.FORK_VERSION}-{COMMIT}"


class CentralPublicationTest(unittest.TestCase):
    def setUp(self):
        git = patch.object(publisher.subprocess, "check_output", side_effect=lambda command, **kwargs: (
            TAG_OBJECT if command[-1] == f"refs/tags/{publisher.FORK_VERSION}" else COMMIT
        ))
        git.start()
        self.addCleanup(git.stop)

    def release_environment(self) -> dict[str, str]:
        return {
            "CI_SERVER_HOST": "scm.reunico.com",
            "CI_PROJECT_PATH": "reunico/unibpm-engine",
            "CI_COMMIT_REF_PROTECTED": "true",
            "CI_COMMIT_TAG": publisher.FORK_VERSION,
            "CI_COMMIT_SHA": COMMIT,
            "CI_PIPELINE_ID": "123",
            "PUBLIC_SOURCE_GITHUB_URL": GITHUB,
        }

    def write_source_receipt(self):
        publisher.SOURCE_RECEIPT.write_text(json.dumps({
            **publisher.release_identity(COMMIT), "github": GITHUB, "mainCommit": COMMIT,
        }), encoding="utf-8")

    def test_source_receipt_requires_main_at_the_approved_commit(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, self.release_environment(), clear=True,
        ), patch.object(publisher, "SOURCE_RECEIPT", Path(directory) / "sources.json"):
            self.write_source_receipt()
            receipt = json.loads(publisher.SOURCE_RECEIPT.read_text(encoding="utf-8"))
            receipt["mainCommit"] = "e" * 40
            publisher.SOURCE_RECEIPT.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "approved main commit"):
                publisher.check_source_receipt(COMMIT)

    def test_runtime_inventory_includes_embedded_and_both_boot4_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            reports = Path(directory)
            for mode in publisher.public_maven_consumer.MODES:
                work = reports / mode
                work.mkdir()
                (work / "dependency-tree.txt").write_text(
                    "example:consumer:jar:1.0.0\n"
                    f"+- example:{mode}:jar:1.0.0:compile\n"
                    "\\- example:test-only:jar:1.0.0:test\n",
                )
            inventory = publisher.public_maven_consumer.runtime_inventory(reports)
            self.assertEqual(set(publisher.public_maven_consumer.MODES),
                             {component["name"] for component in inventory["components"]})

    def test_release_requires_matching_protected_tag(self):
        release = self.release_environment()
        with patch.dict(os.environ, release, clear=True), patch.object(
            publisher.subprocess, "check_output", return_value=COMMIT + "\n",
        ) as git:
            self.assertEqual(COMMIT, publisher.verify_release_ref())
            self.assertEqual(f"refs/tags/{publisher.FORK_VERSION}^{{commit}}", git.call_args.args[0][-1])
            git.side_effect = [COMMIT, "b" * 40]
            with self.assertRaisesRegex(ValueError, "both match CI_COMMIT_SHA"):
                publisher.verify_release_ref()
        for name, value in (("CI_COMMIT_REF_PROTECTED", "false"), ("CI_COMMIT_TAG", ""),
                            ("CI_COMMIT_TAG", "7.25.0"), ("CI_PROJECT_PATH", "other/unibpm-engine")):
            with self.subTest(name=name, value=value), patch.dict(os.environ, {**release, name: value}, clear=True):
                with self.assertRaises(ValueError):
                    publisher.verify_release_ref()

    def test_publisher_requests_identify_the_release_client(self):
        for path in ("upload?publishingType=AUTOMATIC", f"status?id={DEPLOYMENT_ID}"):
            with self.subTest(path=path), patch.object(publisher.http.client, "HTTPSConnection") as connect:
                connection = connect.return_value
                response = connection.getresponse.return_value
                response.status = 200
                response.read.return_value = b"response"
                self.assertEqual((200, b"response"), publisher.central_post(
                    path, "Bearer example", body=b"example", headers={"Content-Type": "application/octet-stream"},
                ))
                connection.request.assert_called_once_with(
                    "POST", f"/api/v1/publisher/{path}", body=b"example", headers={
                        "User-Agent": f"UniBPM-Engine-Release/{publisher.FORK_VERSION}",
                        "Authorization": "Bearer example",
                        "Content-Type": "application/octet-stream",
                    },
                )

    def test_publisher_reports_only_safe_error_details(self):
        user, password = "sample-portal-user", "sample-portal-password"
        token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
        authorization = f"Bearer {token}"
        encoded_token = quote(token, safe="")
        message = f"Unexpected error {user} {password} {authorization}\n{encoded_token}"
        ray = "0123456789abcdef-HEL"
        cases = (
            (403, "text/html", b"<html>private HTML response</html>", "runner's network access", False),
            (401, "application/json", b'{"error":{"message":"Invalid auth"}}', "Central Portal user token pair", True),
            (403, "application/json", json.dumps({"error": {"message": message}}).encode(), "namespace", False),
            (403, "application/json", b"incomplete JSON", "namespace", False),
            (413, "text/plain", b"", "signed ZIP size", False),
            (429, "text/plain", b"", "rate-limited", False),
            (502, "text/html", b"", "gateway failed", False),
        )
        for status, content_type, payload, hint, invalid_auth in cases:
            with self.subTest(status=status, content_type=content_type), patch.object(
                publisher.http.client, "HTTPSConnection",
            ) as connect:
                response = connect.return_value.getresponse.return_value
                response.status = status
                response.read.return_value = payload
                response_headers = {"Content-Type": f"{content_type}; charset=utf-8", "CF-Ray": ray}
                response.getheader.side_effect = response_headers.get
                with self.assertRaises(publisher.CentralRequestError) as failure:
                    publisher.central_post(f"status?id={DEPLOYMENT_ID}", authorization)
                logged = str(failure.exception)
                self.assertIn(f"Central Portal status: HTTP {status}", logged)
                self.assertIn(f"Content-Type={content_type}", logged)
                self.assertIn(f"CF-Ray={ray}", logged)
                self.assertIn(hint, logged)
                self.assertEqual(status in (429, 502), failure.exception.retryable)
                self.assertEqual(invalid_auth, "error=Invalid auth" in logged)
                self.assertEqual(1, len(logged.splitlines()))
                for secret in (user, password, token, encoded_token, "private HTML response", "Unexpected error"):
                    self.assertNotIn(secret, logged)

    def test_upload_streams_zip_to_automatic_deployment(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "bundle.zip"
            archive.write_bytes(b"synthetic archive bytes")

            def post(path, authorization, *, body, headers):
                request = urlsplit(path)
                self.assertEqual("upload", request.path)
                self.assertEqual({"name": [DEPLOYMENT_NAME], "publishingType": ["AUTOMATIC"]},
                                 parse_qs(request.query))
                self.assertEqual("Bearer example", authorization)
                data = b"".join(body)
                self.assertEqual(len(data), int(headers["Content-Length"]))
                self.assertIn(b'name="bundle"; filename="bundle.zip"', data)
                self.assertIn(b"Content-Type: application/octet-stream\r\n\r\nsynthetic archive bytes", data)
                return 201, DEPLOYMENT_ID.encode()

            with patch.object(publisher, "central_post", side_effect=post) as request:
                self.assertEqual(DEPLOYMENT_ID, publisher.upload_bundle(archive, DEPLOYMENT_NAME, "Bearer example"))
                request.assert_called_once()
            with patch.object(publisher.http.client, "HTTPSConnection") as connect:
                request = connect.return_value.request
                request.side_effect = ConnectionResetError("untrusted exception text")
                with self.assertRaisesRegex(
                    RuntimeError, r"upload: HTTPS request failed \(ConnectionResetError\).*Before retrying, look for",
                ) as failure:
                    publisher.upload_bundle(archive, DEPLOYMENT_NAME, "Bearer example")
                request.assert_called_once()
                self.assertNotIn("untrusted exception text", str(failure.exception))

    def test_poll_waits_for_published_and_records_receipt(self):
        states = ("VALIDATING", "PUBLISHING", "PUBLISHED")
        responses = [(200, json.dumps({
            "deploymentId": DEPLOYMENT_ID, "deploymentName": DEPLOYMENT_NAME, "deploymentState": state,
        }).encode()) for state in states]
        with tempfile.TemporaryDirectory() as directory, patch.object(
            publisher, "central_post", side_effect=[
                publisher.CentralRequestError("HTTP 503. Gateway failure.", retryable=True), *responses,
            ],
        ), patch.object(publisher.time, "sleep"):
            report = Path(directory) / "reports/publication.json"
            publisher.wait_for_publication(DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT, "Bearer example", report)
            self.assertEqual({
                "deploymentId": DEPLOYMENT_ID, "deploymentState": "PUBLISHED",
                "forkVersion": publisher.FORK_VERSION, "gitCommitSha": COMMIT,
            }, json.loads(report.read_text()))

    def test_failed_deployment_reports_validation_reasons_and_redacts_credentials(self):
        user, password = "test+username", "test/password"
        token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
        authorization = f"Bearer {token}"
        component = "pkg:maven/com.example/test-engine@7.25.3"
        second_component = "pkg:maven/com.example/test-bom@7.25.3"
        body = json.dumps({
            "deploymentId": DEPLOYMENT_ID,
            "deploymentName": DEPLOYMENT_NAME,
            "deploymentState": "FAILED",
            "errors": {
                component: [
                    "Missing signature for test-engine.jar",
                    f"\nAuthorization={authorization}\x1b\n{quote(user, safe='')} {password}",
                    "Token password: " + quote(password, safe="").replace("%2F", "%2f"),
                ],
                second_component: ["Missing license information in the POM"],
                "unexpected": {"private": "do not log this object"},
            },
        }).encode()
        with tempfile.TemporaryDirectory() as directory, patch.object(
            publisher, "central_post", return_value=(200, body),
        ), redirect_stderr(StringIO()) as log:
            report = Path(directory) / "publication.json"
            with self.assertRaisesRegex(RuntimeError, rf"FAILED.*{DEPLOYMENT_ID}"):
                publisher.wait_for_publication(
                    DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT, authorization, report, credentials=(user, password),
                )
            receipt = report.read_text()
            self.assertEqual({
                "deploymentId": DEPLOYMENT_ID, "gitCommitSha": COMMIT, "forkVersion": publisher.FORK_VERSION,
                "deploymentState": "FAILED", "validationErrors": {
                    component: [
                        "Missing signature for test-engine.jar",
                        "Authorization=[redacted] [redacted] [redacted]",
                        "Token password: [redacted]",
                    ],
                    second_component: ["Missing license information in the POM"],
                },
            }, json.loads(receipt))
            self.assertIn(f"{component}: Missing signature for test-engine.jar", log.getvalue())
            self.assertIn(f"{second_component}: Missing license information in the POM", log.getvalue())
            for value in (user, quote(user, safe=""), password, "test%2fpassword", token, "\x1b",
                          "do not log this object"):
                self.assertNotIn(value, log.getvalue())
                self.assertNotIn(value, receipt)

    def test_poll_timeout_includes_last_state_and_request_error(self):
        body = json.dumps({
            "deploymentId": DEPLOYMENT_ID, "deploymentName": DEPLOYMENT_NAME, "deploymentState": "VALIDATING",
        }).encode()
        detail = "Central Portal status: HTTP 503. Gateway failure."
        with tempfile.TemporaryDirectory() as directory, patch.object(
            publisher, "central_post", side_effect=[
                (200, body), publisher.CentralRequestError(detail, retryable=True),
            ],
        ), patch.object(
            publisher.time, "monotonic", side_effect=(0, 0, 10, 1800),
        ), patch.object(publisher.time, "sleep"), redirect_stderr(StringIO()) as log, redirect_stdout(StringIO()):
            report = Path(directory) / "publication.json"
            with self.assertRaisesRegex(RuntimeError, "Last known state: VALIDATING.*HTTP 503"):
                publisher.wait_for_publication(DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT, "Bearer example", report)
            self.assertIn("Retrying the status check", log.getvalue())
            self.assertEqual("VALIDATING", json.loads(report.read_text())["deploymentState"])

    def test_public_download_errors_identify_the_file_and_published_state(self):
        artifact = "com/example/test-engine/1.0.0/test-engine-1.0.0.pom"
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "bundle.zip"
            with ZipFile(bundle, "w") as archive:
                archive.writestr(artifact, b"expected POM")
            for status, error, expected in (
                (200, ValueError, "Verify the deployment ID and signed ZIP checksum"),
                (404, RuntimeError, "Last public download response: HTTP 404. Resume by deployment ID"),
            ):
                with self.subTest(status=status), patch.object(
                    publisher.http.client, "HTTPSConnection",
                ) as connect, patch.object(publisher.time, "monotonic", side_effect=(0, 600)):
                    response = connect.return_value.getresponse.return_value
                    response.status = status
                    response.read.side_effect = (b"different POM", b"")
                    with self.assertRaises(error) as failure:
                        publisher.verify_central_downloads(bundle)
                    self.assertIn(artifact, str(failure.exception))
                    self.assertIn("PUBLISHED", str(failure.exception))
                    self.assertIn(expected, str(failure.exception))

    def test_poll_rejects_a_deployment_from_another_release(self):
        body = json.dumps({
            "deploymentId": DEPLOYMENT_ID, "deploymentName": "other-release", "deploymentState": "PUBLISHED",
        }).encode()
        with tempfile.TemporaryDirectory() as directory, patch.object(
            publisher, "central_post", return_value=(200, body),
        ):
            report = Path(directory) / "publication.json"
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                publisher.wait_for_publication(DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT, "Bearer example", report)
            self.assertFalse(report.exists())

    def test_resume_skips_build_signing_and_upload(self):
        with patch.dict(os.environ, {
            **self.release_environment(),
            "MAVEN_CENTRAL_USERNAME": "example-user",
            "MAVEN_CENTRAL_PASSWORD": "example-password",
            "MAVEN_CENTRAL_DEPLOYMENT_ID": DEPLOYMENT_ID,
        }, clear=True), patch.object(publisher, "verify_release_ref", return_value=COMMIT), patch.object(
            publisher, "sign_bundle",
        ) as build, patch.object(publisher, "upload_bundle") as upload, patch.object(
            publisher, "wait_for_publication",
        ) as wait:
            publisher.main(status_only=True)
            self.assertNotIn("MAVEN_CENTRAL_PASSWORD", os.environ)
            build.assert_not_called()
            upload.assert_not_called()
            self.assertEqual((DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT), wait.call_args.args[:3])
            self.assertEqual(("example-user", "example-password"), wait.call_args.kwargs["credentials"])

    def test_status_only_requires_existing_deployment(self):
        with patch.dict(os.environ, {
            **self.release_environment(), "MAVEN_CENTRAL_USERNAME": "user", "MAVEN_CENTRAL_PASSWORD": "password",
        }, clear=True), patch.object(publisher, "verify_release_ref", return_value=COMMIT), patch.object(
            publisher, "upload_bundle",
        ) as upload:
            with self.assertRaisesRegex(ValueError, "MAVEN_CENTRAL_DEPLOYMENT_ID is required"):
                publisher.main(status_only=True)
            upload.assert_not_called()

    def test_preflight_checks_token_with_get_after_protecting_credentials(self):
        variables = {
            **self.release_environment(), "MAVEN_CENTRAL_USERNAME": "example-user",
            "MAVEN_CENTRAL_PASSWORD": "example-password",
        }
        with patch.dict(os.environ, variables, clear=True), patch.object(
            publisher.http.client, "HTTPSConnection",
        ) as connect, redirect_stdout(StringIO()) as log:
            response = connect.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"content":["private deployment name"]}'
            publisher.preflight()
            request = connect.return_value.request
            self.assertEqual(("GET", "/api/v1/publisher/deployments"), request.call_args.args)
            self.assertEqual("Bearer " + base64.b64encode(b"example-user:example-password").decode("ascii"),
                             request.call_args.kwargs["headers"]["Authorization"])
            self.assertNotIn("MAVEN_CENTRAL_PASSWORD", os.environ)
            self.assertIn("user token was accepted", log.getvalue())
            self.assertNotIn("private deployment name", log.getvalue())

    def test_preflight_rejects_an_unexpected_response_without_printing_the_body(self):
        variables = {
            **self.release_environment(), "MAVEN_CENTRAL_USERNAME": "example-user",
            "MAVEN_CENTRAL_PASSWORD": "example-password",
        }
        for body in (b"<html>private gateway text</html>", b'{"error":"private gateway text"}'):
            with self.subTest(body=body), patch.dict(os.environ, variables, clear=True), patch.object(
                publisher, "central_request", return_value=(200, body),
            ):
                with self.assertRaisesRegex(RuntimeError, "expected a JSON deployment list") as error:
                    publisher.preflight()
                self.assertNotIn("private gateway text", str(error.exception))

    def test_upload_and_automatic_verification_use_one_deployment_and_exact_bundle(self):
        variables = {
            **self.release_environment(), "MAVEN_CENTRAL_USERNAME": "example-user",
            "MAVEN_CENTRAL_PASSWORD": "example-password",
        }
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            bundle = work / f"unibpm-engine-central-{publisher.FORK_VERSION}.zip"
            bundle.write_bytes(b"synthetic signed bundle")
            upload_report = work / "upload.json"
            report = work / "publication.json"
            with patch.dict(os.environ, variables, clear=True), patch.multiple(
                publisher, BUNDLE_DIR=work, REPORT=report, UPLOAD_REPORT=upload_report,
                SOURCE_RECEIPT=work / "source-mirrors.json",
            ), patch.object(
                publisher, "upload_bundle", return_value=DEPLOYMENT_ID,
            ) as upload, patch.object(
                publisher, "wait_for_publication",
            ) as wait, patch.object(
                publisher, "verify_central_downloads", return_value=3,
            ) as verify_downloads:
                self.write_source_receipt()
                (work / publisher.SIGNED_MANIFEST_NAME).write_text(json.dumps({
                    **publisher.release_identity(COMMIT), "sourceUrl": GITHUB,
                    "signedSha256": publisher.sha256_file(bundle),
                }))
                publisher.main(upload_only=True)
                self.assertEqual(0, wait.call_count)
                self.assertEqual(DEPLOYMENT_ID, json.loads(upload_report.read_text())["deploymentId"])
                self.assertFalse(report.exists())

                with patch.dict(os.environ, {**variables, "MAVEN_CENTRAL_DEPLOYMENT_ID": "ignored-in-auto-verify"}):
                    publisher.main(verify_upload=True)
                self.assertEqual(DEPLOYMENT_ID, wait.call_args.args[0])
                self.assertEqual(3, json.loads(report.read_text())["anonymousFilesVerified"])
                verify_downloads.assert_called_once_with(bundle)

                original = json.loads(upload_report.read_text())
                for field, altered in (("pipelineId", "124"), ("signedSha256", "0" * 64), ("deploymentId", "wrong")):
                    with self.subTest(field=field), patch.dict(os.environ, variables):
                        upload_report.write_text(json.dumps({**original, field: altered}))
                        with self.assertRaisesRegex(ValueError, "upload receipt"):
                            publisher.main(verify_upload=True)
                self.assertEqual(1, wait.call_count)
                upload.assert_called_once()

                resumed = {**variables, "MAVEN_CENTRAL_DEPLOYMENT_ID": DEPLOYMENT_ID}
                state = {"deploymentId": DEPLOYMENT_ID, "deploymentName": DEPLOYMENT_NAME,
                         "deploymentState": "PUBLISHING"}
                with patch.dict(os.environ, resumed), patch.object(publisher, "central_post", return_value=(
                    200, json.dumps({**state, "deploymentName": "another release"}).encode(),
                )):
                    with self.assertRaisesRegex(RuntimeError, "does not match"):
                        publisher.main(upload_only=True)
                    self.assertEqual("wrong", json.loads(upload_report.read_text())["deploymentId"])
                with patch.dict(os.environ, resumed), patch.object(
                    publisher, "central_post", return_value=(200, json.dumps(state).encode()),
                ) as status:
                    publisher.main(upload_only=True)
                    status.assert_called_once()
                self.assertEqual({**original, "deploymentState": "RESUMED"}, json.loads(upload_report.read_text()))
                upload.assert_called_once()

    def test_upload_and_resume_require_verified_source_mirrors(self):
        for resume in (False, True):
            with self.subTest(resume=resume), tempfile.TemporaryDirectory() as directory:
                work = Path(directory)
                bundle = work / f"unibpm-engine-central-{publisher.FORK_VERSION}.zip"
                bundle.write_bytes(b"synthetic signed bundle")
                digest = publisher.sha256_file(bundle)
                report = work / "receipt.json"
                variables = {
                    **self.release_environment(), "MAVEN_CENTRAL_USERNAME": "example-user",
                    "MAVEN_CENTRAL_PASSWORD": "example-password",
                }
                if resume:
                    variables["MAVEN_CENTRAL_DEPLOYMENT_ID"] = DEPLOYMENT_ID
                with patch.dict(os.environ, variables, clear=True), patch.multiple(
                    publisher, BUNDLE_DIR=work, REPORT=report, SOURCE_RECEIPT=work / "source-mirrors.json",
                ), patch.object(
                    publisher, "upload_bundle", return_value=DEPLOYMENT_ID,
                ) as upload, patch.object(
                    publisher, "wait_for_publication",
                ) as wait, patch.object(
                    publisher, "verify_central_downloads", return_value=11,
                ) as verify_downloads:
                    (work / publisher.SIGNED_MANIFEST_NAME).write_text(json.dumps({
                        **publisher.release_identity(COMMIT),
                        "sourceUrl": GITHUB, "signedSha256": digest,
                    }))
                    with patch.dict(os.environ, variables):
                        with self.assertRaisesRegex(ValueError, "GitHub source receipt is required"):
                            publisher.main()
                    upload.assert_not_called()
                    wait.assert_not_called()
                    self.write_source_receipt()
                    publisher.main()
                    if resume:
                        upload.assert_not_called()
                    else:
                        self.assertEqual((bundle, DEPLOYMENT_NAME), upload.call_args.args[:2])
                    self.assertEqual((DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT), wait.call_args.args[:3])
                    verify_downloads.assert_called_once_with(bundle)
                    self.assertEqual({
                        "deploymentId": DEPLOYMENT_ID, "deploymentState": "PUBLISHED",
                        "gitCommitSha": COMMIT, "forkVersion": publisher.FORK_VERSION,
                        "pipelineId": "123", "tagObject": TAG_OBJECT,
                        "signedSha256": digest, "anonymousFilesVerified": 11,
                    }, json.loads(report.read_text()))

    def fixture_repository(self, repository: Path) -> dict[str, bytes]:
        prefix = f"com/unibpm/engine/unibpm-engine/{publisher.FORK_VERSION}/unibpm-engine-{publisher.FORK_VERSION}"
        files = {f"{prefix}.pom": b"<project/>"}
        for name in tuple(files):
            files[f"{name}.md5"] = b"md5\n"
            files[f"{name}.sha1"] = b"sha1\n"
        for name, contents in files.items():
            path = repository / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
        return files

    def write_manifest(self, directory: Path, inputs_sha256: str = "b" * 64) -> None:
        archive = directory / publisher.UNSIGNED_NAME
        manifest = {
            **publisher.release_identity(COMMIT),
            "sha256": publisher.sha256_file(archive),
            "inputsSha256": inputs_sha256,
            "sourceUrl": GITHUB,
        }
        (directory / publisher.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")

    def test_prepare_uses_prebuilt_artifacts_without_central_credentials(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            **self.release_environment(), **dict.fromkeys(publisher.RELEASE_CREDENTIALS, "placeholder"),
        }, clear=True), patch.object(publisher, "BUNDLE_DIR", Path(directory)), patch.object(
            publisher, "verify_release_ref", return_value=COMMIT,
        ), patch.object(publisher.build_inputs, "verify_current_outputs") as verify_inputs, patch.object(
            publisher.build_inputs, "MANIFEST", Path(directory) / "inputs.json",
        ), patch.object(publisher.subprocess, "run") as run:
            publisher.build_inputs.MANIFEST.write_text("verified inputs", encoding="utf-8")

            def command(args, **kwargs):
                self.assertTrue(set(os.environ).isdisjoint(publisher.RELEASE_CREDENTIALS))
                if "--output" in args:
                    self.fixture_repository(Path(args[args.index("--output") + 1]))

            run.side_effect = command
            publisher.prepare_bundle()
            verify_inputs.assert_called_once_with()
            maven, staging = [call.args[0] for call in run.call_args_list]
            self.assertIn("org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom", maven)
            self.assertNotIn("verify", maven)
            self.assertNotIn("clean", maven)
            self.assertIn("--with-documentation", staging)
            self.assertEqual(GITHUB, staging[staging.index("--project-url") + 1])
            self.assertNotIn("--signing-key", run.call_args.args[0])
            restored = publisher.restore_bundle(COMMIT, Path(directory) / "restored")
            self.assertEqual([b"<project/>"], [file.read_bytes() for file in restored])

    def test_prepare_requires_public_github_url_before_building(self):
        with patch.dict(os.environ, {**self.release_environment(), "PUBLIC_SOURCE_GITHUB_URL": ""}, clear=True), patch.object(
            publisher.build_inputs, "verify_current_outputs",
        ) as verify_inputs:
            with self.assertRaisesRegex(ValueError, "PUBLIC_SOURCE_GITHUB_URL"):
                publisher.prepare_bundle()
            verify_inputs.assert_not_called()

    def test_validate_requires_consumer_to_verify_the_same_build(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, self.release_environment(), clear=True,
        ), patch.object(publisher, "BUNDLE_DIR", Path(directory)), patch.object(
            publisher, "verify_release_ref", return_value=COMMIT,
        ), patch.multiple(publisher.build_inputs, MANIFEST=Path(directory) / "inputs.json",
                          CONSUMER_REPORT=Path(directory) / "consumer.txt", REPORT_DIR=Path(directory)):
            directory = Path(directory)
            repository = directory / "repository"
            self.fixture_repository(repository)
            archive = directory / publisher.UNSIGNED_NAME
            publisher.pack_repository(repository, archive)
            inputs = publisher.build_inputs.MANIFEST
            report = publisher.build_inputs.CONSUMER_REPORT
            inputs.write_text("build inputs", encoding="utf-8")
            self.write_manifest(directory, publisher.sha256_file(inputs))
            report.write_text("Result: SUCCESS\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fresh-consumer did not verify"):
                publisher.validate_prepared_bundle()
            report.write_text("Result: SUCCESS\n" + publisher.build_inputs.consumer_marker() + "\n",
                              encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "did not test this public Maven ZIP"):
                publisher.validate_prepared_bundle()

            def verify(candidate, work, reports, *, include_docs):
                relative = Path(f"com/unibpm/engine/unibpm-engine/{publisher.FORK_VERSION}")
                relative /= f"unibpm-engine-{publisher.FORK_VERSION}.pom"
                self.assertTrue(include_docs)
                self.assertEqual((repository / relative).read_bytes(), (candidate / relative).read_bytes())

            with patch.object(publisher, "verify_staged_consumers", side_effect=verify) as check, patch.object(
                publisher, "write_public_maven_sbom",
            ) as sbom:
                publisher.verify_public_consumer()
                check.assert_called_once()
                sbom.assert_called_once()
            original = publisher.sha256_file(archive)
            with self.assertRaisesRegex(ValueError, "maven dependency scan report is required"):
                publisher.validate_prepared_bundle()
            for scope, subdir in (("maven", ""), ("run4", "run-4-dependency-scan"),
                                  ("webapp", "webapp-dependency-scan")):
                triage = directory / subdir / "fork-dependency-scan-triage.json"
                triage.parent.mkdir(exist_ok=True)
                triage.write_text(json.dumps({
                    "scope": scope, "publicZipSha256": original, "blockingFindings": 0, "policyError": None,
                }))
            with patch.object(publisher, "verify_gitlab_parity") as parity:
                publisher.validate_prepared_bundle()
                parity.assert_called_once_with(archive)
            triage.write_text(triage.read_text().replace(original, "b" * 64))
            with self.assertRaisesRegex(ValueError, "webapp dependency scan did not approve"):
                publisher.validate_prepared_bundle()
            self.assertEqual(original, publisher.sha256_file(archive))
            pom, = repository.rglob("*.pom")
            pom.write_bytes(b"<different-project/>")
            publisher.pack_repository(repository, archive)
            self.write_manifest(directory, publisher.sha256_file(inputs))
            with self.assertRaisesRegex(ValueError, "did not test this public Maven ZIP"):
                publisher.validate_prepared_bundle()
            inputs.write_text("different build inputs", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different build inputs"):
                publisher.validate_prepared_bundle()

    def test_gitlab_publishes_the_same_poms_and_all_jars_from_the_candidate_zip(self):
        environment = {
            **self.release_environment(), "CI_COMMIT_TAG": "", "CI_COMMIT_BRANCH": "development",
            "CI_PIPELINE_SOURCE": "web", "UNIBPM_PREPARE_RELEASE_CANDIDATE": "true",
            "CI_API_V4_URL": "https://scm.reunico.com/api/v4", "CI_PROJECT_ID": "14", "CI_JOB_TOKEN": "synthetic",
        }
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, environment, clear=True):
            work = Path(directory)
            central, gitlab = work / "central", work / "gitlab"
            archive = work / "candidate.zip"
            rows = publisher.read_allowlist()
            payloads = {}
            for row in filter(shared_coordinate, rows):
                stem = artifact_stem(row)
                extensions = [".pom"]
                if row["kind"] == "runtime":
                    extensions.extend((".jar", "-sources.jar", "-javadoc.jar"))
                for extension in extensions:
                    relative = f"{stem}{extension}"
                    payloads[relative] = f"verified {relative}".encode()
            for relative, payload in payloads.items():
                file = central / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(payload)
                for checksum in ("md5", "sha1"):
                    file.with_name(f"{file.name}.{checksum}").write_bytes(b"synthetic checksum")
            publisher.pack_repository(central, archive)
            with patch.object(publisher, "validated_bundle", return_value=archive) as verify, patch.object(
                publisher.build_inputs, "read_manifest",
            ) as verify_source_poms:
                publisher.restore_gitlab_candidate(gitlab)
                verify.assert_called_once_with(COMMIT, candidate=True)
                verify_source_poms.assert_called_once_with()
            gitlab_payloads = {file.relative_to(gitlab).as_posix(): file.read_bytes()
                               for file in gitlab.rglob("*") if file.suffix in {".pom", ".jar"}}
            self.assertEqual(127, len(payloads))
            self.assertEqual(140, len(gitlab_payloads))
            self.assertEqual(payloads, {name: gitlab_payloads.get(name) for name in payloads})
            root_pom = next(row for row in rows if row["artifact_id"] == "unibpm-engine-root")
            self.assertEqual((publisher.ROOT / "pom.xml").read_bytes(),
                             gitlab_payloads[f"{artifact_stem(root_pom)}.pom"])

            def registry_download(base_url, relative, expected, token):
                self.assertEqual(publisher.GITLAB_MAVEN_URL, base_url)
                self.assertEqual("synthetic", token)
                remote = gitlab / relative
                if not remote.is_file():
                    return "ABSENT"
                if remote.read_bytes() != expected.read_bytes():
                    raise publisher.RepositoryCheckError("different SHA-256")
                return "IDENTICAL"

            with patch.object(publisher, "check_remote_file", side_effect=registry_download) as download:
                publisher.verify_gitlab_parity(archive)
                self.assertEqual(len(payloads), download.call_count)
                webapp = next(name for name in payloads if "webapp-jakarta-classes" in name and name.endswith(".jar"))
                (gitlab / webapp).write_bytes(b"different JAR")
                with self.assertRaisesRegex(ValueError, "webapp-jakarta-classes.*different SHA-256"):
                    publisher.verify_gitlab_parity(archive)
                (gitlab / webapp).unlink()
                with self.assertRaisesRegex(ValueError, "missing: .*webapp-jakarta-classes"):
                    publisher.verify_gitlab_parity(archive)

    def test_bundle_rejects_pipeline_or_bytes_that_differ_before_gpg(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, self.release_environment(), clear=True,
        ), patch.object(publisher, "BUNDLE_DIR", Path(directory)), patch.object(publisher.subprocess, "run") as run:
            directory = Path(directory)
            repository = directory / "repository"
            self.fixture_repository(repository)
            archive = directory / publisher.UNSIGNED_NAME
            publisher.pack_repository(repository, archive)
            self.write_manifest(directory)
            with patch.dict(os.environ, {"CI_PIPELINE_ID": "124"}):
                with self.assertRaisesRegex(ValueError, "does not match this release"):
                    publisher.sign_bundle(COMMIT, directory / "key.asc", "A" * 40, "passphrase")
            with patch.object(publisher.subprocess, "check_output", return_value="c" * 40):
                with self.assertRaisesRegex(ValueError, "does not match this release tag"):
                    publisher.sign_bundle(COMMIT, directory / "key.asc", "A" * 40, "passphrase")
            archive.write_bytes(b"unexpected archive bytes")
            with self.assertRaisesRegex(ValueError, "does not match this release"):
                publisher.sign_bundle(COMMIT, directory / "key.asc", "A" * 40, "passphrase")
            run.assert_not_called()

    def test_bundle_rejects_traversal_even_with_matching_manifest(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, self.release_environment(), clear=True,
        ), patch.object(publisher, "BUNDLE_DIR", Path(directory)):
            directory = Path(directory)
            name = f"com/unibpm/engine/../../outside/{publisher.FORK_VERSION}/artifact.pom"
            with ZipFile(directory / publisher.UNSIGNED_NAME, "w") as archive:
                for suffix in ("", ".md5", ".sha1"):
                    archive.writestr(name + suffix, b"test file")
            self.write_manifest(directory)
            with self.assertRaisesRegex(ValueError, "unexpected public Maven path"):
                publisher.restore_bundle(COMMIT, directory / "restored")
            self.assertFalse((directory / "restored").exists())

    def test_signing_keeps_maven_bytes_and_passes_secrets_on_stdin(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, self.release_environment(), clear=True,
        ), patch.multiple(
            publisher, BUNDLE_DIR=Path(directory), SOURCE_RECEIPT=Path(directory) / "source-mirrors.json",
        ), patch.object(publisher.subprocess, "run") as run:
            directory = Path(directory)
            repository = directory / "repository"
            files = self.fixture_repository(repository)
            publisher.pack_repository(repository, directory / publisher.UNSIGNED_NAME)
            self.write_manifest(directory)

            def command(args, **kwargs):
                if "--detach-sign" in args:
                    Path(args[args.index("--output") + 1]).write_bytes(b"synthetic detached signature")

            run.side_effect = command
            private_key = directory / "key.asc"
            private_key.write_text("synthetic signing key")
            sign_variables = {
                "GPG_PRIVATE_KEY": str(private_key), "GPG_KEY_FINGERPRINT": "A" * 40,
                "MAVEN_GPG_PASSPHRASE": "synthetic-passphrase",
            }
            with patch.dict(os.environ, sign_variables):
                with self.assertRaisesRegex(ValueError, "GitHub source receipt is required"):
                    publisher.sign_verified_bundle()
                run.assert_not_called()
            self.write_source_receipt()
            with patch.dict(os.environ, sign_variables):
                publisher.sign_verified_bundle()
                signed = publisher.checked_signed_bundle(COMMIT)
            with ZipFile(signed) as archive:
                signature = next(name + ".asc" for name in files if name.endswith(".pom"))
                self.assertEqual(set(files) | {signature}, set(archive.namelist()))
                self.assertEqual(files, {name: archive.read(name) for name in files})
            self.assertEqual(4, run.call_count)
            import_key, sign, verify, cleanup = run.call_args_list
            self.assertIn("--passphrase-fd", import_key.args[0])
            self.assertEqual("synthetic-passphrase\n", import_key.kwargs["input"])
            self.assertIn("--passphrase-fd", sign.args[0])
            self.assertNotIn("synthetic-passphrase", sign.args[0])
            self.assertEqual("synthetic-passphrase\n", sign.kwargs["input"])
            self.assertIn("--verify", verify.args[0])
            self.assertEqual(["gpgconf", "--kill", "gpg-agent"], cleanup.args[0])
            self.assertEqual(sign.kwargs["env"]["GNUPGHOME"], cleanup.kwargs["env"]["GNUPGHOME"])


if __name__ == "__main__":
    unittest.main()
