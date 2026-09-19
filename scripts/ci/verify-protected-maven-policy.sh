#!/usr/bin/env bash
set -euo pipefail
set +x

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

release_branch="${CI_COMMIT_BRANCH:-}"
release_tag="${CI_COMMIT_TAG:-}"
protected_ref="${CI_COMMIT_REF_PROTECTED:-false}"
if [[ "$release_branch" != "development" ]]; then
  echo "ERROR: the real Maven policy check is allowed only on the development branch" >&2
  exit 1
fi
if [[ -n "$release_tag" ]]; then
  echo "ERROR: the real Maven policy check must not run in a tag pipeline" >&2
  exit 1
fi
if [[ "$protected_ref" != "true" ]]; then
  echo "ERROR: the development branch must be a protected GitLab ref" >&2
  exit 1
fi

fork_version="$(awk -F'|' '
  !/^#/ && $1 != "kind" { versions[$5] = 1 }
  END {
    if (length(versions) != 1) exit 1
    for (version in versions) print version
  }
' ci/maven-publication-allowlist.txt)"
if [[ "$fork_version" != "7.24.0-unibpm.2" ]]; then
  echo "ERROR: allowlisted fork version is not the approved first release version" >&2
  exit 1
fi

policy_args=(--target-version "$fork_version")
coordinate_count=0
while IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path; do
  [[ "$kind" == "kind" || -z "$kind" || "$kind" == \#* ]] && continue
  gitlab_package_name="${group_id//./\/}/$artifact_id"
  policy_args+=(--package-name "$gitlab_package_name")
  coordinate_count="$((coordinate_count + 1))"
done < ci/maven-publication-allowlist.txt
if [[ "$coordinate_count" -ne 43 ]]; then
  echo "ERROR: protected Maven policy gate expected 43 publication coordinates" >&2
  exit 1
fi

mkdir -p build/reports
report="build/reports/gitlab-maven-policy.txt"
if python3 scripts/lib/check_gitlab_maven_policy.py "${policy_args[@]}" >"$report" 2>&1; then
  policy_result="$(cat "$report")"
  case "$policy_result" in
    "Maven immutability policy: SAFE_TARGETED_IMMUTABLE")
      printf '%s\n' "$policy_result"
      ;;
    *)
      echo "ERROR: Maven policy checker returned an unknown success state" >&2
      exit 1
      ;;
  esac
else
  cat "$report" >&2
  exit 1
fi
