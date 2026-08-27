#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if ! command -v java >/dev/null 2>&1; then
  echo "ERROR: java is not available through JAVA_HOME/PATH" >&2
  exit 1
fi

java_specification_version="$(java -XshowSettings:properties -version 2>&1 | awk -F= '/^[[:space:]]*java.specification.version[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print $2; exit}')"
java_major="${java_specification_version%%.*}"
if [[ "$java_specification_version" == 1.* ]]; then
  java_major="${java_specification_version#1.}"
  java_major="${java_major%%.*}"
fi
if [[ "$java_major" != "17" ]]; then
  echo "ERROR: Java 17 is required; active java specification version is ${java_specification_version:-unknown}" >&2
  exit 1
fi

maven_output="$(./mvnw --version 2>&1)"
maven_version="$(awk '/^Apache Maven /{print $3; exit}' <<< "$maven_output")"
maven_java_version="$(awk -F'[:,]' '/^Java version:/{value=$2; gsub(/^[[:space:]]+|[[:space:]]+$/, "", value); print value; exit}' <<< "$maven_output")"
maven_java_major="${maven_java_version%%.*}"
if [[ "$maven_version" != "3.8.8" ]]; then
  echo "ERROR: Maven Wrapper 3.8.8 is required; active wrapper version is ${maven_version:-unknown}" >&2
  exit 1
fi
if [[ "$maven_java_major" != "17" ]]; then
  echo "ERROR: Maven Wrapper must run on Java 17; active Maven Java is ${maven_java_version:-unknown}" >&2
  exit 1
fi

echo "PASS: active Java major is 17 and Maven Wrapper version is 3.8.8"
