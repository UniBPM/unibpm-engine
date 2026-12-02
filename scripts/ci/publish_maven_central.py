#!/usr/bin/env python3
"""Prepare or publish the public Maven bundle from a protected release tag."""

import argparse
import base64
import http.client
from itertools import chain
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
import publication_input_bundle as build_inputs
from merge_release_sboms import add_embedded_mybatis_libraries

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from fork_release import FORK_VERSION, ROOT  # noqa: E402
from check_maven_repository import sha256_file, sha256_stream  # noqa: E402
from public_maven_signing import sign_artifact  # noqa: E402
import public_maven_consumer  # noqa: E402


CENTRAL_HOST = "central.sonatype.com"
CENTRAL_USER_AGENT = f"UniBPM-Engine-Release/{FORK_VERSION}"
REPORT = ROOT / "build/reports/maven-central-publication.json"
BUNDLE_DIR = ROOT / "target/public-maven"
UNSIGNED_NAME = "unibpm-engine-public.zip"
MANIFEST_NAME = "unibpm-engine-public.json"
SIGNED_MANIFEST_NAME = "unibpm-engine-public-signed.json"
SOURCE_RECEIPT = ROOT / "build/reports/public-source-publication.json"
RELEASE_CREDENTIALS = (
    "MAVEN_CENTRAL_USERNAME", "MAVEN_CENTRAL_PASSWORD", "GPG_PRIVATE_KEY",
    "GPG_KEY_FINGERPRINT", "MAVEN_GPG_PASSPHRASE",
)
SELECTORS = ",".join((
    ":camunda-bom",
    ":camunda-bom-spring-boot-4",
    ":camunda-spring-boot-4-parent",
    ":camunda-engine-plugin-connect",
    ":camunda-connect-soap-http-client",
    ":camunda-spin-dataformat-xml-dom-jakarta",
    ":camunda-bpm-run-4",
    ":camunda-platform-7-keycloak-spring-7",
))


