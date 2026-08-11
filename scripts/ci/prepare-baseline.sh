#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

baseline_commit="2d8b7ed86ba912991613a99eea25ce7c486604d9"
baseline_ref="refs/heads/upstream/7.24"
baseline_tag="7.24.0"

if ! git cat-file -e "$baseline_commit^{commit}" 2>/dev/null; then
  echo "ERROR: immutable Camunda 7.24.0 baseline commit is absent from the checkout" >&2
  exit 1
fi
if [[ "$(git rev-parse "$baseline_tag^{commit}" 2>/dev/null || true)" != "$baseline_commit" ]]; then
  echo "ERROR: tag $baseline_tag does not resolve to the accepted immutable baseline" >&2
  exit 1
fi

if git show-ref --verify --quiet "$baseline_ref"; then
  if [[ "$(git rev-parse "$baseline_ref^{commit}")" != "$baseline_commit" ]]; then
    echo "ERROR: existing upstream/7.24 ref does not resolve to the accepted baseline" >&2
    exit 1
  fi
else
  # GitLab checks out detached commits and does not create every server branch
  # locally. Create the guard's transient local baseline ref only after the
  # immutable tag and commit have both been verified.
  git update-ref "$baseline_ref" "$baseline_commit"
fi

if ! git merge-base --is-ancestor "$baseline_commit" HEAD; then
  echo "ERROR: pipeline commit does not descend from the accepted 7.24.0 baseline" >&2
  exit 1
fi

echo "PASS: immutable upstream/7.24 compatibility baseline is available"
