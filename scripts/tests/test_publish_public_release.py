import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import publish_public_release as publisher


COMMIT = "a" * 40
TAG = "b" * 40
GITHUB = "https://github.com/example/engine"
IDENTITY = {"commit": COMMIT, "tagObject": TAG}
SOURCE_ENV = {
    "PUBLIC_SOURCE_APPROVED_TAG_OBJECT": TAG,
    "PUBLIC_SOURCE_GITHUB_URL": GITHUB,
    "PUBLIC_SOURCE_GITHUB_TOKEN": "dummy-gh",
}


class PublicReleaseTest(unittest.TestCase):
    def test_requires_source_approval_before_connecting(self):
        with patch.dict(os.environ, {"PUBLIC_SOURCE_APPROVED_TAG_OBJECT": "c" * 40}, clear=True), patch.object(
            publisher, "mirror_git",
        ) as git:
            with self.assertRaisesRegex(ValueError, "reviewed Git tag"):
                publisher.publish_sources(IDENTITY)
            git.assert_not_called()

    def test_pushes_only_the_approved_main_and_tag_atomically(self):
        tag = f"{TAG}\t{publisher.TAG_REF}\n{COMMIT}\t{publisher.TAG_REF}^{{}}\n"
        main = f"{COMMIT}\trefs/heads/main\n"
        with patch.dict(os.environ, SOURCE_ENV, clear=True), patch.object(
            publisher, "mirror_git", side_effect=["", "", "", tag, main],
        ) as git, patch.object(publisher, "write_receipt") as receipt:
            publisher.publish_sources(IDENTITY)
        operations = [request.args[0] for request in git.call_args_list]
        self.assertEqual(["ls-remote", "ls-remote", "push", "ls-remote", "ls-remote"], operations)
        push = git.call_args_list[2]
        self.assertEqual(GITHUB, push.args[1])
        self.assertIn("--atomic", push.args)
        self.assertNotIn("--force", push.args)
        self.assertNotIn("--force-with-lease", push.args)
        self.assertCountEqual(
            [f"{TAG}:{publisher.TAG_REF}", f"{COMMIT}:refs/heads/main"], push.kwargs["refs"],
        )
        self.assertTrue(push.kwargs["authorization"].startswith("Basic "))
        for request in (*git.call_args_list[:2], *git.call_args_list[-2:]):
            self.assertIsNone(request.kwargs.get("authorization"))
        receipt.assert_called_once_with(publisher.maven.SOURCE_RECEIPT, IDENTITY, github=GITHUB, mainCommit=COMMIT)

    def test_resumes_sources_without_repeating_an_existing_ref(self):
        for tag_present, main_present in ((True, False), (False, True), (True, True)):
            with self.subTest(tag_present=tag_present, main_present=main_present), patch.dict(
                os.environ, SOURCE_ENV, clear=True,
            ), patch.object(
                publisher, "verify_remote_tag", side_effect=[tag_present, True],
            ), patch.object(
                publisher, "remote_main", side_effect=[COMMIT if main_present else None, COMMIT],
            ), patch.object(publisher, "mirror_git") as git, patch.object(publisher, "write_receipt") as receipt:
                publisher.publish_sources(IDENTITY)
                if tag_present and main_present:
                    git.assert_not_called()
                else:
                    git.assert_called_once()
                    self.assertEqual("push", git.call_args.args[0])
                    self.assertIn("--atomic", git.call_args.args)
                    pending = f"{COMMIT}:refs/heads/main" if tag_present else f"{TAG}:{publisher.TAG_REF}"
                    self.assertEqual((pending,), git.call_args.kwargs["refs"])
                receipt.assert_called_once_with(
                    publisher.maven.SOURCE_RECEIPT, IDENTITY, github=GITHUB, mainCommit=COMMIT,
                )

    def test_existing_main_updates_via_non_force_fast_forward(self):
        with patch.dict(os.environ, SOURCE_ENV, clear=True), patch.object(
            publisher, "verify_remote_tag", return_value=True,
        ), patch.object(
            publisher, "remote_main", side_effect=["c" * 40, COMMIT],
        ), patch.object(publisher, "mirror_git") as git, patch.object(publisher, "write_receipt") as receipt:
            publisher.publish_sources(IDENTITY)
        git.assert_called_once()
        self.assertIn("--atomic", git.call_args.args)
        self.assertNotIn("--force", git.call_args.args)
        self.assertNotIn("--force-with-lease", git.call_args.args)
        self.assertEqual((f"{COMMIT}:refs/heads/main",), git.call_args.kwargs["refs"])
        receipt.assert_called_once_with(publisher.maven.SOURCE_RECEIPT, IDENTITY, github=GITHUB, mainCommit=COMMIT)

    def test_main_readback_failure_cannot_produce_a_receipt(self):
        with patch.dict(os.environ, SOURCE_ENV, clear=True), patch.object(
            publisher, "verify_remote_tag", return_value=True,
        ), patch.object(publisher, "remote_main", side_effect=[None, "c" * 40]), patch.object(
            publisher, "mirror_git",
        ) as git, patch.object(publisher, "write_receipt") as receipt:
            with self.assertRaisesRegex(ValueError, "main"):
                publisher.publish_sources(IDENTITY)
            git.assert_called_once()
            receipt.assert_not_called()

    def test_divergent_main_rejected_by_remote_cannot_produce_a_receipt(self):
        with patch.dict(os.environ, SOURCE_ENV, clear=True), patch.object(
            publisher, "verify_remote_tag", return_value=False,
        ), patch.object(publisher, "remote_main", return_value="c" * 40), patch.object(
            publisher, "mirror_git", side_effect=RuntimeError("non-fast-forward"),
        ), patch.object(publisher, "write_receipt") as receipt:
            with self.assertRaisesRegex(RuntimeError, "non-fast-forward"):
                publisher.publish_sources(IDENTITY)
            receipt.assert_not_called()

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

    def test_main_probe_is_anonymous_and_requests_only_main(self):
        advertised = f"{COMMIT}\trefs/heads/main\n"
        with patch.dict(os.environ, SOURCE_ENV, clear=True), patch.object(
            publisher.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout=advertised),
        ) as run:
            self.assertEqual(COMMIT, publisher.remote_main(GITHUB))
            self.assertEqual("ls-remote", run.call_args.args[0][1])
            self.assertEqual([GITHUB + ".git", "refs/heads/main"], run.call_args.args[0][-2:])
            env = run.call_args.kwargs["env"]
            self.assertEqual("0", env["GIT_TERMINAL_PROMPT"])
            self.assertFalse(any(value.startswith("Authorization:") for value in env.values()))

    def test_main_probe_rejects_malformed_advertisement(self):
        for response in ("not-a-sha\trefs/heads/main", f"{COMMIT}\trefs/heads/another"):
            with self.subTest(response=response), patch.object(publisher, "mirror_git", return_value=response):
                with self.assertRaisesRegex(ValueError, "main"):
                    publisher.remote_main(GITHUB)

    def test_conflicting_remote_tag_blocks_release(self):
        with patch.object(publisher, "mirror_git", return_value=f"{COMMIT}\t{publisher.TAG_REF}\n"):
            with self.assertRaisesRegex(ValueError, "differs from the approved tag"):
                publisher.verify_remote_tag(GITHUB, IDENTITY, allow_missing=True)

    def test_push_without_anonymous_readback_cannot_produce_a_receipt(self):
        with patch.dict(os.environ, {
            "PUBLIC_SOURCE_APPROVED_TAG_OBJECT": TAG,
            "PUBLIC_SOURCE_GITHUB_URL": GITHUB,
            "PUBLIC_SOURCE_GITHUB_TOKEN": "dummy-gh",
        }, clear=True), patch.object(publisher, "mirror_git", return_value=""), patch.object(
            publisher, "write_receipt",
        ) as receipt:
            with self.assertRaisesRegex(ValueError, "differs from the approved tag"):
                publisher.publish_sources(IDENTITY)
            receipt.assert_not_called()


class PublicRunPublicationTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.version = publisher.maven.FORK_VERSION
        self.identity = {**IDENTITY, "version": self.version, "pipelineId": "123", "format": 2}
        self.archives = [self.root / f"unibpm-engine-run-boot4-{self.version}.{suffix}"
                         for suffix in ("zip", "tar.gz")]
        for archive in self.archives:
            archive.write_bytes(f"synthetic {archive.suffix} archive".encode())
        self.notes = self.root / "RELEASE-NOTES.ru.md"
        self.notes.write_text("# UniBPM Engine\n\nПубличный выпуск\n", encoding="utf-8")
        self.notes_text = self.notes.read_text(encoding="utf-8")
        self.checksums = "".join(f"{self.sha256(archive)}  {archive.name}\n" for archive in self.archives)
        self.checksum_file = self.root / "SHA256SUMS"
        self.files = [*self.archives, self.checksum_file, self.notes]
        for major in range(17, 28):
            report_dir = self.root / f"boot-4-java-{major}"
            report_dir.mkdir()
            (report_dir / "archive.sha256").write_text(self.checksums, encoding="utf-8")
            (report_dir / "junit.xml").write_text(
                '<testsuite tests="1" failures="0" errors="0"><testcase name="smoke"/></testsuite>',
                encoding="utf-8",
            )
        locations = patch.multiple(
            publisher, RUN_OUTPUT=self.root, RUN_REPORTS=self.root, RELEASE_NOTES=self.notes, create=True,
        )
        locations.start()
        self.addCleanup(locations.stop)

    @staticmethod
    def sha256(file):
        return hashlib.sha256(file.read_bytes()).hexdigest()

    def asset(self, file):
        return {"name": file.name, "state": "uploaded", "size": file.stat().st_size,
                "digest": f"sha256:{self.sha256(file)}"}

    def release(self, files=(), *, draft=True):
        return {"id": 123, "tag_name": self.version, "draft": draft, "body": self.notes_text,
                "assets": [self.asset(file) for file in files]}

    def write_security_evidence(self):
        run_sbom = self.root / "unibpm-run-4-sbom.cdx.json"
        webapp_sbom = self.root / "webapp-dependencies.cdx.json"
        run_sbom.write_text(json.dumps({"metadata": {"component": {"hashes": [
            {"alg": "SHA-256", "content": self.sha256(self.archives[0])},
        ]}}}), encoding="utf-8")
        webapp_sbom.write_text("{}", encoding="utf-8")
        for scope, directory, sbom in (
            ("run4", "run-4-dependency-scan", run_sbom),
            ("webapp", "webapp-dependency-scan", webapp_sbom),
        ):
            report = self.root / directory / "fork-dependency-scan-triage.json"
            report.parent.mkdir()
            report.write_text(json.dumps({
                "scope": scope, "sbomSha256": self.sha256(sbom), "blockingFindings": 0, "policyError": None,
            }), encoding="utf-8")

    def test_run_security_matches_the_archive_and_the_scanned_webapp_inventory(self):
        self.write_security_evidence()
        with patch.object(publisher.maven.build_inputs, "REPORT_DIR", self.root):
            publisher.verify_run_security(self.archives[0])
            (self.root / "webapp-dependencies.cdx.json").write_text('{"different":true}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "webapp dependency scan did not approve"):
                publisher.verify_run_security(self.archives[0])
            self.archives[0].write_bytes(b"rebuilt ZIP")
            with self.assertRaisesRegex(ValueError, "Run SBOM does not describe this archive"):
                publisher.verify_run_security(self.archives[0])

    def public_digests(self):
        hashes = {f"{GITHUB}/releases/download/{self.version}/{file.name}":
                  (file.stat().st_size, self.sha256(file)) for file in self.files}

        def download(url, size):
            expected_size, sha256 = hashes[url]
            self.assertEqual(expected_size, size)
            return sha256

        return download

    def test_run_files_produce_checksums_and_attach_tagged_notes(self):
        files, notes = publisher.run_files(self.root)
        self.assertEqual(self.files, files)
        self.assertEqual(self.checksums, self.checksum_file.read_text(encoding="utf-8"))
        self.assertEqual(self.notes_text, notes)

    def test_run_files_reject_mismatch_on_last_supported_java(self):
        report = self.root / "boot-4-java-27/archive.sha256"
        report.write_text(self.checksums.splitlines(keepends=True)[0], encoding="utf-8")
        with self.assertRaises(ValueError):
            publisher.run_files(self.root)
        self.assertFalse(self.checksum_file.exists())

    def test_run_files_reject_the_correct_digests_without_successful_smoke(self):
        report = self.root / "boot-4-java-26/junit.xml"
        for tests, failures, errors, skipped in ((1, 1, 0, 0), (1, 0, 1, 0), (0, 0, 0, 0), (1, 0, 0, 1)):
            with self.subTest(tests=tests, failures=failures, errors=errors, skipped=skipped):
                report.write_text(
                    f'<testsuite tests="{tests}" failures="{failures}" errors="{errors}" skipped="{skipped}"/>',
                    encoding="utf-8",
                )
                with self.assertRaises(ValueError):
                    publisher.run_files(self.root)
        report.unlink()
        with self.assertRaises((OSError, ValueError)):
            publisher.run_files(self.root)

    def test_run_files_reject_empty_release_notes(self):
        self.notes.write_text(" \n", encoding="utf-8")
        with self.assertRaises(ValueError):
            publisher.run_files(self.root)

    def test_run_command_uses_the_protected_release_identity(self):
        with patch.object(sys, "argv", ["publish_public_release.py", "run"]), patch.object(
            publisher.maven, "verify_release_ref", return_value=COMMIT,
        ) as verify, patch.object(
            publisher.maven, "release_identity", return_value=self.identity,
        ) as identity, patch.object(publisher, "publish_run") as publish:
            publisher.main()
        verify.assert_called_once_with()
        identity.assert_called_once_with(COMMIT)
        publish.assert_called_once()
        self.assertEqual(self.identity, publish.call_args.args[0])

    def test_publish_run_requires_matching_source_receipt_and_remote_tag(self):
        for invalid in ("receipt", "tag"):
            with self.subTest(invalid=invalid), patch.dict(
                os.environ, {"PUBLIC_SOURCE_GITHUB_TOKEN": "dummy-gh"}, clear=True,
            ), patch.object(
                publisher.maven, "check_source_receipt", return_value={"github": GITHUB},
            ) as source, patch.object(publisher, "verify_remote_tag") as git, patch.object(
                publisher, "github_release",
            ) as github, patch.object(publisher, "write_receipt") as receipt:
                (source if invalid == "receipt" else git).side_effect = ValueError("invalid source")
                with self.assertRaisesRegex(ValueError, "invalid source"):
                    publisher.publish_run(self.identity, self.root)
                source.assert_called_once_with(COMMIT)
                github.assert_not_called()
                receipt.assert_not_called()

    def test_publish_run_records_the_same_release_identity(self):
        evidence = {"example.zip": {"sha256": "0" * 64, "url": GITHUB}}
        with patch.dict(os.environ, {"PUBLIC_SOURCE_GITHUB_TOKEN": "dummy-gh"}, clear=True), patch.object(
            publisher.maven, "check_source_receipt", return_value={"github": GITHUB},
        ) as source, patch.object(publisher, "verify_remote_tag") as git, patch.object(
            publisher, "verify_run_security",
        ) as security, patch.object(
            publisher, "github_release", return_value=evidence,
        ) as github, patch.object(publisher, "write_receipt") as receipt:
            publisher.publish_run(self.identity, self.root)
            source.assert_called_once_with(COMMIT)
            git.assert_called_once_with(GITHUB, self.identity)
            security.assert_called_once_with(self.archives[0])
            github.assert_called_once_with(GITHUB, self.identity, self.files, self.notes_text, "dummy-gh")
            self.assertNotIn("PUBLIC_SOURCE_GITHUB_TOKEN", os.environ)
            self.assertEqual("public-run-publication.json", receipt.call_args.args[0].name)
            self.assertEqual(self.identity, receipt.call_args.args[1])
            self.assertEqual(evidence, receipt.call_args.kwargs["gitHub"])

    def test_github_creates_draft_then_publishes_all_verified_assets(self):
        self.checksum_file.write_text(self.checksums, encoding="utf-8")
        responses = iter([[], self.release(), *(self.asset(file) for file in self.files),
                          self.release(self.files), self.release(self.files, draft=False)])
        uploaded = []

        def github_request(host, _path, _token, **kwargs):
            if host == "uploads.github.com":
                uploaded.append(kwargs["body"].read())
            return next(responses)

        with patch.object(publisher, "github_request", side_effect=github_request) as api, patch.object(
            publisher, "verify_remote_tag",
        ) as tag, patch.object(publisher, "anonymous_sha256", side_effect=self.public_digests()):
            verified = publisher.github_release(GITHUB, self.identity, self.files, self.notes_text, "dummy-gh")
        self.assertEqual(
            {file.name: self.sha256(file) for file in self.files},
            {name: entry["sha256"] for name, entry in verified.items()},
        )
        self.assertEqual([file.read_bytes() for file in self.files], uploaded)
        methods = [request.kwargs.get("method", "GET") for request in api.call_args_list]
        self.assertEqual(["GET", "POST", *(["POST"] * len(self.files)), "GET", "PATCH"], methods)
        create = json.loads(api.call_args_list[1].kwargs["body"])
        self.assertEqual(self.version, create["tag_name"])
        self.assertEqual(COMMIT, create["target_commitish"])
        self.assertEqual(self.notes_text, create["body"])
        self.assertTrue(create["draft"])
        for request, file in zip(api.call_args_list[2:2 + len(self.files)], self.files):
            self.assertEqual("uploads.github.com", request.args[0])
            self.assertTrue(request.args[1].endswith(f"assets?name={file.name}"))
            self.assertEqual(str(file.stat().st_size), request.kwargs["headers"]["Content-Length"])
        self.assertFalse(json.loads(api.call_args_list[-1].kwargs["body"])["draft"])
        tag.assert_called_once_with(GITHUB, self.identity)

    def test_github_retry_reuses_completed_assets_in_the_draft(self):
        self.checksum_file.write_text(self.checksums, encoding="utf-8")
        done = self.files[:-1]
        missing = self.files[-1]
        responses = [[self.release(done)], self.asset(missing), self.release(self.files),
                     self.release(self.files, draft=False)]
        with patch.object(publisher, "github_request", side_effect=responses) as api, patch.object(
            publisher, "verify_remote_tag",
        ), patch.object(publisher, "anonymous_sha256", side_effect=self.public_digests()):
            publisher.github_release(GITHUB, self.identity, self.files, self.notes_text, "dummy-gh")
        mutations = [request for request in api.call_args_list if request.kwargs.get("method") == "POST"]
        self.assertEqual(1, len(mutations))
        self.assertEqual("uploads.github.com", mutations[0].args[0])
        self.assertTrue(mutations[0].args[1].endswith(f"assets?name={missing.name}"))

    def test_github_retry_of_published_release_performs_no_writes(self):
        self.checksum_file.write_text(self.checksums, encoding="utf-8")
        with patch.object(
            publisher, "github_request", return_value=[self.release(self.files, draft=False)],
        ) as api, patch.object(publisher, "anonymous_sha256", side_effect=self.public_digests()) as download:
            publisher.github_release(GITHUB, self.identity, self.files, self.notes_text, "dummy-gh")
        self.assertTrue(all(request.kwargs.get("method", "GET") == "GET" for request in api.call_args_list))
        self.assertEqual(len(self.files), download.call_count)

    def test_github_conflicting_asset_stops_retry_before_uploading(self):
        self.checksum_file.write_text(self.checksums, encoding="utf-8")
        draft = self.release(self.files[-1:])
        draft["assets"][0]["digest"] = "sha256:" + "0" * 64
        with patch.object(publisher, "github_request", return_value=[draft]) as api:
            with self.assertRaises(ValueError):
                publisher.github_release(GITHUB, self.identity, self.files, self.notes_text, "dummy-gh")
        api.assert_called_once()
        self.assertEqual("GET", api.call_args.kwargs.get("method", "GET"))

    def test_github_retries_the_empty_placeholder_in_a_draft(self):
        self.checksum_file.write_text(self.checksums, encoding="utf-8")
        draft = self.release(self.files[1:])
        draft["assets"].append({
            "id": 456, "name": self.files[0].name, "state": "starter", "size": 0,
        })
        responses = [[draft], None, self.asset(self.files[0]), self.release(self.files), {}]
        with patch.object(publisher, "github_request", side_effect=responses) as api, patch.object(
            publisher, "verify_remote_tag",
        ), patch.object(publisher, "anonymous_sha256", side_effect=self.public_digests()):
            publisher.github_release(GITHUB, self.identity, self.files, self.notes_text, "dummy-gh")
        self.assertEqual("DELETE", api.call_args_list[1].kwargs["method"])
        self.assertTrue(api.call_args_list[1].args[1].endswith("/releases/assets/456"))
        self.assertEqual("POST", api.call_args_list[2].kwargs["method"])

    def test_github_rechecks_remote_tag_before_publishing_draft(self):
        self.checksum_file.write_text(self.checksums, encoding="utf-8")
        draft = self.release(self.files)
        with patch.object(publisher, "github_request", side_effect=[[draft], draft]) as api, patch.object(
            publisher, "verify_remote_tag", side_effect=ValueError("remote tag changed"),
        ), patch.object(publisher, "anonymous_sha256") as download:
            with self.assertRaisesRegex(ValueError, "remote tag changed"):
                publisher.github_release(GITHUB, self.identity, self.files, self.notes_text, "dummy-gh")
        self.assertTrue(all(request.kwargs.get("method", "GET") == "GET" for request in api.call_args_list))
        download.assert_not_called()

    def test_github_readback_mismatch_cannot_produce_a_receipt(self):
        self.checksum_file.write_text(self.checksums, encoding="utf-8")
        with patch.dict(os.environ, {"PUBLIC_SOURCE_GITHUB_TOKEN": "dummy-gh"}, clear=True), patch.object(
            publisher.maven, "check_source_receipt", return_value={"github": GITHUB},
        ), patch.object(publisher, "verify_remote_tag"), patch.object(publisher, "verify_run_security"), patch.object(
            publisher, "github_request", return_value=[self.release(self.files, draft=False)],
        ), patch.object(publisher, "anonymous_sha256", return_value="0" * 64), patch.object(
            publisher, "write_receipt",
        ) as receipt:
            with self.assertRaisesRegex(ValueError, "anonymous GitHub download differs"):
                publisher.publish_run(self.identity, self.root)
        receipt.assert_not_called()


if __name__ == "__main__":
    unittest.main()
