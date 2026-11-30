import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request


MATRIX_PATH = Path(__file__).resolve().parents[1] / "ci/run_java_smoke_matrix.py"
SPEC = importlib.util.spec_from_file_location("run_java_smoke_matrix", MATRIX_PATH)
assert SPEC and SPEC.loader
MATRIX = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MATRIX)


class RunJavaSmokeMatrixTest(unittest.TestCase):
    def test_adoptium_metadata_request_identifies_the_ci_client(self):
        java = b"test runtime"
        archive_buffer = io.BytesIO()
        with tarfile.open(fileobj=archive_buffer, mode="w:gz") as archive:
            member = tarfile.TarInfo("jdk-18/bin/java")
            member.size = len(java)
            archive.addfile(member, io.BytesIO(java))
        archive_bytes = archive_buffer.getvalue()
        archive_url = "https://github.com/adoptium/temurin18-binaries/releases/download/jdk-18-test/temurin.tar.gz"
        package = {"link": archive_url, "checksum": hashlib.sha256(archive_bytes).hexdigest(),
                   "size": len(archive_bytes)}
        metadata = json.dumps([{"release_name": "jdk-18-test", "binaries": [{"package": package}]}]).encode()

        def open_url(request, *, timeout):
            url = request.full_url if isinstance(request, Request) else request
            if url == archive_url:
                return io.BytesIO(archive_bytes)
            self.assertTrue(url.startswith("https://api.adoptium.net/v3/assets/feature_releases/18/ga?"), url)
            if not isinstance(request, Request) or request.get_header("User-agent") != "UniBPM-CI":
                raise HTTPError(url, 403, "Forbidden", None, None)
            return io.BytesIO(metadata)

        with (tempfile.TemporaryDirectory() as directory,
              mock.patch.object(MATRIX.platform, "machine", return_value="x86_64"),
              mock.patch.object(MATRIX.platform, "system", return_value="Linux"),
              mock.patch.object(MATRIX, "urlopen", side_effect=open_url)):
            runtime = MATRIX.download_runtime(18, Path(directory))
            self.assertEqual(runtime, Path(directory) / "runtime/jdk-18")
            self.assertEqual((runtime / "bin/java").read_bytes(), java)