def verify_release_ref() -> str:
    if (os.environ.get("CI_SERVER_HOST") != "scm.reunico.com"
            or os.environ.get("CI_PROJECT_PATH") != "reunico/unibpm-engine"):
        raise ValueError("public release requires the Reunico GitLab engine project")
    commit_tag = os.environ.get("CI_COMMIT_TAG", "")
    if (os.environ.get("CI_COMMIT_REF_PROTECTED") != "true"
            or not re.fullmatch(r"7\.25\.[0-9]+", commit_tag) or commit_tag != FORK_VERSION):
        raise ValueError(f"public release requires protected tag {FORK_VERSION}")
    commit = os.environ.get("CI_COMMIT_SHA", "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("CI_COMMIT_SHA must identify the release commit")
    for ref in ("HEAD", f"refs/tags/{commit_tag}^{{commit}}"):
        actual = subprocess.check_output(["git", "rev-parse", "--verify", ref], cwd=ROOT, text=True).strip()
        if actual != commit:
            raise ValueError("checked-out commit and release tag must both match CI_COMMIT_SHA")
    return commit


def bundle_identity(commit: str) -> dict:
    pipeline_id = os.environ.get("CI_PIPELINE_ID", "")
    if not re.fullmatch(r"[0-9]+", pipeline_id):
        raise ValueError("CI_PIPELINE_ID must identify the release pipeline")
    return {"format": 2, "version": FORK_VERSION, "commit": commit, "pipelineId": pipeline_id}


def github_project_url() -> str:
    url = os.environ.get("PUBLIC_SOURCE_GITHUB_URL", "")
    if (not re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", url)
            or url.rsplit("/", 1)[-1] in (".", "..") or url.endswith(".git")):
        raise ValueError("PUBLIC_SOURCE_GITHUB_URL must be the HTTPS GitHub project URL")
    return url


def release_identity(commit: str) -> dict:
    tag_object = subprocess.check_output(
        ["git", "rev-parse", "--verify", f"refs/tags/{FORK_VERSION}"], cwd=ROOT, text=True,
    ).strip()
    return {**bundle_identity(commit), "tagObject": tag_object}


def check_source_receipt(commit: str) -> dict:
    if not SOURCE_RECEIPT.is_file():
        raise ValueError("the verified GitHub source receipt is required")
    receipt = json.loads(SOURCE_RECEIPT.read_text(encoding="utf-8"))
    if not isinstance(receipt, dict) or any(
        receipt.get(key) != value for key, value in release_identity(commit).items()
    ):
        raise ValueError("source receipt does not match the protected release tag and pipeline")
    if receipt.get("github") != github_project_url() or receipt.get("mainCommit") != commit:
        raise ValueError("source receipt does not match the public GitHub project and approved main commit")
    return receipt


def pack_repository(repository: Path, archive: Path) -> None:
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        for file in sorted(repository.rglob("*")):
            if file.is_file():
                output.write(file, file.relative_to(repository).as_posix())


def stage_repository(work: Path, release_source_url: str | None = None) -> Path:
    effective_pom = work / "effective-pom.xml"
    profiles = ["-Ppublic-release-docs"] if release_source_url else []
    subprocess.run([
        "./mvnw", "-B", "-ntp", "-pl", SELECTORS, "-am", *profiles,
        "org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom",
        f"-Doutput={effective_pom}",
    ], cwd=ROOT, check=True)
    repository = work / "repository"
    documentation = ["--with-documentation", "--project-url", release_source_url] if release_source_url else []
    subprocess.run([
        sys.executable, "scripts/prepare-public-maven-repository.py",
        "--effective-pom", str(effective_pom), "--output", str(repository), *documentation,
    ], cwd=ROOT, check=True)
    return repository


def prepare_bundle() -> None:
    for name in RELEASE_CREDENTIALS:
        os.environ.pop(name, None)
    identity = release_identity(verify_release_ref())
    source_url = github_project_url()
    build_inputs.verify_current_outputs()
    inputs_sha256 = sha256_file(build_inputs.MANIFEST)
    BUNDLE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="prepare-", dir=BUNDLE_DIR) as directory:
        work = Path(directory)
        repository = stage_repository(work, source_url)
        archive = work / UNSIGNED_NAME
        pack_repository(repository, archive)
        manifest = work / MANIFEST_NAME
        manifest.write_text(json.dumps({
            **identity, "sha256": sha256_file(archive), "inputsSha256": inputs_sha256,
            "sourceUrl": source_url,
        }, indent=2) + "\n", encoding="utf-8")
        archive.replace(BUNDLE_DIR / UNSIGNED_NAME)
        manifest.replace(BUNDLE_DIR / MANIFEST_NAME)


def checked_bundle(commit: str) -> tuple[Path, str]:
    archive = BUNDLE_DIR / UNSIGNED_NAME
    manifest = BUNDLE_DIR / MANIFEST_NAME
    if not archive.is_file() or not manifest.is_file():
        raise ValueError("the public Maven bundle and its manifest are required")
    recorded = json.loads(manifest.read_text(encoding="utf-8"))
    inputs_sha256 = recorded.pop("inputsSha256", "") if isinstance(recorded, dict) else ""
    if (not isinstance(inputs_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", inputs_sha256)
            or recorded != {**release_identity(commit), "sha256": sha256_file(archive),
                            "sourceUrl": github_project_url()}):
        raise ValueError("public bundle does not match this release tag, commit, pipeline or checksum")
    return archive, inputs_sha256


def checked_build_inputs(inputs_sha256: str) -> list[str]:
    if inputs_sha256 != sha256_file(build_inputs.MANIFEST):
        raise ValueError("public bundle was produced from different build inputs")
    report = build_inputs.successful_consumer_report()
    if build_inputs.consumer_marker() not in report:
        raise ValueError("fresh-consumer did not verify the public bundle's build inputs")
    return report


def public_consumer_marker(archive: Path) -> str:
    return f"Verified public Maven ZIP SHA-256: {sha256_file(archive)}"


def write_public_maven_sbom(repository: Path, reports: Path, archive: Path) -> None:
    inventory = public_maven_consumer.runtime_inventory(reports)
    artifact = "unibpm-engine-mybatis"
    jar = repository / "com/unibpm/engine" / artifact / FORK_VERSION / f"{artifact}-{FORK_VERSION}.jar"
    add_embedded_mybatis_libraries(inventory, jar, group_id="com.unibpm.engine", artifact_id=artifact)
    inventory["metadata"]["component"]["hashes"] = [{"alg": "SHA-256", "content": sha256_file(archive)}]
    sbom = reports.parent / "unibpm-public-maven-sbom.cdx.json"
    sbom.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "scripts/ci/verify_release_sbom.py", "--public", str(sbom)],
                   cwd=ROOT, check=True)


