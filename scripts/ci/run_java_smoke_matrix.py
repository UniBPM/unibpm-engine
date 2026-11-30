#!/usr/bin/env python3
"""Run the packaged archives on every supported Java release family."""

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]


def download_runtime(major, directory):
    architecture = {"x86_64": "x64", "aarch64": "aarch64"}.get(platform.machine())
    if architecture is None or platform.system() != "Linux":
        raise RuntimeError("The CI runtime download requires an x86-64 or AArch64 Linux runner")
    query = urlencode({"architecture": architecture, "image_type": "jre", "os": "linux",
                       "vendor": "eclipse", "page_size": 1})
    endpoint = f"https://api.adoptium.net/v3/assets/feature_releases/{major}/ga?{query}"
    metadata_request = Request(endpoint, headers={"User-Agent": "UniBPM-CI"})
    with urlopen(metadata_request, timeout=30) as response:
        releases = json.load(response)
    package = releases[0]["binaries"][0]["package"]
    if (not package["link"].startswith("https://github.com/adoptium/temurin")
            or not re.fullmatch(r"[a-f0-9]{64}", package["checksum"])):
        raise RuntimeError(f"Unexpected Temurin package metadata for Java {major}")
    print(f"Testing {releases[0]['release_name']} ({package['checksum']})", flush=True)
    archive = directory / "temurin.tar.gz"
    digest = hashlib.sha256()
    with urlopen(package["link"], timeout=60) as response, archive.open("wb") as output:
        for chunk in iter(lambda: response.read(1024 * 1024), b""):
            output.write(chunk)
            digest.update(chunk)
    if archive.stat().st_size != package["size"] or digest.hexdigest() != package["checksum"]:
        raise RuntimeError(f"Temurin archive verification failed for Java {major}")
    runtime = directory / "runtime"
    runtime.mkdir()
    with tarfile.open(archive) as source:
        source.extractall(runtime, filter="data")
    homes = sorted(path.parent.parent for path in runtime.glob("*/bin/java"))
    if len(homes) != 1:
        raise RuntimeError(f"Expected one Temurin runtime for Java {major}")
    return homes[0]


def smoke(major, home):
    java = home / "bin/java"
    version = subprocess.run([str(java), "-XshowSettings:properties", "-version"],
                             check=True, capture_output=True, text=True)
    match = re.search(r"^\s*java\.specification\.version\s*=\s*(\d+)\s*$",
                      version.stdout + version.stderr, re.M)
    if not match or int(match.group(1)) != major:
        raise RuntimeError(f"Expected Java {major} at {java}")
    env = dict(os.environ, JAVA_HOME=str(home), PATH=f"{home / 'bin'}:{os.environ['PATH']}")
    for boot in ([3, 4] if major in (17, 21) else [4]):
        print(f"Run {boot} on Java {major}", flush=True)
        subprocess.run([sys.executable, "scripts/ci/smoke_camunda_run.py", "--boot", str(boot),
                        "--reports", f"build/reports/camunda-run/boot-{boot}-java-{major}"],
                       cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    smoke(17, Path(shutil.which("java")).resolve().parent.parent)
    for major in range(18, 28):
        with tempfile.TemporaryDirectory(prefix=f"run-java-{major}-") as directory:
            smoke(major, download_runtime(major, Path(directory)))
