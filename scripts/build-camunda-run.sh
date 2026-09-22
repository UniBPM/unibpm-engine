#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if [[ "${1:-}" == "--help" ]]; then
  echo "Usage: ./scripts/build-camunda-run.sh [Maven options]"
  echo "Builds Camunda BPM Run for Boot 4 from this checkout, including tests."
  echo "Example: ./scripts/build-camunda-run.sh -DskipTests"
  exit 0
fi

./scripts/verify-build-toolchain.sh
./mvnw --batch-mode --no-transfer-progress \
  -pl :camunda-bpm-run-4 -am clean verify \
  -Duser.timezone=Europe/Berlin "$@"

python3 - <<'PY'
from pathlib import Path
import io
import xml.etree.ElementTree as ET
import zipfile

root = ET.parse("pom.xml").getroot()
version = root.findtext("{http://maven.apache.org/POM/4.0.0}version")
directory = Path("distro/run-4/distro/target")
for extension in ("zip", "tar.gz"):
    artifact = directory / f"camunda-bpm-run-4-{version}.{extension}"
    if not artifact.is_file():
        raise SystemExit(f"ERROR: distribution was not created: {artifact}")
    print(f"Built: {artifact}")
with zipfile.ZipFile(directory / f"camunda-bpm-run-4-{version}.zip") as archive:
    webjar = f"internal/webapps/camunda-webapp-webjar-{version}.jar"
    with zipfile.ZipFile(io.BytesIO(archive.read(webjar))) as resources:
        for app in ("cockpit", "tasklist", "admin"):
            index = f"META-INF/resources/webjars/camunda/app/{app}/index.html"
            if index not in resources.namelist():
                raise SystemExit("ERROR: Webapp assets are missing; rebuild without skipping frontend")
print("Extract either archive, then run ./start.sh --webapps --rest inside it.")
print("Open http://localhost:8080/camunda/ and sign in with demo / demo.")
PY
