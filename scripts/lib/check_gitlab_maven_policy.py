#!/usr/bin/env python3
"""Fail-closed verification of GitLab namespace Maven duplicate policy."""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request


GITLAB_URL_ENV = "GITLAB_URL"
GITLAB_NAMESPACE_ENV = "GITLAB_NAMESPACE"
GITLAB_TOKEN_ENV = "GITLAB_API_TOKEN"
MAX_RESPONSE_BYTES = 1024 * 1024
GRAPHQL_QUERY = """
query MavenDuplicatePolicy($fullPath: ID!) {
  namespace(fullPath: $fullPath) {
    packageSettings {
      mavenDuplicatesAllowed
      mavenDuplicateExceptionRegex
    }
  }
}
""".strip()


class GitLabPolicyError(RuntimeError):
    """The namespace policy could not be proven safe for an immutable release."""


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject redirects so the bearer token is never forwarded."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def validate_configuration(gitlab_url: str, namespace: str, token: str) -> None:
    parsed = urllib.parse.urlsplit(gitlab_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise GitLabPolicyError(f"{GITLAB_URL_ENV} must be an absolute HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise GitLabPolicyError(f"{GITLAB_URL_ENV} must not contain credentials")
    if parsed.query or parsed.fragment:
        raise GitLabPolicyError(f"{GITLAB_URL_ENV} must not contain a query or fragment")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", namespace):
        raise GitLabPolicyError(f"{GITLAB_NAMESPACE_ENV} is not a valid namespace full path")
    if not token or "\r" in token or "\n" in token:
        raise GitLabPolicyError(f"{GITLAB_TOKEN_ENV} must be non-empty and single-line")


def graphql_url(gitlab_url: str) -> str:
    return gitlab_url.rstrip("/") + "/api/graphql"


def anchored_literal(pattern: str) -> str | None:
    """Return a literal represented by ^...$, or None for non-literal regex."""
    if not (pattern.startswith("^") and pattern.endswith("$")):
        return None
    body = pattern[1:-1]
    value: list[str] = []
    index = 0
    metacharacters = set(".^$*+?{}[]()|")
    while index < len(body):
        character = body[index]
        if character == "\\":
            index += 1
            if index >= len(body) or body[index].isalnum():
                return None
            value.append(body[index])
        elif character in metacharacters:
            return None
        else:
            value.append(character)
        index += 1
    return "".join(value)


def safely_snapshot_scoped(pattern: str) -> bool:
    """Recognize a small regex subset that necessarily contains SNAPSHOT."""
    if "SNAPSHOT" not in pattern or any(character in pattern for character in "?[](){}|"):
        return False
    snapshot_end = pattern.find("SNAPSHOT") + len("SNAPSHOT")
    if snapshot_end < len(pattern) and pattern[snapshot_end] == "*":
        return False
    for match in re.finditer(r"\\(.)", pattern):
        if match.group(1).isalnum():
            return False
    return True


def release_family_prefix(target_version: str) -> str:
    match = re.fullmatch(r"(.+-unibpm\.)[0-9]+", target_version)
    if not match:
        raise GitLabPolicyError("target Maven version does not identify a safe UniBPM release family")
    return match.group(1)


def validate_exception_policy(
    pattern: str | None,
    target_version: str,
    package_names: list[str],
) -> None:
    if pattern in {None, ""}:
        return
    if not isinstance(pattern, str) or len(pattern) > 1024 or "\r" in pattern or "\n" in pattern:
        raise GitLabPolicyError("Maven duplicate exception policy has an invalid representation")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise GitLabPolicyError("Maven duplicate exception regex cannot be interpreted safely") from exc

    protected_values = [target_version, *package_names]
    matched = [value for value in protected_values if compiled.search(value)]
    if matched:
        raise GitLabPolicyError(
            "Maven duplicate exception regex permits the target release version or package names"
        )

    literal = anchored_literal(pattern)
    if literal is not None:
        if literal.startswith(release_family_prefix(target_version)):
            raise GitLabPolicyError(
                "Maven duplicate exception regex permits the target UniBPM release family"
            )
        return
    if safely_snapshot_scoped(pattern):
        return
    raise GitLabPolicyError(
        "Maven duplicate exception regex is not provably unrelated or SNAPSHOT-scoped"
    )


def parse_policy_response(
    payload: bytes,
    target_version: str,
    package_names: list[str],
) -> None:
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitLabPolicyError("GitLab GraphQL response is not valid JSON") from exc
    if not isinstance(document, dict):
        raise GitLabPolicyError("GitLab GraphQL response has an unexpected shape")
    if document.get("errors"):
        raise GitLabPolicyError("GitLab GraphQL returned errors; Maven policy is unknown")
    data = document.get("data")
    namespace = data.get("namespace") if isinstance(data, dict) else None
    policy = namespace.get("packageSettings") if isinstance(namespace, dict) else None
    if not isinstance(policy, dict):
        raise GitLabPolicyError("GitLab namespace Maven package policy is unavailable")
    duplicates_allowed = policy.get("mavenDuplicatesAllowed")
    exception_regex = policy.get("mavenDuplicateExceptionRegex")
    if duplicates_allowed is not False:
        raise GitLabPolicyError("GitLab Maven duplicate packages are not positively disabled")
    if exception_regex is not None and not isinstance(exception_regex, str):
        raise GitLabPolicyError("GitLab Maven duplicate exception policy has an unexpected type")
    validate_exception_policy(exception_regex, target_version, package_names)


def check_gitlab_maven_policy(
    gitlab_url: str,
    namespace: str,
    token: str,
    target_version: str,
    package_names: list[str],
    *,
    opener: urllib.request.OpenerDirector | None = None,
) -> None:
    validate_configuration(gitlab_url, namespace, token)
    if not target_version or "\r" in target_version or "\n" in target_version:
        raise GitLabPolicyError("target Maven version must be non-empty and single-line")
    release_family_prefix(target_version)
    if not package_names or any(not name or "\r" in name or "\n" in name for name in package_names):
        raise GitLabPolicyError("at least one valid Maven package name is required")

    request_body = json.dumps({
        "query": GRAPHQL_QUERY,
        "variables": {"fullPath": namespace},
    }).encode("utf-8")
    request = urllib.request.Request(
        graphql_url(gitlab_url),
        data=request_body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    active_opener = opener or urllib.request.build_opener(
        NoRedirectHandler(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )
    try:
        with active_opener.open(request, timeout=20) as response:
            status = response.getcode()
            if status != 200:
                raise GitLabPolicyError(f"GitLab GraphQL returned unexpected HTTP status {status}")
            payload = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise GitLabPolicyError(
            f"GitLab GraphQL returned HTTP status {exc.code}; Maven policy is unknown"
        ) from None
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
        raise GitLabPolicyError(
            f"GitLab policy request failed ({type(exc).__name__}); Maven policy is unknown"
        ) from None
    if len(payload) > MAX_RESPONSE_BYTES:
        raise GitLabPolicyError("GitLab GraphQL response exceeds the safe size limit")
    parse_policy_response(payload, target_version, package_names)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-version", required=True)
    parser.add_argument("--package-name", action="append", required=True)
    args = parser.parse_args()
    try:
        check_gitlab_maven_policy(
            os.environ.get(GITLAB_URL_ENV, ""),
            os.environ.get(GITLAB_NAMESPACE_ENV, ""),
            os.environ.get(GITLAB_TOKEN_ENV, ""),
            args.target_version,
            args.package_name,
        )
    except GitLabPolicyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print("VERIFIED: GitLab Maven duplicate rejection is enabled for the target release")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
