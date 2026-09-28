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
from dataclasses import dataclass
from enum import Enum


GITLAB_URL_ENV = "GITLAB_URL"
GITLAB_NAMESPACE_ENV = "GITLAB_NAMESPACE"
GITLAB_TOKEN_ENV = "GITLAB_API_TOKEN"
EXPECTED_PACKAGE_COUNT = 46
MIN_TARGETED_GITLAB_VERSION = (17, 9)
MAX_EXCEPTION_REGEX_LENGTH = 255
MAX_RESPONSE_BYTES = 1024 * 1024
GRAPHQL_QUERY = """
query MavenDuplicatePolicy($fullPath: ID!) {
  metadata {
    version
  }
  namespace(fullPath: $fullPath) {
    packageSettings {
      mavenDuplicatesAllowed
      mavenDuplicateExceptionRegex
    }
  }
}
""".strip()


class PolicyState(str, Enum):
    SAFE_GLOBAL_IMMUTABLE = "SAFE_GLOBAL_IMMUTABLE"
    SAFE_TARGETED_IMMUTABLE = "SAFE_TARGETED_IMMUTABLE"
    UNSAFE = "UNSAFE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class PolicyEvaluation:
    state: PolicyState
    reason: str


class GitLabPolicyError(RuntimeError):
    """The namespace policy could not be proven safe for an immutable release."""

    def __init__(self, state: PolicyState, message: str) -> None:
        self.state = state
        super().__init__(f"{state.value}: {message}")


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject redirects so the bearer token is never forwarded."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def unknown(message: str) -> GitLabPolicyError:
    return GitLabPolicyError(PolicyState.UNKNOWN, message)


