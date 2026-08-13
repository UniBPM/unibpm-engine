#!/usr/bin/env python3
"""Fail-closed authenticated content check for one immutable Maven file."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import BinaryIO


AUTH_NAME_ENV = "MAVEN_REPOSITORY_AUTH_HEADER_NAME"
AUTH_TOKEN_ENV = "MAVEN_REPOSITORY_AUTH_TOKEN"
HEADER_NAME = re.compile(r"^[A-Za-z0-9-]+$")
BUFFER_SIZE = 1024 * 1024


class RepositoryCheckError(RuntimeError):
    """The remote state could not be proven safe for immutable publication."""


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject redirects so an authentication header is never forwarded."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def sha256_stream(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    while chunk := stream.read(BUFFER_SIZE):
        digest.update(chunk)
    return digest.hexdigest()


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return sha256_stream(handle)


def validate_configuration(base_url: str, relative_path: str, header_name: str, token: str) -> None:
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RepositoryCheckError("repository base URL must be an absolute HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise RepositoryCheckError("repository credentials must not be embedded in the URL")
    if parsed.query or parsed.fragment:
        raise RepositoryCheckError("repository base URL must not contain a query or fragment")
    if not relative_path or relative_path.startswith("/") or ".." in relative_path.split("/"):
        raise RepositoryCheckError("Maven repository path must be relative and traversal-free")
    if not HEADER_NAME.fullmatch(header_name) or "\r" in header_name or "\n" in header_name:
        raise RepositoryCheckError(f"{AUTH_NAME_ENV} is not a valid HTTP header name")
    if not token or "\r" in token or "\n" in token:
        raise RepositoryCheckError(f"{AUTH_TOKEN_ENV} must be non-empty and single-line")


def remote_url(base_url: str, relative_path: str) -> str:
    quoted_path = "/".join(urllib.parse.quote(part, safe="") for part in relative_path.split("/"))
    return base_url.rstrip("/") + "/" + quoted_path


def check_remote_file(
    base_url: str,
    relative_path: str,
    expected_file: Path,
    header_name: str,
    token: str,
    *,
    opener: urllib.request.OpenerDirector | None = None,
) -> str:
    validate_configuration(base_url, relative_path, header_name, token)
    if not expected_file.is_file():
        raise RepositoryCheckError("expected local publication file does not exist")

    request = urllib.request.Request(
        remote_url(base_url, relative_path),
        headers={header_name: token, "Accept": "application/octet-stream"},
        method="GET",
    )
    active_opener = opener or urllib.request.build_opener(
        NoRedirectHandler(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )
    try:
        with active_opener.open(request, timeout=20) as response:
            status = response.getcode()
            if status != 200:
                raise RepositoryCheckError(f"repository returned unexpected HTTP status {status}")
            actual_hash = sha256_stream(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return "ABSENT"
        raise RepositoryCheckError(f"repository returned HTTP status {exc.code}; publication state is unknown") from None
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
        reason = type(exc).__name__
        raise RepositoryCheckError(f"repository request failed ({reason}); publication state is unknown") from None

    if actual_hash != sha256_file(expected_file):
        raise RepositoryCheckError("remote content exists but its SHA-256 differs from the expected immutable file")
    return "IDENTICAL"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--relative-path", required=True)
    parser.add_argument("--expected-file", required=True, type=Path)
    args = parser.parse_args()

    try:
        result = check_remote_file(
            args.base_url,
            args.relative_path,
            args.expected_file,
            os.environ.get(AUTH_NAME_ENV, ""),
            os.environ.get(AUTH_TOKEN_ENV, ""),
        )
    except RepositoryCheckError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
