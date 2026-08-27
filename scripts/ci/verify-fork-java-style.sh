#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

baseline_ref="upstream/7.24"
if ! git cat-file -e "$baseline_ref^{commit}" 2>/dev/null; then
  echo "ERROR: immutable Checkstyle baseline is unavailable: $baseline_ref" >&2
  exit 1
fi

java_files=()
while IFS= read -r path; do
  [[ -n "$path" ]] && java_files+=("$path")
done < <(git diff --name-only --diff-filter=ACMR "$baseline_ref"...HEAD -- '*.java')

mkdir -p build/reports
report="build/reports/checkstyle.txt"
if [[ "${#java_files[@]}" -eq 0 ]]; then
  printf '%s\n' "PASS: no Java source differs from $baseline_ref; Checkstyle input is empty" | tee "$report"
  exit 0
fi

modules=()
includes=()
append_unique() {
  local value="$1"
  shift
  local existing
  for existing in "$@"; do
    [[ "$existing" == "$value" ]] && return 0
  done
  return 1
}

for path in "${java_files[@]}"; do
  module_path=""
  include_path=""
  case "$path" in
    src/main/java/*)
      module_path="."
      include_path="${path#src/main/java/}"
      ;;
    src/test/java/*)
      module_path="."
      include_path="${path#src/test/java/}"
      ;;
    */src/main/java/*)
      module_path="${path%%/src/main/java/*}"
      include_path="${path#*/src/main/java/}"
      ;;
    */src/test/java/*)
      module_path="${path%%/src/test/java/*}"
      include_path="${path#*/src/test/java/}"
      ;;
    *)
      echo "ERROR: changed Java source is outside a supported Maven source tree: $path" >&2
      exit 1
      ;;
  esac
  if [[ ! -f "$module_path/pom.xml" ]]; then
    echo "ERROR: unable to identify the Maven module for changed Java source: $path" >&2
    exit 1
  fi
  if [[ "${#modules[@]}" -eq 0 ]] || ! append_unique "$module_path" "${modules[@]}"; then
    modules+=("$module_path")
  fi
  if [[ "${#includes[@]}" -eq 0 ]] || ! append_unique "$include_path" "${includes[@]}"; then
    includes+=("$include_path")
  fi
done

modules_csv="$(IFS=,; printf '%s' "${modules[*]}")"
includes_csv="$(IFS=,; printf '%s' "${includes[*]}")"
cache_file="${TMPDIR:-/tmp}/unibpm-checkstyle-${CI_JOB_ID:-$$}.cache"
trap 'rm -f "$cache_file"' EXIT

./mvnw --batch-mode --no-transfer-progress \
  -pl "$modules_csv" \
  -am \
  org.apache.maven.plugins:maven-checkstyle-plugin:3.5.0:check \
  -Dcheckstyle.config.location=google_checks.xml \
  -Dcheckstyle.includes="$includes_csv" \
  -Dcheckstyle.includeTestSourceDirectory=true \
  -Dcheckstyle.consoleOutput=true \
  -Dcheckstyle.failOnViolation=true \
  -Dcheckstyle.violationSeverity=warning \
  -Dcheckstyle.cacheFile="$cache_file" \
  2>&1 | tee "$report"

echo "PASS: pinned Checkstyle validated ${#java_files[@]} fork-changed Java source files" | tee -a "$report"
