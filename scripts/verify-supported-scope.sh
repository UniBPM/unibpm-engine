#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

java17_home="/Users/andreyzakharenkov/Library/Java/JavaVirtualMachines/ms-17.0.20/Contents/Home"
if [[ -d "$java17_home" ]]; then
  export JAVA_HOME="$java17_home"
  export PATH="$JAVA_HOME/bin:$PATH"
fi

python3 scripts/lib/fork_release.py verify-supported-static

selectors="$(awk '!/^#/ && NF { values = values separator $0; separator = "," } END { print values }' ci/maven-verify-roots.txt)"
build_log="$(mktemp "${TMPDIR:-/tmp}/unibpm-supported-build.XXXXXX")"
trap 'rm -f "$build_log"' EXIT
started_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
started_epoch="$(date +%s)"

set +e
./mvnw \
  -pl "$selectors" \
  -am \
  clean verify \
  -Duser.timezone=Europe/Berlin \
  2>&1 | tee "$build_log"
build_exit="${PIPESTATUS[0]}"
set -e

finished_epoch="$(date +%s)"
finished_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
duration_seconds="$((finished_epoch - started_epoch))"

python3 scripts/lib/create_reactor_report.py \
  --log "$build_log" \
  --exit-code "$build_exit" \
  --duration-seconds "$duration_seconds" \
  --started-at "$started_at" \
  --finished-at "$finished_at"

if [[ "$build_exit" -ne 0 ]]; then
  echo "ERROR: supported-scope clean verify failed; see build/reports/verification-reactor.txt" >&2
  exit "$build_exit"
fi

echo "PASS: supported-scope clean verify completed with tests enabled"
