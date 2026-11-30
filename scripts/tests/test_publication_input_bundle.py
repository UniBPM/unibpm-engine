import io
import os
import sys
import tarfile
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import publication_input_bundle as bundle


class PublicationInputBundleTest(unittest.TestCase):
    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        temporary = contexts.enter_context(tempfile.TemporaryDirectory())
        root = Path(temporary)
        reports = root / "build/reports"
        reports.mkdir(parents=True)
        self.jar_path = PurePosixPath("engine/target/engine.jar")
        self.jar = root / self.jar_path
        self.jar.parent.mkdir(parents=True)
        self.jar.write_bytes(b"verified JAR bytes")
        self.pom_path = PurePosixPath("engine/pom.xml")
        self.pom = root / self.pom_path
        self.pom.write_text("<project/>", encoding="utf-8")
        self.allowlist = root / "allowlist.txt"
        self.allowlist.write_text("fixture allowlist\n", encoding="utf-8")
        self.reactor = reports / "verification-reactor.txt"
        self.reactor.write_text("Result: SUCCESS\n", encoding="utf-8")
        self.consumer = reports / "publication-consumer-smoke.txt"
        self.archive = reports / "publication-inputs.tar.gz"
        contexts.enter_context(patch.multiple(
            bundle,
            ROOT=root,
            REPORT_DIR=reports,
            ALLOWLIST=self.allowlist,
            REACTOR_REPORT=self.reactor,
            CONSUMER_REPORT=self.consumer,
            ARCHIVE=self.archive,
            MANIFEST=reports / "publication-inputs.json",
        ))
        contexts.enter_context(patch.object(
            bundle, "allowlisted_paths", return_value=([self.jar_path], {self.pom_path})
        ))
        contexts.enter_context(patch.dict(os.environ, {"CI_COMMIT_SHA": "a" * 40, "CI_PIPELINE_ID": "42"}))
        bundle.create()
        self.jar.unlink()

    def mark_consumer_success(self):
        self.consumer.write_text("Result: SUCCESS\n", encoding="utf-8")
        bundle.record_consumer()

    def rewrite_archive(self, *contents):
        with tarfile.open(self.archive, "w:gz") as archive:
            for content in contents:
                member = tarfile.TarInfo(str(self.jar_path))
                member.size = len(content)
                archive.addfile(member, io.BytesIO(content))

    def test_restores_exact_consumer_verified_jar_on_each_attempt(self):
        bundle.restore()
        self.mark_consumer_success()
        for _ in range(2):
            self.jar.unlink()
            bundle.restore(require_consumer=True)
            self.assertEqual(b"verified JAR bytes", self.jar.read_bytes())

    def test_rejects_inputs_from_another_commit_or_pipeline(self):
        for name, value in (("CI_COMMIT_SHA", "b" * 40), ("CI_PIPELINE_ID", "43")):
            with self.subTest(variable=name), patch.dict(os.environ, {name: value}):
                with self.assertRaisesRegex(SystemExit, "different commit or pipeline"):
                    bundle.restore()
                self.assertFalse(self.jar.exists())

    def test_rejects_pom_drift(self):
        self.pom.write_text("<project>different</project>", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "publication POMs differ"):
            bundle.restore()

    def test_public_staging_requires_the_verified_runtime_outputs(self):
        bundle.restore()
        bundle.verify_current_outputs()
        self.jar.write_bytes(b"different JAR after verification")
        with self.assertRaisesRegex(SystemExit, "publication output differs from the verified build"):
            bundle.verify_current_outputs()

    def test_rejects_unverified_or_stale_consumer_report(self):
        with self.assertRaisesRegex(SystemExit, "fresh-consumer success report is missing"):
            bundle.restore(require_consumer=True)
        self.consumer.write_text("Result: SUCCESS\n", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "fresh-consumer did not verify this"):
            bundle.restore(require_consumer=True)
        bundle.record_consumer()
        self.jar.write_bytes(b"new build attempt in the same pipeline")
        bundle.create()
        self.jar.unlink()
        with self.assertRaisesRegex(SystemExit, "fresh-consumer did not verify this"):
            bundle.restore(require_consumer=True)

    def test_rejects_tampered_jar_before_replacing_destination(self):
        self.rewrite_archive(b"tampered")
        self.jar.write_bytes(b"previous destination")
        with self.assertRaisesRegex(SystemExit, "failed SHA-256 validation"):
            bundle.restore()
        self.assertEqual(b"previous destination", self.jar.read_bytes())
        self.assertFalse(self.jar.with_suffix(".jar.ci-restore").exists())

    def test_rejects_duplicate_members(self):
        self.rewrite_archive(b"verified JAR bytes", b"verified JAR bytes")
        with self.assertRaisesRegex(SystemExit, "archive has missing, extra, or non-file members"):
            bundle.restore()
        self.assertFalse(self.jar.exists())
