#!/usr/bin/env python3
"""Publish the approved release tag and verify anonymous access on GitHub."""

import argparse
import base64
import json
import os
import re
import subprocess

import publish_maven_central as maven


TAG_REF = f"refs/tags/{maven.FORK_VERSION}"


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


def publish_sources(identity):
    if os.environ.get("PUBLIC_SOURCE_APPROVED_TAG_OBJECT") != identity["tagObject"]:
        raise ValueError("PUBLIC_SOURCE_APPROVED_TAG_OBJECT must identify the reviewed Git tag object")
    github = maven.github_project_url()
    token = secret("PUBLIC_SOURCE_GITHUB_TOKEN")
    if not verify_remote_tag(github, identity, allow_missing=True):
        auth = base64.b64encode(f"x-access-token:{token}".encode("ascii")).decode("ascii")
        mirror_git(
            "push", github, "--porcelain", "--no-follow-tags",
            authorization=f"Basic {auth}", refs=(f"{identity['tagObject']}:{TAG_REF}",),
        )
        verify_remote_tag(github, identity)
    print(f"PASS: {github} advertises {TAG_REF} and {identity['commit']} anonymously")
    write_receipt(maven.SOURCE_RECEIPT, identity, github=github)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("sources",))
    parser.parse_args()
    publish_sources(maven.release_identity(maven.verify_release_ref()))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"ERROR: {error}") from None