def verify_public_consumer() -> None:
    for name in RELEASE_CREDENTIALS:
        os.environ.pop(name, None)
    commit = verify_release_ref()
    archive, inputs_sha256 = checked_bundle(commit)
    checked_build_inputs(inputs_sha256)
    marker = public_consumer_marker(archive)
    with tempfile.TemporaryDirectory(prefix="unibpm-public-consumer-") as directory:
        work = Path(directory)
        repository = work / "repository"
        restore_bundle(commit, repository)
        reports = build_inputs.REPORT_DIR / "public-maven-consumers"
        public_maven_consumer.verify(repository, work, reports)
        write_public_maven_sbom(repository, reports, archive)
    with build_inputs.CONSUMER_REPORT.open("a", encoding="utf-8") as report:
        report.write(marker + "\n")
    print(f"PASS: {marker}")


def verify_development_consumer() -> None:
    for name in RELEASE_CREDENTIALS:
        os.environ.pop(name, None)
    build_inputs.verify_current_outputs()
    with tempfile.TemporaryDirectory(prefix="unibpm-public-consumer-") as directory:
        work = Path(directory)
        repository = stage_repository(work)
        public_maven_consumer.verify(repository, work, build_inputs.REPORT_DIR / "public-maven-consumers")


def require_dependency_scan(scope: str, **evidence: str) -> None:
    directories = {"maven": "", "run4": "run-4-dependency-scan", "webapp": "webapp-dependency-scan"}
    report = build_inputs.REPORT_DIR / directories[scope] / "fork-dependency-scan-triage.json"
    if not report.is_file():
        raise ValueError(f"the {scope} dependency scan report is required")
    scan = json.loads(report.read_text(encoding="utf-8"))
    if (not isinstance(scan, dict) or scan.get("scope") != scope or scan.get("blockingFindings") != 0
            or scan.get("policyError") is not None
            or any(scan.get(key) != value for key, value in evidence.items())):
        raise ValueError(f"the {scope} dependency scan did not approve these build outputs")


def validate_prepared_bundle() -> None:
    archive, inputs_sha256 = checked_bundle(verify_release_ref())
    if public_consumer_marker(archive) not in checked_build_inputs(inputs_sha256):
        raise ValueError("fresh-consumer did not test this public Maven ZIP")
    digest = sha256_file(archive)
    for scope in ("maven", "run4", "webapp"):
        require_dependency_scan(scope, publicZipSha256=digest)
    print("PASS: the public Maven ZIP passed consumer verification and dependency scanning")


def restore_bundle(commit: str, repository: Path) -> list[Path]:
    archive, _ = checked_bundle(commit)
    return extract_repository(archive, repository)