def validate_configuration(gitlab_url: str, namespace: str, token: str) -> None:
    parsed = urllib.parse.urlsplit(gitlab_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise unknown(f"{GITLAB_URL_ENV} must be an absolute HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise unknown(f"{GITLAB_URL_ENV} must not contain credentials")
    if parsed.query or parsed.fragment:
        raise unknown(f"{GITLAB_URL_ENV} must not contain a query or fragment")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", namespace):
        raise unknown(f"{GITLAB_NAMESPACE_ENV} is not a valid namespace full path")
    if not token or "\r" in token or "\n" in token:
        raise unknown(f"{GITLAB_TOKEN_ENV} must be non-empty and single-line")


def graphql_url(gitlab_url: str) -> str:
    return gitlab_url.rstrip("/") + "/api/graphql"


def release_family_prefix(target_version: str) -> str:
    match = re.fullmatch(r"(.+-unibpm\.)[0-9]+", target_version)
    if not match:
        match = re.fullmatch(r"(7\.25\.)[0-9]+", target_version)
    if not match:
        raise unknown("target Maven version does not identify a safe UniBPM release family")
    return match.group(1)


def release_family_regex(target_version: str) -> str:
    prefix = re.escape(release_family_prefix(target_version)).replace(r"\-", "-")
    return prefix + r"[0-9]+"


def validate_package_names(package_names: list[str]) -> None:
    if len(package_names) != EXPECTED_PACKAGE_COUNT:
        raise unknown(
            f"exactly {EXPECTED_PACKAGE_COUNT} Maven publication package names are required"
        )
    if len(set(package_names)) != EXPECTED_PACKAGE_COUNT:
        raise unknown("Maven publication package names must be unique")
    package_pattern = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+")
    if any(not package_pattern.fullmatch(name) for name in package_names):
        raise unknown(
            "Maven package names must use GitLab's slash-separated repository-path form"
        )


def validate_gitlab_version(version: object, *, targeted: bool) -> None:
    if not isinstance(version, str):
        raise unknown("GitLab metadata version is missing or has an unexpected type")
    match = re.fullmatch(r"([0-9]+)\.([0-9]+)\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?", version)
    if not match:
        raise unknown("GitLab metadata version cannot be interpreted safely")
    if targeted and tuple(map(int, match.groups())) < MIN_TARGETED_GITLAB_VERSION:
        raise unknown(
            "targeted duplicate exceptions require GitLab 17.9 or newer"
        )


def supported_regex(pattern: str) -> re.Pattern[str]:
    if (
        not isinstance(pattern, str)
        or not pattern
        or len(pattern) > MAX_EXCEPTION_REGEX_LENGTH
        or "\r" in pattern
        or "\n" in pattern
    ):
        raise unknown("Maven duplicate exception policy has an invalid representation")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise unknown("Maven duplicate exception regex is invalid") from exc

    # GitLab evaluates this field with RE2 and wraps it in \A...\z. Limit local
    # proofs to a small common subset so Python-only regex behavior cannot make
    # an ambiguous server policy appear safe.
    reduced = pattern.replace(r"\.", "").replace(r"\-", "").replace(r"\/", "")
    reduced = reduced.replace("[0-9]", "")
    if "\\" in reduced or any(
        character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._/:+*^$-|"
        for character in reduced
    ):
        raise unknown(
            "Maven duplicate exception regex is outside the provable RE2-safe subset"
        )
    return compiled


def matches(compiled: re.Pattern[str], value: str) -> bool:
    """Model GitLab's full-value match for the supported RE2-safe subset."""
    return compiled.fullmatch(value) is not None


def literal_value(pattern: str) -> str | None:
    body = pattern
    if body.startswith("^"):
        body = body[1:]
    if body.endswith("$"):
        body = body[:-1]
    value: list[str] = []
    index = 0
    metacharacters = set(".^$*+?{}[]()|")
    while index < len(body):
        character = body[index]
        if character == "\\":
            index += 1
            if index >= len(body) or body[index] not in ".-/":
                return None
            value.append(body[index])
        elif character in metacharacters:
            return None
        else:
            value.append(character)
        index += 1
    return "".join(value)


def snapshot_scoped(pattern: str) -> bool:
    body = pattern.removeprefix("^").removesuffix("$")
    return body in {".*SNAPSHOT", ".*-SNAPSHOT"}


def evaluate_global_immutable(
    pattern: str,
    target_version: str,
    package_names: list[str],
) -> PolicyEvaluation:
    if not pattern:
        return PolicyEvaluation(
            PolicyState.SAFE_GLOBAL_IMMUTABLE,
            "duplicates are globally disabled with no exception",
        )
    try:
        compiled = supported_regex(pattern)
    except GitLabPolicyError as exc:
        return PolicyEvaluation(exc.state, str(exc).split(": ", 1)[-1])

    matched = [
        value for value in [target_version, *package_names] if matches(compiled, value)
    ]
    if matched:
        return PolicyEvaluation(
            PolicyState.UNSAFE,
            "the exception re-allows duplicates for the target version or a protected package",
        )

    literal = literal_value(pattern)
    if literal is not None:
        prefixes = {release_family_prefix(target_version), "7.24.0-unibpm."}
        if any(re.fullmatch(re.escape(prefix) + r"[0-9]+", literal) for prefix in prefixes):
            return PolicyEvaluation(
                PolicyState.UNSAFE,
                "the exception re-allows a member of the UniBPM release family",
            )
        return PolicyEvaluation(
            PolicyState.SAFE_GLOBAL_IMMUTABLE,
            "duplicates are globally disabled and the literal exception is unrelated",
        )
    if snapshot_scoped(pattern):
        return PolicyEvaluation(
            PolicyState.SAFE_GLOBAL_IMMUTABLE,
            "duplicates are globally disabled with a SNAPSHOT-only exception",
        )
    return PolicyEvaluation(
        PolicyState.UNKNOWN,
        "the global duplicate exception is not provably unrelated to the release family",
    )


def evaluate_targeted_immutable(
    pattern: str,
    target_version: str,
    package_names: list[str],
) -> PolicyEvaluation:
    if not pattern:
        return PolicyEvaluation(
            PolicyState.UNSAFE,
            "duplicates are enabled and the blocking exception is empty",
        )
    try:
        compiled = supported_regex(pattern)
    except GitLabPolicyError as exc:
        return PolicyEvaluation(exc.state, str(exc).split(": ", 1)[-1])

    body = pattern.removeprefix("^").removesuffix("$")
    family = release_family_regex(target_version)
    # Keep already-published 7.24 fork versions immutable while releasing 7.25.
    legacy = r"7\.24\.0-unibpm\.[0-9]+"
    accepted = {family}
    if target_version.startswith("7.25."):
        accepted = {legacy + "|" + family, family + "|" + legacy}
    if body in accepted:
        return PolicyEvaluation(
            PolicyState.SAFE_TARGETED_IMMUTABLE,
            "the exception blocks every version in the UniBPM release family",
        )

    matched_packages = [name for name in package_names if matches(compiled, name)]
    if len(matched_packages) == len(package_names):
        return PolicyEvaluation(
            PolicyState.SAFE_TARGETED_IMMUTABLE,
            "the exception blocks every protected GitLab Maven package name",
        )
    if matches(compiled, target_version):
        return PolicyEvaluation(
            PolicyState.UNSAFE,
            "the exception blocks only the current version, not the complete release family",
        )
    if matched_packages:
        return PolicyEvaluation(
            PolicyState.UNSAFE,
            f"the exception blocks only {len(matched_packages)} of {len(package_names)} packages",
        )
    return PolicyEvaluation(
        PolicyState.UNSAFE,
        "the exception does not block the UniBPM release family or all protected packages",
    )


def evaluate_policy(
    duplicates_allowed: object,
    exception_regex: object,
    target_version: str,
    package_names: list[str],
) -> PolicyEvaluation:
    if type(duplicates_allowed) is not bool:  # bool, not truthy integers or strings
        return PolicyEvaluation(
            PolicyState.UNKNOWN,
            "mavenDuplicatesAllowed is missing or has an unexpected type",
        )
    if not isinstance(exception_regex, str):
        return PolicyEvaluation(
            PolicyState.UNKNOWN,
            "mavenDuplicateExceptionRegex is missing or has an unexpected type",
        )
    if duplicates_allowed:
        return evaluate_targeted_immutable(exception_regex, target_version, package_names)
    return evaluate_global_immutable(exception_regex, target_version, package_names)


def parse_policy_response(
    payload: bytes,
    target_version: str,
    package_names: list[str],
) -> PolicyState:
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise unknown("GitLab GraphQL response is not valid JSON") from exc
    if not isinstance(document, dict):
        raise unknown("GitLab GraphQL response has an unexpected shape")
    if document.get("errors"):
        raise unknown("GitLab GraphQL returned errors; Maven policy is unknown")
    data = document.get("data")
    metadata = data.get("metadata") if isinstance(data, dict) else None
    gitlab_version = metadata.get("version") if isinstance(metadata, dict) else None
    namespace = data.get("namespace") if isinstance(data, dict) else None
    policy = namespace.get("packageSettings") if isinstance(namespace, dict) else None
    if not isinstance(policy, dict):
        raise unknown("GitLab namespace Maven package policy is unavailable")
    if "mavenDuplicatesAllowed" not in policy or "mavenDuplicateExceptionRegex" not in policy:
        raise unknown("GitLab namespace Maven package policy fields are missing")

    evaluation = evaluate_policy(
        policy["mavenDuplicatesAllowed"],
        policy["mavenDuplicateExceptionRegex"],
        target_version,
        package_names,
    )
    validate_gitlab_version(
        gitlab_version,
        targeted=evaluation.state == PolicyState.SAFE_TARGETED_IMMUTABLE,
    )
    if evaluation.state not in {
        PolicyState.SAFE_GLOBAL_IMMUTABLE,
        PolicyState.SAFE_TARGETED_IMMUTABLE,
    }:
        raise GitLabPolicyError(evaluation.state, evaluation.reason)
    return evaluation.state


def check_gitlab_maven_policy(
    gitlab_url: str,
    namespace: str,
    token: str,
    target_version: str,
    package_names: list[str],
    *,
    opener: urllib.request.OpenerDirector | None = None,
) -> PolicyState:
    validate_configuration(gitlab_url, namespace, token)
    if not target_version or "\r" in target_version or "\n" in target_version:
        raise unknown("target Maven version must be non-empty and single-line")
    release_family_prefix(target_version)
    validate_package_names(package_names)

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
                raise unknown(f"GitLab GraphQL returned unexpected HTTP status {status}")
            payload = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise unknown(
            f"GitLab GraphQL returned HTTP status {exc.code}; Maven policy is unknown"
        ) from None
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
        raise unknown(
            f"GitLab policy request failed ({type(exc).__name__}); Maven policy is unknown"
        ) from None
    if len(payload) > MAX_RESPONSE_BYTES:
        raise unknown("GitLab GraphQL response exceeds the safe size limit")
    return parse_policy_response(payload, target_version, package_names)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-version", required=True)
    parser.add_argument("--package-name", action="append", required=True)
    args = parser.parse_args()
    try:
        state = check_gitlab_maven_policy(
            os.environ.get(GITLAB_URL_ENV, ""),
            os.environ.get(GITLAB_NAMESPACE_ENV, ""),
            os.environ.get(GITLAB_TOKEN_ENV, ""),
            args.target_version,
            args.package_name,
        )
    except GitLabPolicyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Maven immutability policy: {state.value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
