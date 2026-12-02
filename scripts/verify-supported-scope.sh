#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

./scripts/verify-build-toolchain.sh
python3 scripts/lib/fork_release.py verify-supported-static

selectors="$(awk '!/^#/ && NF { values = values separator $0; separator = "," } END { print values }' ci/maven-verify-roots.txt)"
mkdir -p build/reports
build_log="$repo_root/build/reports/maven-verify.log"
started_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
started_epoch="$(date +%s)"

goals=(clean verify)
options=(-Duser.timezone=Europe/Berlin)
case "${1:-}" in
  "")
    ;;
  --public-release)
    export PREPARE_PUBLIC_MAVEN=true
    goals+=(
      org.apache.maven.plugins:maven-source-plugin:3.4.0:jar-no-fork
      org.apache.maven.plugins:maven-javadoc-plugin:3.11.3:jar
    )
    options+=(-Ppublic-release-docs -DdetectOfflineLinks=false
      -Dencoding=UTF-8 -Ddocencoding=UTF-8 -Dcharset=UTF-8)
    ;;
  *)
    echo "Usage: $0 [--public-release]" >&2
    exit 2
    ;;
esac

set +e
./mvnw \
  -B -ntp \
  -pl "$selectors" \
  -am \
  "${goals[@]}" "${options[@]}" \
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