def extract_repository(archive: Path, repository: Path, *, signed: bool = False) -> list[Path]:
    with ZipFile(archive) as source:
        entries = source.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) != len(names):
            raise ValueError("public bundle contains duplicate paths")
        primaries = {name for name in names if PurePosixPath(name).suffix in (".jar", ".pom")}
        suffixes = ("md5", "sha1", "asc") if signed else ("md5", "sha1")
        companions = {f"{name}.{suffix}" for name in primaries for suffix in suffixes}
        if not primaries or names != primaries | companions:
            raise ValueError("public bundle does not contain the expected Maven files")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (path.as_posix() != entry.filename or ".." in path.parts or "\\" in entry.filename
                    or len(path.parts) < 6 or path.parts[:3] != ("com", "unibpm", "engine")
                    or path.parts[-2] != FORK_VERSION
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError(f"unexpected public Maven path: {entry.filename}")
            destination = repository / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.open(entry) as payload, destination.open("wb") as output:
                shutil.copyfileobj(payload, output)
    return [repository / name for name in sorted(primaries)]


def sign_bundle(commit: str, key_file: Path, fingerprint: str, passphrase: str) -> Path:
    BUNDLE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sign-", dir=BUNDLE_DIR) as directory:
        work = Path(directory)
        repository = work / "repository"
        files = restore_bundle(commit, repository)
        with tempfile.TemporaryDirectory(prefix="unibpm-central-gpg-") as gpg_home:
            signing_env = {**os.environ, "GNUPGHOME": gpg_home}
            try:
                subprocess.run([
                    "gpg", "--batch", "--no-tty", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
                    "--import", str(key_file),
                ], env=signing_env, input=passphrase + "\n", text=True, check=True)
                for file in files:
                    sign_artifact(file, f"{fingerprint}!", passphrase, env=signing_env)
            finally:
                subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=signing_env, check=False)
        filename = f"unibpm-engine-central-{FORK_VERSION}.zip"
        signed = work / filename
        pack_repository(repository, signed)
        return signed.replace(BUNDLE_DIR / filename)


def sign_verified_bundle() -> None:
    private_key, fingerprint, passphrase = (
        os.environ.pop(name, "") for name in RELEASE_CREDENTIALS[2:]
    )
    commit = verify_release_ref()
    source = check_source_receipt(commit)
    if not private_key or not Path(private_key).is_file():
        raise ValueError("GPG_PRIVATE_KEY must be a GitLab File variable containing the signing key")
    if not re.fullmatch(r"[0-9A-Fa-f]{40}|[0-9A-Fa-f]{64}", fingerprint):
        raise ValueError("GPG_KEY_FINGERPRINT must be the full signing key fingerprint")
    if "\n" in passphrase or "\r" in passphrase:
        raise ValueError("MAVEN_GPG_PASSPHRASE must fit on one line")
    unsigned, _ = checked_bundle(commit)
    signed = sign_bundle(commit, Path(private_key), fingerprint, passphrase)
    manifest = {
        **release_identity(commit),
        "sourceUrl": source["github"],
        "unsignedSha256": sha256_file(unsigned),
        "signedSha256": sha256_file(signed),
        "signingKeyFingerprint": fingerprint.upper(),
    }
    (BUNDLE_DIR / SIGNED_MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8",
    )
    print("PASS: signed the verified public Maven files")


def checked_signed_bundle(commit: str) -> Path:
    signed = BUNDLE_DIR / f"unibpm-engine-central-{FORK_VERSION}.zip"
    manifest = json.loads((BUNDLE_DIR / SIGNED_MANIFEST_NAME).read_text(encoding="utf-8"))
    expected = {
        **release_identity(commit),
        "sourceUrl": github_project_url(),
        "signedSha256": sha256_file(signed),
    }
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError("signed Maven ZIP does not match the release tag, pipeline or checksum")
    return signed


