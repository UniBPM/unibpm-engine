#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

base_version="7.24.0"
previous_version="7.25.0"
fork_version="7.25.1"

./scripts/verify-build-toolchain.sh

current_version="$(python3 -c 'import xml.etree.ElementTree as E; r=E.parse("pom.xml").getroot(); n={"m":"http://maven.apache.org/POM/4.0.0"}; print(r.find("m:version", n).text.strip())')"

case "$current_version" in
  "$base_version"|"$previous_version")
    ./mvnw --batch-mode --no-transfer-progress \
      org.codehaus.mojo:versions-maven-plugin:2.21.0:set \
      -DoldVersion="$current_version" \
      -DnewVersion="$fork_version" \
      -DprocessAllModules=true \
      -DgenerateBackupPoms=false
    ;;
  "$fork_version")
    echo "Fork version is already set to $fork_version; verifying the existing change."
    ;;
  *)
    echo "ERROR: root version is $current_version; expected $base_version, $previous_version or $fork_version" >&2
    exit 1
    ;;
esac

./scripts/verify-fork-version.sh
python3 scripts/lib/fork_release.py version-report
