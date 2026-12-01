import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import publish_public_release as publisher


COMMIT = "a" * 40
TAG = "b" * 40
GITHUB = "https://github.com/example/engine"
IDENTITY = {"commit": COMMIT, "tagObject": TAG}


class PublicReleaseTest(unittest.TestCase):
    def test_requires_source_approval_before_connecting(self):
        with patch.dict(os.environ, {"PUBLIC_SOURCE_APPROVED_TAG_OBJECT": "c" * 40}, clear=True), patch.object(
            publisher, "mirror_git",
        ) as git:
            with self.assertRaisesRegex(ValueError, "reviewed Git tag"):
                publisher.publish_sources(IDENTITY)
            git.assert_not_called()

    def test_pushes_only_the_approved_tag_and_checks_it_anonymously(self):
        variables = {
            "PUBLIC_SOURCE_APPROVED_TAG_OBJECT": TAG,
            "PUBLIC_SOURCE_GITHUB_URL": GITHUB,
            "PUBLIC_SOURCE_GITHUB_TOKEN": "dummy-gh",
        }
        advertised = f"{TAG}\t{publisher.TAG_REF}\n{COMMIT}\t{publisher.TAG_REF}^{{}}\n"
        with patch.dict(os.environ, variables, clear=True), patch.object(
            publisher, "mirror_git", side_effect=["", "", advertised],
        ) as git, patch.object(publisher, "write_receipt") as receipt:
            publisher.publish_sources(IDENTITY)
            operations = [call.args[0] for call in git.call_args_list]
            self.assertEqual(["ls-remote", "push", "ls-remote"], operations)
            push = git.call_args_list[1]
            self.assertEqual(GITHUB, push.args[1])
            self.assertEqual((f"{TAG}:{publisher.TAG_REF}",), push.kwargs["refs"])
            self.assertTrue(push.kwargs["authorization"].startswith("Basic "))
            self.assertNotIn("PUBLIC_SOURCE_GITHUB_TOKEN", os.environ)
            receipt.assert_called_once_with(publisher.maven.SOURCE_RECEIPT, IDENTITY, github=GITHUB)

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


if __name__ == "__main__":
    unittest.main()
