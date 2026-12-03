#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

maven_options=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --boot)
      if [[ "${2:-}" != "4" ]]; then
        echo "ERROR: --boot requires 4" >&2
        exit 2
      fi
      shift 2
      ;;
    --help|-h)
      echo "Usage: ./scripts/build-camunda-run.sh [--boot 4] [Maven options]"
      echo "Builds UniBPM Engine Run 4 from this checkout, including tests."
      exit 0
      ;;
    *) maven_options+=("$1"); shift ;;
  esac
done
./scripts/verify-build-toolchain.sh
./mvnw --batch-mode --no-transfer-progress \
  -pl :camunda-bpm-run-4 -am clean verify \
  -Duser.timezone=Europe/Berlin ${maven_options[@]+"${maven_options[@]}"}

python3 - <<'PY'
from pathlib import Path
import io
import xml.etree.ElementTree as ET
import zipfile

root = ET.parse("pom.xml").getroot()
version = root.findtext("{http://maven.apache.org/POM/4.0.0}version")
artifact_id = "unibpm-engine-run-boot4"
directory = Path("distro/run-4/distro/target")
for extension in ("zip", "tar.gz"):
    artifact = directory / f"{artifact_id}-{version}.{extension}"
    if not artifact.is_file():
        raise SystemExit(f"ERROR: distribution was not created: {artifact}")
    print(f"Built: {artifact}")
with zipfile.ZipFile(directory / f"{artifact_id}-{version}.zip") as archive:
    webjar = f"internal/webapps/unibpm-engine-webapp-webjar-{version}.jar"
    with zipfile.ZipFile(io.BytesIO(archive.read(webjar))) as resources:
        for app in ("cockpit", "tasklist", "admin"):
            index = f"META-INF/resources/webjars/camunda/app/{app}/index.html"
            if index not in resources.namelist():
                raise SystemExit("ERROR: Webapp assets are missing; rebuild without skipping frontend")
print("Extract either archive, then run ./start.sh --webapps --rest inside it.")
print("Open http://localhost:8080/camunda/ and sign in with demo / demo.")
PY
