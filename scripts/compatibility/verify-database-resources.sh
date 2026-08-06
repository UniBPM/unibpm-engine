#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

changed_files="$(git diff --name-only --diff-filter=ACDMRTUXB upstream/7.24 -- \
  'engine/src/main/resources/org/camunda/bpm/engine/db/**' \
  'distro/sql-script/src/**')"

if [[ -n "$changed_files" ]]; then
  echo "ERROR: database schema, Liquibase, SQL, or ACT_* resources changed:" >&2
  printf '%s\n' "$changed_files" >&2
  exit 1
fi

echo "PASS: database schema, Liquibase, SQL, and ACT_* resources are unchanged relative to upstream/7.24"