def central_error_summary(response: http.client.HTTPResponse, payload: bytes) -> str:
    media_type = response.getheader("Content-Type", "").partition(";")[0].strip().lower()
    ray = response.getheader("CF-Ray", "")
    fields = [f"Central Portal HTTP {response.status}"]
    if media_type in ("application/json", "application/problem+json", "text/html", "text/plain"):
        fields.append(f"Content-Type={media_type}")
    if re.fullmatch(r"[a-f0-9]{16,32}(?:-[A-Z]{3})?", ray):
        fields.append(f"CF-Ray={ray}")
    if response.status in (401, 403) and media_type == "application/json" and len(payload) <= 8192:
        try:
            message = json.loads(payload)["error"]["message"]
        except (ValueError, KeyError, TypeError, RecursionError):
            message = ""
        if message == "Invalid auth":
            fields.append("error=Invalid auth")
    return " ".join(fields)


def central_post(path: str, authorization: str, *, body=None, headers=None) -> tuple[int, bytes]:
    request_headers = {
        **(headers or {}),
        "Authorization": authorization,
        "User-Agent": CENTRAL_USER_AGENT,
    }
    connection = http.client.HTTPSConnection(CENTRAL_HOST, timeout=60)
    try:
        connection.request("POST", f"/api/v1/publisher/{path}", body=body, headers=request_headers)
        response = connection.getresponse()
        payload = response.read(1024 * 1024)
        if response.status >= 400:
            print(central_error_summary(response, payload), file=sys.stderr, flush=True)
        return response.status, payload
    finally:
        connection.close()


def upload_bundle(bundle: Path, deployment_name: str, authorization: str) -> str:
    boundary = uuid4().hex
    prefix = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="bundle"; filename="{bundle.name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode("ascii")
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    path = "upload?" + urlencode({"name": deployment_name, "publishingType": "AUTOMATIC"})
    status = None
    try:
        with bundle.open("rb") as archive:
            status, response = central_post(path, authorization, body=chain(
                (prefix,), iter(lambda: archive.read(1024 * 1024), b""), (suffix,),
            ), headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(len(prefix) + bundle.stat().st_size + len(suffix)),
            })
        if status != 201:
            raise ValueError(f"HTTP {status}")
        return str(UUID(response.decode("ascii").strip()))
    except (OSError, http.client.HTTPException, ValueError) as error:
        detail = f"HTTP {status}" if status is not None else type(error).__name__
        raise RuntimeError(
            f"Central upload did not return a deployment ID ({detail}). "
            f"Before retrying, look for {deployment_name} in Central Portal."
        ) from None


def write_receipt(report: Path, deployment_id: str, commit: str, state: str, **evidence) -> None:
    report.parent.mkdir(parents=True, exist_ok=True)
    pending = report.with_suffix(".tmp")
    pending.write_text(json.dumps({
        "deploymentId": deployment_id,
        "deploymentState": state,
        "forkVersion": FORK_VERSION,
        "gitCommitSha": commit,
        **evidence,
    }, indent=2) + "\n", encoding="utf-8")
    pending.replace(report)


def wait_for_publication(deployment_id: str, deployment_name: str, commit: str,
                         authorization: str, report: Path) -> None:
    deadline = time.monotonic() + 30 * 60
    last_state = None
    while time.monotonic() < deadline:
        try:
            status, response = central_post(f"status?id={deployment_id}", authorization)
        except (OSError, http.client.HTTPException):
            status = 503
        if status == 200:
            data = json.loads(response)
            if (not isinstance(data, dict) or data.get("deploymentId") != deployment_id
                    or data.get("deploymentName") != deployment_name):
                raise RuntimeError("Central deployment does not match the tagged release commit")
            state = data.get("deploymentState")
            if state not in ("PENDING", "VALIDATING", "VALIDATED", "PUBLISHING", "PUBLISHED", "FAILED"):
                raise RuntimeError("Central returned an unknown deployment state")
            if state != last_state:
                write_receipt(report, deployment_id, commit, state)
                print(f"Maven Central deployment {deployment_id}: {state}", flush=True)
                last_state = state
            if state == "PUBLISHED":
                return
            if state == "FAILED":
                raise RuntimeError(f"Central publication failed. See deployment {deployment_id} in Central Portal.")
        elif status != 429 and status < 500:
            raise RuntimeError(f"Cannot check Central deployment {deployment_id}: HTTP {status}")
        time.sleep(10)
    raise RuntimeError(f"Central deployment {deployment_id} is still pending. Check Central Portal before retrying.")


