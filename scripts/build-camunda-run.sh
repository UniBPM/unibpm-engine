#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

boot_major=4
maven_options=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --boot)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --boot requires 3 or 4" >&2
        exit 2
      fi
      boot_major="$2"
      shift 2
      ;;
    --help|-h)
      echo "Usage: ./scripts/build-camunda-run.sh [--boot 3|4] [Maven options]"
      echo "Builds UniBPM Engine Run from this checkout, including tests (default: Boot 4)."
      echo "Example: ./scripts/build-camunda-run.sh --boot 3 -DskipTests"
      exit 0
      ;;
    *) maven_options+=("$1"); shift ;;
  esac
done
case "$boot_major" in
  3) artifact_id=camunda-bpm-run ;;
  4) artifact_id=camunda-bpm-run-4 ;;
  *) echo "ERROR: --boot must be 3 or 4" >&2; exit 2 ;;
esac

./scripts/verify-build-toolchain.sh
./mvnw --batch-mode --no-transfer-progress \
  -pl ":$artifact_id" -am clean verify \
  -Duser.timezone=Europe/Berlin ${maven_options[@]+"${maven_options[@]}"}

python3 - "$boot_major" <<'PY'
from pathlib import Path
import io
import sys
import xml.etree.ElementTree as ET
import zipfile

root = ET.parse("pom.xml").getroot()
version = root.findtext("{http://maven.apache.org/POM/4.0.0}version")
boot_major = sys.argv[1]
artifact_id = "camunda-bpm-run" if boot_major == "3" else "unibpm-engine-run-boot4"
run_directory = "run" if boot_major == "3" else "run-4"
directory = Path("distro") / run_directory / "distro/target"
for extension in ("zip", "tar.gz"):
    artifact = directory / f"{artifact_id}-{version}.{extension}"
    if not artifact.is_file():
        raise SystemExit(f"ERROR: distribution was not created: {artifact}")
    print(f"Built: {artifact}")
with zipfile.ZipFile(directory / f"{artifact_id}-{version}.zip") as archive:
    webjar = f"internal/webapps/camunda-webapp-webjar-{version}.jar"
    with zipfile.ZipFile(io.BytesIO(archive.read(webjar))) as resources:
        for app in ("cockpit", "tasklist", "admin"):
            index = f"META-INF/resources/webjars/camunda/app/{app}/index.html"
            if index not in resources.namelist():
                raise SystemExit("ERROR: Webapp assets are missing; rebuild without skipping frontend")
print("Extract either archive, then run ./start.sh --webapps --rest inside it.")
print("Open http://localhost:8080/camunda/ and sign in with demo / demo.")
PY
