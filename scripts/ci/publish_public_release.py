#!/usr/bin/env python3
"""Publish verified source tags and release files to public channels."""

import argparse
import base64
import hashlib
import http.client
import json
import mimetypes
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, build_opener
from zipfile import BadZipFile

import publish_maven_central as maven


TAG_REF = f"refs/tags/{maven.FORK_VERSION}"
RUN_NAME = f"unibpm-engine-run-boot4-{maven.FORK_VERSION}"
RUN_OUTPUT = maven.ROOT / "distro/run-4/distro/target"
RUN_REPORTS = maven.ROOT / "build/reports/camunda-run"
RELEASE_NOTES = maven.ROOT / f"docs/releases/{maven.FORK_VERSION}/RELEASE-NOTES.ru.md"
STORAGE = "https://storage.yandexcloud.net"
REPORT_DIR = maven.ROOT / "build/reports"


def write_receipt(path, identity, **evidence):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps({**identity, **evidence}, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def secret(name):
    value = os.environ.pop(name, "")
    if not re.fullmatch(r"[!-~]+", value):
        raise ValueError(f"{name} must be a nonempty ASCII token without whitespace")
    return value


def gitflic_project_url():
    url = os.environ.get("PUBLIC_SOURCE_GITFLIC_URL", "")
    if (not re.fullmatch(r"https://gitflic\.ru/project/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", url)
            or url.rsplit("/", 1)[-1] in (".", "..") or url.endswith(".git")):
        raise ValueError("PUBLIC_SOURCE_GITFLIC_URL must be the HTTPS GitFlic project URL")
    return url


def mirror_git(operation, url, *args, refs=(), authorization=None):
    # Keep git's anonymous probe independent of the runner's credentials and config.
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("GIT_CONFIG", "GIT_TRACE", "GIT_ASKPASS", "GIT_CURL_VERBOSE"))
    }
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    options = [
        ("credential.helper", ""), ("http.followRedirects", "false"),
        ("http.extraHeader", ""), ("core.hooksPath", os.devnull),
        ("push.followTags", "false"),
    ]
    if authorization:
        options.append(("http.extraHeader", f"Authorization: {authorization}"))
    env["GIT_CONFIG_COUNT"] = str(len(options))
    for index, (key, value) in enumerate(options):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    result = subprocess.run(
        ["git", operation, *args, url + ".git", *refs],
        cwd=maven.ROOT, env=env, capture_output=True, text=True, timeout=600,
    )
    if result.returncode:
        raise RuntimeError(f"Git {operation} failed for {url} (exit {result.returncode})")
    return result.stdout


def verify_remote_tag(url, identity, *, allow_missing=False):
    advertised = mirror_git("ls-remote", url, "--tags", refs=(TAG_REF, TAG_REF + "^{}"))
    wanted = {TAG_REF: identity["tagObject"]}
    if identity["tagObject"] != identity["commit"]:
        wanted[TAG_REF + "^{}"] = identity["commit"]
    found = {}
    for line in advertised.splitlines():
        sha, _, ref = line.partition("\t")
        if ref in (TAG_REF, TAG_REF + "^{}"):
            found[ref] = sha
    if allow_missing and not found:
        return False
    if found != wanted:
        raise ValueError(f"release tag in {url} differs from the approved tag and commit")
    return True


def publish_sources(identity):
    if os.environ.get("PUBLIC_SOURCE_APPROVED_TAG_OBJECT") != identity["tagObject"]:
        raise ValueError("PUBLIC_SOURCE_APPROVED_TAG_OBJECT must identify the reviewed Git tag object")
    github, gitflic = maven.github_project_url(), gitflic_project_url()
    targets = [
        (github, "x-access-token", secret("PUBLIC_SOURCE_GITHUB_TOKEN")),
        (gitflic, secret("PUBLIC_SOURCE_GITFLIC_USERNAME"), secret("PUBLIC_SOURCE_GITFLIC_TOKEN")),
    ]
    # Validate both destinations before writing the first one.
    present = [verify_remote_tag(url, identity, allow_missing=True) for url, _, _ in targets]
    for (url, username, token), exists in zip(targets, present):
        if not exists:
            auth = base64.b64encode(f"{username}:{token}".encode("ascii")).decode("ascii")
            mirror_git(
                "push", url, "--porcelain", "--no-follow-tags",
                authorization=f"Basic {auth}", refs=(f"{TAG_REF}:{TAG_REF}",),
            )
        verify_remote_tag(url, identity)
        print(f"PASS: {url} advertises {TAG_REF} and {identity['commit']} anonymously")
    write_receipt(maven.SOURCE_RECEIPT, identity, github=github, gitflic=gitflic)


class HttpsRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        if urlsplit(new_url).scheme != "https":
            raise ValueError("anonymous download redirected away from HTTPS")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def anonymous_sha256(url, size):
    opener = build_opener(HTTPSHandler(), HttpsRedirect())
    with opener.open(url, timeout=60) as response:
        digest = hashlib.sha256()
        remaining = size
        for data in iter(lambda: response.read(1024 * 1024), b""):
            remaining -= len(data)
            if remaining < 0:
                raise ValueError(f"anonymous download exceeds the expected size at {url}")
            digest.update(data)
    if remaining:
        raise ValueError(f"anonymous download is shorter than expected at {url}")
    return digest.hexdigest()


def storage_credentials(bucket_variable):
    bucket = os.environ.get(bucket_variable, "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket) or ".." in bucket:
        raise ValueError(f"{bucket_variable} must identify the public Object Storage bucket")
    key = secret("YANDEX_STORAGE_ACCESS_KEY_ID")
    password = secret("YANDEX_STORAGE_SECRET_ACCESS_KEY")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", key) or not re.fullmatch(r"[A-Za-z0-9_+=/-]+", password):
        raise ValueError("unsupported format for the Object Storage static key")
    return f"{STORAGE}/{bucket}", f'user = "{key}:{password}"\n'


def put_object(url, path, digest, credentials):
    result = subprocess.run(
        [
            "curl", "-q", "--proto", "=https", "--config", "-", "--silent", "--show-error",
            "--connect-timeout", "20", "--max-time", "600",
            "--output", os.devnull, "--write-out", "%{http_code}",
            "--aws-sigv4", "aws:amz:ru-central1:s3",
            "--header", "If-None-Match: *", "--header", f"x-amz-content-sha256: {digest}",
            "--upload-file", str(path), url,
        ],
        input=credentials, capture_output=True, text=True, check=False,
    )
    if result.returncode or result.stdout not in ("200", "412"):
        raise RuntimeError(f"conditional upload failed at {url} (curl {result.returncode}, HTTP {result.stdout})")


def publish_object(base, key, path, credentials):
    url = f"{base}/{quote(key, safe='/')}"
    digest = maven.sha256_file(path)
    size = path.stat().st_size
    try:
        existing = anonymous_sha256(url, size)
    except HTTPError as error:
        if error.code not in (403, 404):
            raise
        put_object(url, path, digest, credentials)
        existing = anonymous_sha256(url, size)
    if existing != digest:
        raise ValueError(f"the public object differs from the verified release file at {url}")
    return {"url": url, "sha256": digest}


def publish_russian_maven(identity, work):
    maven.check_source_receipt(identity["commit"])
    bundle = maven.checked_signed_bundle(identity["commit"])
    bundle_digest = maven.sha256_file(bundle)
    central = json.loads(maven.REPORT.read_text(encoding="utf-8"))
    expected = {
        "gitCommitSha": identity["commit"], "tagObject": identity["tagObject"],
        "forkVersion": maven.FORK_VERSION, "pipelineId": identity["pipelineId"],
        "deploymentState": "PUBLISHED", "signedSha256": bundle_digest,
    }
    if (any(central.get(key) != value for key, value in expected.items())
            or not central.get("anonymousFilesVerified")):
        raise ValueError("the signed bundle differs from the files verified on Maven Central")
    base, credentials = storage_credentials("PUBLIC_MAVEN_S3_BUCKET")
    repository = work / "repository"
    maven.extract_repository(bundle, repository, signed=True)
    files = sorted(path for path in repository.rglob("*") if path.is_file())
    for path in files:
        publish_object(base, f"maven/{path.relative_to(repository).as_posix()}", path, credentials)
    write_receipt(
        REPORT_DIR / "russian-maven-publication.json", identity,
        repository=f"{base}/maven", signedSha256=bundle_digest, verifiedFiles=len(files),
    )
    print(f"PASS: verified all {len(files)} Maven files through anonymous HTTPS")


def run_files(work):
    archives = [RUN_OUTPUT / f"{RUN_NAME}.{suffix}" for suffix in ("zip", "tar.gz")]
    checksums = "".join(f"{maven.sha256_file(path)}  {path.name}\n" for path in archives)
    for java in range(17, 28):
        report = RUN_REPORTS / f"boot-4-java-{java}/archive.sha256"
        if report.read_text(encoding="utf-8") != checksums:
            raise ValueError(f"Run archives differ from Java {java} smoke evidence")
    notes = RELEASE_NOTES.read_text(encoding="utf-8")
    if not notes.strip():
        raise ValueError("public Run release notes are empty")
    checksum_file = work / "SHA256SUMS"
    checksum_file.write_text(checksums, encoding="utf-8")
    return [*archives, checksum_file, RELEASE_NOTES], notes


def github_request(host, path, token, *, method="GET", body=None, headers=None, status=200):
    request_headers = {
        "User-Agent": "UniBPM-GitLab-Release",
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        **(headers or {}),
    }
    connection = http.client.HTTPSConnection(host, timeout=90)
    try:
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        if response.status != status:
            raise RuntimeError(f"GitHub {method} {path} returned HTTP {response.status}")
        return json.load(response)
    finally:
        connection.close()


def github_release(project, identity, files, notes, token):
    repo = urlsplit(project).path
    releases = f"/repos{repo}/releases"
    release = None
    for page in range(1, 100):
        batch = github_request("api.github.com", f"{releases}?per_page=100&page={page}", token)
        release = next((entry for entry in batch if entry["tag_name"] == maven.FORK_VERSION), None)
        if release or len(batch) < 100:
            break
    else:
        raise RuntimeError("could not finish enumerating GitHub releases")
    if release is None:
        release = github_request(
            "api.github.com", releases, token, method="POST", status=201,
            body=json.dumps({
                "tag_name": maven.FORK_VERSION, "name": f"UniBPM Engine {maven.FORK_VERSION}",
                "body": notes, "draft": True, "target_commitish": identity["commit"],
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
    if release["body"] != notes:
        raise ValueError("the GitHub release notes differ from the tagged release notes")
    release_id = int(release["id"])
    expected = {path.name: f"sha256:{maven.sha256_file(path)}" for path in files}
    assets = {asset["name"]: asset for asset in release["assets"]}
    if assets.keys() - expected.keys():
        raise ValueError("the GitHub release has unexpected assets")
    for path in files:
        asset = assets.get(path.name)
        if asset is None and release["draft"]:
            query = urlencode({"name": path.name})
            with path.open("rb") as stream:
                asset = github_request(
                    "uploads.github.com", f"{releases}/{release_id}/assets?{query}", token,
                    method="POST", body=stream, status=201,
                    headers={
                        "Content-Type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                        "Content-Length": str(path.stat().st_size),
                    },
                )
        if (asset is None or asset["state"] != "uploaded"
                or asset.get("digest") != expected[path.name]):
            raise ValueError(f"GitHub release asset differs from the verified file: {path.name}")
    if release["draft"]:
        latest = github_request("api.github.com", f"{releases}/{release_id}", token)
        confirmed = {asset["name"]: asset.get("digest") for asset in latest["assets"]}
        if (latest["tag_name"] != maven.FORK_VERSION or latest["body"] != notes or confirmed != expected
                or any(asset["state"] != "uploaded" for asset in latest["assets"])):
            raise ValueError("the GitHub release changed before publishing the draft")
        if latest["draft"]:
            verify_remote_tag(project, identity)
            github_request(
                "api.github.com", f"{releases}/{release_id}", token, method="PATCH",
                body=json.dumps({"draft": False, "target_commitish": identity["commit"]}).encode("ascii"),
                headers={"Content-Type": "application/json"},
            )
    return {
        path.name: verify_github_download(project, path)
        for path in files
    }


def verify_github_download(project, path):
    url = f"{project}/releases/download/{maven.FORK_VERSION}/{quote(path.name)}"
    digest = anonymous_sha256(url, path.stat().st_size)
    if digest != maven.sha256_file(path):
        raise ValueError(f"anonymous GitHub download differs from the verified file: {path.name}")
    return {"url": url, "sha256": digest}


def publish_run(identity, work):
    token = secret("PUBLIC_RUN_GITHUB_TOKEN")
    receipt = maven.check_source_receipt(identity["commit"])
    verify_remote_tag(receipt["github"], identity)
    files, notes = run_files(work)
    base, credentials = storage_credentials("PUBLIC_RUN_S3_BUCKET")
    storage = {
        path.name: publish_object(base, f"releases/{maven.FORK_VERSION}/{path.name}", path, credentials)
        for path in files
    }
    github = github_release(receipt["github"], identity, files, notes, token)
    write_receipt(REPORT_DIR / "public-run-publication.json", identity, gitHub=github, objectStorage=storage)
    print("PASS: verified both Run archives, checksums and release notes on both public channels")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("channel", choices=("sources", "maven", "run"))
    args = parser.parse_args()
    identity = maven.release_identity(maven.verify_release_ref())
    if args.channel == "sources":
        publish_sources(identity)
    else:
        with tempfile.TemporaryDirectory(prefix="unibpm-public-release-") as directory:
            if args.channel == "maven":
                publish_russian_maven(identity, Path(directory))
            else:
                publish_run(identity, Path(directory))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, BadZipFile, http.client.HTTPException,
            URLError, subprocess.SubprocessError) as error:
        raise SystemExit(f"ERROR: {error}") from None
