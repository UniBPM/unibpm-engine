#!/usr/bin/env python3
"""Publish approved source refs and verified Run archives to GitHub."""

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
from urllib.error import URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, build_opener
from xml.etree import ElementTree

import publish_maven_central as maven


TAG_REF = f"refs/tags/{maven.FORK_VERSION}"
MAIN_REF = "refs/heads/main"
RUN_NAME = f"unibpm-engine-run-boot4-{maven.FORK_VERSION}"
RUN_OUTPUT = maven.ROOT / "distro/run-4/distro/target"
RUN_REPORTS = maven.ROOT / "build/reports/camunda-run"
RELEASE_NOTES = maven.ROOT / f"docs/releases/{maven.FORK_VERSION}/RELEASE-NOTES.ru.md"
RUN_RECEIPT = maven.ROOT / "build/reports/public-run-publication.json"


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


def remote_main(url):
    advertised = mirror_git("ls-remote", url, "--heads", refs=(MAIN_REF,)).strip()
    if not advertised:
        return None
    expected_ref = re.fullmatch(r"([0-9a-f]{40})\trefs/heads/main", advertised)
    if expected_ref is None:
        raise ValueError(f"GitHub returned an invalid main reference for {url}")
    return expected_ref.group(1)


def publish_sources(identity):
    if os.environ.get("PUBLIC_SOURCE_APPROVED_TAG_OBJECT") != identity["tagObject"]:
        raise ValueError("PUBLIC_SOURCE_APPROVED_TAG_OBJECT must identify the reviewed Git tag object")
    github = maven.github_project_url()
    token = secret("PUBLIC_SOURCE_GITHUB_TOKEN")
    refs = []
    if not verify_remote_tag(github, identity, allow_missing=True):
        refs.append(f"{identity['tagObject']}:{TAG_REF}")
    if remote_main(github) != identity["commit"]:
        refs.append(f"{identity['commit']}:{MAIN_REF}")
    if refs:
        auth = base64.b64encode(f"x-access-token:{token}".encode("ascii")).decode("ascii")
        mirror_git(
            "push", github, "--porcelain", "--no-follow-tags", "--atomic",
            authorization=f"Basic {auth}", refs=tuple(refs),
        )
        verify_remote_tag(github, identity)
        if remote_main(github) != identity["commit"]:
            raise ValueError(f"GitHub main does not match the approved release commit in {github}")
    print(f"PASS: {github} advertises {TAG_REF} and main at {identity['commit']} anonymously")
    write_receipt(maven.SOURCE_RECEIPT, identity, github=github, mainCommit=identity["commit"])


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


def run_files(work):
    archives = [RUN_OUTPUT / f"{RUN_NAME}.{suffix}" for suffix in ("zip", "tar.gz")]
    checksums = "".join(f"{maven.sha256_file(path)}  {path.name}\n" for path in archives)
    for java in range(17, 28):
        reports = RUN_REPORTS / f"boot-4-java-{java}"
        suite = ElementTree.parse(reports / "junit.xml").getroot()
        if (suite.tag != "testsuite"
                or int(suite.get("tests", "0")) <= int(suite.get("skipped", "0"))
                or int(suite.get("errors", "0")) or int(suite.get("failures", "0"))):
            raise ValueError(f"Run smoke tests did not pass on Java {java}")
        if (reports / "archive.sha256").read_text(encoding="utf-8") != checksums:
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
        return None if status == 204 else json.load(response)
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
    if len(assets) != len(release["assets"]) or assets.keys() - expected.keys():
        raise ValueError("the GitHub release has unexpected assets")
    incomplete = set()
    for name, asset in assets.items():
        if release["draft"] and asset["state"] == "starter" and asset.get("size") == 0:
            incomplete.add(name)
            continue
        if asset["state"] != "uploaded" or asset.get("digest") != expected[name]:
            raise ValueError(f"GitHub release asset differs from the verified file: {name}")
    for path in files:
        if path.name in incomplete:
            asset_id = int(assets[path.name]["id"])
            github_request("api.github.com", f"{releases}/assets/{asset_id}", token, method="DELETE", status=204)
        elif path.name in assets:
            continue
        if not release["draft"]:
            raise ValueError(f"GitHub release asset is missing: {path.name}")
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
        if asset["state"] != "uploaded" or asset.get("digest") != expected[path.name]:
            raise ValueError(f"GitHub release asset differs from the verified file: {path.name}")
    if release["draft"]:
        latest = github_request("api.github.com", f"{releases}/{release_id}", token)
        confirmed = {asset["name"]: asset.get("digest") for asset in latest["assets"]}
        if (latest["tag_name"] != maven.FORK_VERSION or latest["body"] != notes
                or len(confirmed) != len(latest["assets"]) or confirmed != expected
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


def verify_run_security(archive):
    reports = maven.build_inputs.REPORT_DIR
    run_sbom = reports / "unibpm-run-4-sbom.cdx.json"
    webapp_sbom = reports / "webapp-dependencies.cdx.json"
    inventory = json.loads(run_sbom.read_text(encoding="utf-8"))
    hashes = inventory.get("metadata", {}).get("component", {}).get("hashes")
    if hashes != [{"alg": "SHA-256", "content": maven.sha256_file(archive)}]:
        raise ValueError("the Run SBOM does not describe this archive")
    maven.require_dependency_scan("run4", sbomSha256=maven.sha256_file(run_sbom))
    maven.require_dependency_scan("webapp", sbomSha256=maven.sha256_file(webapp_sbom))


def publish_run(identity, work):
    receipt = maven.check_source_receipt(identity["commit"])
    verify_remote_tag(receipt["github"], identity)
    files, notes = run_files(work)
    verify_run_security(files[0])
    token = secret("PUBLIC_SOURCE_GITHUB_TOKEN")
    assets = github_release(receipt["github"], identity, files, notes, token)
    write_receipt(RUN_RECEIPT, identity, gitHub=assets)
    print("PASS: verified the Run archives, SHA256SUMS and release notes on GitHub")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("sources", "run"))
    args = parser.parse_args()
    identity = maven.release_identity(maven.verify_release_ref())
    if args.command == "sources":
        publish_sources(identity)
    else:
        with tempfile.TemporaryDirectory(prefix="unibpm-public-run-") as directory:
            publish_run(identity, Path(directory))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, URLError, ElementTree.ParseError, subprocess.SubprocessError) as error:
        raise SystemExit(f"ERROR: {error}") from None
