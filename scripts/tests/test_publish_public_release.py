import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import publish_public_release as publisher


COMMIT = "a" * 40
TAG = "b" * 40
GITHUB = "https://github.com/example/engine"
GITFLIC = "https://gitflic.ru/project/example/engine"
IDENTITY = {"commit": COMMIT, "tagObject": TAG}


class PublicReleaseTest(unittest.TestCase):
    def test_requires_source_approval_before_connecting(self):
        with patch.dict(os.environ, {"PUBLIC_SOURCE_APPROVED_TAG_OBJECT": "c" * 40}, clear=True), patch.object(
            publisher, "mirror_git",
        ) as git:
            with self.assertRaisesRegex(ValueError, "reviewed Git tag"):
                publisher.publish_sources(IDENTITY)
            git.assert_not_called()

    def test_pushes_only_the_approved_tag_and_checks_both_mirrors(self):
        variables = {
            "PUBLIC_SOURCE_APPROVED_TAG_OBJECT": TAG,
            "PUBLIC_SOURCE_GITHUB_URL": GITHUB,
            "PUBLIC_SOURCE_GITFLIC_URL": GITFLIC,
            "PUBLIC_SOURCE_GITHUB_TOKEN": "dummy-gh",
            "PUBLIC_SOURCE_GITFLIC_USERNAME": "example",
            "PUBLIC_SOURCE_GITFLIC_TOKEN": "dummy-gf",
        }
        advertised = f"{TAG}\t{publisher.TAG_REF}\n{COMMIT}\t{publisher.TAG_REF}^{{}}\n"
        with patch.dict(os.environ, variables, clear=True), patch.object(
            publisher, "mirror_git", side_effect=["", advertised, "", advertised, advertised],
        ) as git, patch.object(publisher, "write_receipt") as receipt:
            publisher.publish_sources(IDENTITY)
            operations = [call.args[0] for call in git.call_args_list]
            self.assertEqual(["ls-remote", "ls-remote", "push", "ls-remote", "ls-remote"], operations)
            push = git.call_args_list[2]
            self.assertEqual(GITHUB, push.args[1])
            self.assertEqual((f"{publisher.TAG_REF}:{publisher.TAG_REF}",), push.kwargs["refs"])
            self.assertTrue(push.kwargs["authorization"].startswith("Basic "))
            self.assertNotIn("PUBLIC_SOURCE_GITHUB_TOKEN", os.environ)
            receipt.assert_called_once_with(publisher.maven.SOURCE_RECEIPT, IDENTITY, github=GITHUB, gitflic=GITFLIC)

    def test_anonymous_git_has_no_credentials_or_non_release_refspec(self):
        with patch.dict(os.environ, {"GIT_TRACE_CURL": "1", "GIT_CONFIG_COUNT": "2"}, clear=True), patch.object(
            publisher.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout=""),
        ) as run:
            publisher.verify_remote_tag(GITHUB, IDENTITY, allow_missing=True)
            args = run.call_args.args[0]
            self.assertEqual(["git", "ls-remote", "--tags", GITHUB + ".git",
                              publisher.TAG_REF, publisher.TAG_REF + "^{}"], args)
            env = run.call_args.kwargs["env"]
            self.assertEqual("0", env["GIT_TERMINAL_PROMPT"])
            self.assertNotIn("GIT_TRACE_CURL", env)
            self.assertFalse(any(value.startswith("Authorization:") for value in env.values()))

    def test_conflicting_remote_tag_blocks_release(self):
        with patch.object(publisher, "mirror_git", return_value=f"{COMMIT}\t{publisher.TAG_REF}\n"):
            with self.assertRaisesRegex(ValueError, "differs from the approved tag"):
                publisher.verify_remote_tag(GITHUB, IDENTITY, allow_missing=True)

    def test_object_resume_only_accepts_identical_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            asset = Path(directory) / "artifact.jar"
            asset.write_bytes(b"synthetic release input")
            digest = publisher.maven.sha256_file(asset)
            base = "https://storage.yandexcloud.net/example"
            missing = HTTPError(base + "/artifact.jar", 404, "absent", {}, None)
            with patch.object(publisher, "anonymous_sha256", side_effect=[missing, digest]), patch.object(
                publisher, "put_object",
            ) as put:
                self.assertEqual(
                    {"url": base + "/artifact.jar", "sha256": digest},
                    publisher.publish_object(base, "artifact.jar", asset, "dummy credentials"),
                )
                put.assert_called_once_with(base + "/artifact.jar", asset, digest, "dummy credentials")
            with patch.object(publisher, "anonymous_sha256", return_value="0" * 64), patch.object(
                publisher, "put_object",
            ) as put:
                with self.assertRaisesRegex(ValueError, "differs from the verified release file"):
                    publisher.publish_object(base, "artifact.jar", asset, "dummy credentials")
                put.assert_not_called()

    def test_run_requires_both_archive_checksums_for_every_java_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notes = root / "release.md"
            notes.write_text("# Release notes\n")
            files = [root / f"{publisher.RUN_NAME}.{suffix}" for suffix in ("zip", "tar.gz")]
            for path in files:
                path.write_bytes(path.name.encode())
            checksums = "".join(f"{publisher.maven.sha256_file(path)}  {path.name}\n" for path in files)
            for java in range(17, 28):
                report = root / f"boot-4-java-{java}/archive.sha256"
                report.parent.mkdir()
                report.write_text(checksums)
            with patch.multiple(publisher, RUN_OUTPUT=root, RUN_REPORTS=root, RELEASE_NOTES=notes):
                paths, content = publisher.run_files(root)
                self.assertEqual([*files, root / "SHA256SUMS", notes], paths)
                self.assertEqual(checksums, paths[2].read_text())
                self.assertEqual(notes.read_text(), content)
                files[1].write_bytes(b"modified TAR.GZ")
                with self.assertRaisesRegex(ValueError, "Run archives differ"):
                    publisher.run_files(root)

    def test_russian_channel_rejects_a_resigned_bundle_before_uploading(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / "signed.zip"
            bundle.write_bytes(b"new signing output")
            central = root / "central.json"
            central.write_text(json.dumps({
                "gitCommitSha": COMMIT, "tagObject": TAG, "pipelineId": "123",
                "forkVersion": publisher.maven.FORK_VERSION,
                "deploymentState": "PUBLISHED", "signedSha256": "0" * 64, "anonymousFilesVerified": 5,
            }))
            with patch.multiple(
                publisher.maven, REPORT=central, check_source_receipt=lambda _: {},
                checked_signed_bundle=lambda _: bundle,
            ), patch.object(publisher, "storage_credentials") as storage:
                with self.assertRaisesRegex(ValueError, "differs from the files verified on Maven Central"):
                    publisher.publish_russian_maven({**IDENTITY, "pipelineId": "123"}, root)
                storage.assert_not_called()

    def test_github_validates_assets_before_publishing_the_draft(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.zip"
            path.write_bytes(b"sample")
            digest = publisher.maven.sha256_file(path)
            draft = {"id": 123, "tag_name": publisher.maven.FORK_VERSION, "body": "notes", "draft": True, "assets": []}
            asset = {"name": path.name, "state": "uploaded", "digest": f"sha256:{digest}"}
            ready = {**draft, "assets": [asset]}
            with patch.object(publisher, "github_request", side_effect=[[draft], asset, ready, {}]) as request, patch.object(
                publisher, "anonymous_sha256", return_value=digest,
            ), patch.object(
                publisher, "verify_remote_tag",
            ):
                receipt = publisher.github_release(GITHUB, IDENTITY, [path], "notes", "dummy-token")
                self.assertEqual(digest, receipt[path.name]["sha256"])
                self.assertEqual(["GET", "POST", "GET", "PATCH"],
                                 [call.kwargs.get("method", "GET") for call in request.call_args_list])
            with patch.object(publisher, "github_request", side_effect=[[draft], {**asset, "digest": "bad"}]) as request:
                with self.assertRaisesRegex(ValueError, "differs from the verified file"):
                    publisher.github_release(GITHUB, IDENTITY, [path], "notes", "dummy-token")
                self.assertEqual(2, request.call_count)
            extra = {**draft, "assets": [{"name": "other-file.zip"}]}
            with patch.object(publisher, "github_request", return_value=[extra]) as request:
                with self.assertRaisesRegex(ValueError, "unexpected assets"):
                    publisher.github_release(GITHUB, IDENTITY, [path], "notes", "dummy-token")
                request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