def verify_central_downloads(bundle: Path) -> int:
    deadline = time.monotonic() + 10 * 60
    with ZipFile(bundle) as archive:
        paths = [name for name in archive.namelist() if PurePosixPath(name).suffix in (".jar", ".pom", ".asc")]
        for path in paths:
            with archive.open(path) as file:
                expected = sha256_stream(file)
            while True:
                connection = http.client.HTTPSConnection("repo.maven.apache.org", timeout=60)
                try:
                    connection.request("GET", f"/maven2/{path}")
                    response = connection.getresponse()
                    if response.status == 200:
                        if sha256_stream(response) != expected:
                            raise ValueError(f"public Maven Central file differs from the signed bundle: {path}")
                        break
                    if response.status not in (404, 429) and response.status < 500:
                        raise RuntimeError(f"Maven Central download returned HTTP {response.status}: {path}")
                finally:
                    connection.close()
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"the published Maven Central file is not publicly available yet: {path}")
                time.sleep(10)
    return len(paths)


def main(status_only: bool = False) -> None:
    # Keep release credentials out of subprocess environments.
    username, password, *_ = (
        os.environ.pop(name, "") for name in RELEASE_CREDENTIALS
    )
    commit = verify_release_ref()
    if not username or not password:
        raise ValueError("MAVEN_CENTRAL_USERNAME and MAVEN_CENTRAL_PASSWORD are required")
    authorization = "Bearer " + base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    deployment_name = f"unibpm-engine-{FORK_VERSION}-{commit}"
    resume_id = os.environ.get("MAVEN_CENTRAL_DEPLOYMENT_ID")
    bundle = None
    if status_only and not resume_id:
        raise ValueError("MAVEN_CENTRAL_DEPLOYMENT_ID is required to check publication status")
    if not status_only:
        check_source_receipt(commit)
        bundle = checked_signed_bundle(commit)
    if resume_id:
        try:
            deployment_id = str(UUID(resume_id))
        except ValueError:
            raise ValueError("MAVEN_CENTRAL_DEPLOYMENT_ID must be a Central deployment UUID") from None
    else:
        deployment_id = upload_bundle(bundle, deployment_name, authorization)
        print(f"Maven Central deployment ID: {deployment_id}", flush=True)
        write_receipt(REPORT, deployment_id, commit, "UPLOADED")
    wait_for_publication(deployment_id, deployment_name, commit, authorization, REPORT)
    if bundle is not None:
        count = verify_central_downloads(bundle)
        identity = release_identity(commit)
        write_receipt(
            REPORT, deployment_id, commit, "PUBLISHED",
            pipelineId=identity["pipelineId"], tagObject=identity["tagObject"],
            signedSha256=sha256_file(bundle), anonymousFilesVerified=count,
        )
        print(f"PASS: verified {count} Maven Central files through anonymous HTTPS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--prepare", action="store_true")
    operation.add_argument("--verify-consumer", action="store_true")
    operation.add_argument("--verify-development-consumer", action="store_true")
    operation.add_argument("--validate-prepared", action="store_true")
    operation.add_argument("--sign", action="store_true")
    operation.add_argument("--status-only", action="store_true")
    arguments = parser.parse_args()
    try:
        if arguments.prepare:
            prepare_bundle()
        elif arguments.verify_consumer:
            verify_public_consumer()
        elif arguments.verify_development_consumer:
            verify_development_consumer()
        elif arguments.validate_prepared:
            validate_prepared_bundle()
        elif arguments.sign:
            sign_verified_bundle()
        else:
            main(status_only=arguments.status_only)
    except (OSError, ValueError, RuntimeError, BadZipFile, http.client.HTTPException,
            subprocess.CalledProcessError) as error:
        raise SystemExit(f"ERROR: {error}") from None
