#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

./scripts/verify-build-toolchain.sh
./scripts/verify-publication-manifest.sh

fork_version="7.24.0-unibpm.1"
allowlist="ci/maven-publication-allowlist.txt"
audit_root="$(mktemp -d "${TMPDIR:-/tmp}/unibpm-publication-consumer.XXXXXX")"
staging_repo="$audit_root/repository"
bootstrap_m2="$audit_root/bootstrap-m2"
fresh_m2="$audit_root/consumer-m2"
consumer_dir="$audit_root/consumer"
tree_file="$audit_root/dependency-tree.txt"
mkdir -p "$staging_repo" "$bootstrap_m2" "$fresh_m2" "$consumer_dir"

cleanup() {
  if [[ "$audit_root" == *"/unibpm-publication-consumer."* ]]; then
    rm -rf "$audit_root"
  fi
}
trap cleanup EXIT

repository_url="$(python3 - "$staging_repo" <<'PY'
from pathlib import Path
import sys
print(Path(sys.argv[1]).resolve().as_uri())
PY
)"

stage_maven=(
  ./mvnw --batch-mode --no-transfer-progress -N
  -Dmaven.repo.local="$bootstrap_m2"
  org.apache.maven.plugins:maven-deploy-plugin:2.8.2:deploy-file
)

while IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path; do
  [[ "$kind" == "kind" ]] && continue
  [[ -z "$kind" || "$kind" == \#* ]] && continue
  pom_file="$module_path/pom.xml"
  [[ "$module_path" == "." ]] && pom_file="pom.xml"
  if [[ ! -f "$expected_output" || ! -f "$pom_file" ]]; then
    echo "ERROR: allowlisted local publication input is missing: $expected_output or $pom_file" >&2
    exit 1
  fi
  deploy_args=(
    -DrepositoryId=unibpm-local-publication-audit
    -Durl="$repository_url"
    -Dfile="$expected_output"
    -DpomFile="$pom_file"
    -DgeneratePom=false
  )
  [[ "$packaging" != "pom" ]] && deploy_args+=(-Dpackaging="$packaging")
  [[ "$classifier" != "-" ]] && deploy_args+=(-Dclassifier="$classifier")
  "${stage_maven[@]}" "${deploy_args[@]}" >/dev/null
done < "$allowlist"

python3 - "$staging_repo" "$allowlist" "$fork_version" <<'PY'
from pathlib import Path
import sys

repository, allowlist_path, version = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
lines = [line for line in allowlist_path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
header = lines[0].split("|")
rows = [dict(zip(header, line.split("|"))) for line in lines[1:]]
expected = {(row["group_id"], row["artifact_id"]) for row in rows}
actual = set()
for directory in repository.rglob(version):
    if directory.is_dir():
        parts = directory.relative_to(repository).parts
        actual.add((".".join(parts[:-2]), parts[-2]))
if len(rows) != 37 or len(expected) != 37:
    raise SystemExit(f"expected 37 unique allowlist coordinates, got rows={len(rows)} unique={len(expected)}")
if actual != expected:
    raise SystemExit(f"staging coordinate mismatch: missing={sorted(expected-actual)} extra={sorted(actual-expected)}")
if any(path.suffix == ".war" for path in repository.rglob("*.war")):
    raise SystemExit("unsupported WAR entered the local staging repository")
webjar = repository / "org/camunda/bpm/webapp/camunda-webapp-webjar" / version / f"camunda-webapp-webjar-{version}.jar"
classes = repository / "org/camunda/bpm/webapp/camunda-webapp-jakarta" / version / f"camunda-webapp-jakarta-{version}-classes.jar"
if not webjar.is_file() or not classes.is_file():
    raise SystemExit("required Webjar or Jakarta classes classifier is missing from staging")
print("PASS: local staging contains exactly 37 allowlisted coordinates and no WAR")
PY

consumer_pom="$consumer_dir/pom.xml"
python3 - "$consumer_pom" "$repository_url" "$fork_version" <<'PY'
from pathlib import Path
import sys

path, repository_url, version = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
path.write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>audit.consumer</groupId>
  <artifactId>unibpm-publication-consumer-smoke</artifactId>
  <version>1.0.0</version>
  <repositories>
    <repository>
      <id>unibpm-local-publication-audit</id>
      <url>{repository_url}</url>
      <releases><enabled>true</enabled></releases>
      <snapshots><enabled>false</enabled></snapshots>
    </repository>
  </repositories>
  <dependencyManagement>
    <dependencies>
      <dependency>
        <groupId>org.camunda.bpm</groupId>
        <artifactId>camunda-bom</artifactId>
        <version>{version}</version>
        <type>pom</type>
        <scope>import</scope>
      </dependency>
    </dependencies>
  </dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>org.camunda.bpm.springboot</groupId>
      <artifactId>camunda-bpm-spring-boot-starter-rest</artifactId>
    </dependency>
    <dependency>
      <groupId>org.camunda.bpm.springboot</groupId>
      <artifactId>camunda-bpm-spring-boot-starter-webapp</artifactId>
    </dependency>
    <dependency>
      <groupId>org.camunda.spin</groupId>
      <artifactId>camunda-spin-dataformat-json-jackson</artifactId>
    </dependency>
    <dependency>
      <groupId>org.camunda.bpm</groupId>
      <artifactId>camunda-engine-plugin-spin</artifactId>
    </dependency>
    <dependency>
      <groupId>org.camunda.bpm.model</groupId>
      <artifactId>camunda-bpmn-model</artifactId>
    </dependency>
  </dependencies>
</project>
''', encoding="utf-8")
PY

consumer_settings="$consumer_dir/settings.xml"
python3 - "$consumer_settings" "$repository_url" <<'PY'
from html import escape
from pathlib import Path
import sys

path, repository_url = Path(sys.argv[1]), escape(sys.argv[2], quote=True)
path.write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<settings xmlns="http://maven.apache.org/SETTINGS/1.0.0"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="http://maven.apache.org/SETTINGS/1.0.0 https://maven.apache.org/xsd/settings-1.0.0.xsd">
  <profiles>
    <profile>
      <id>unibpm-local-publication-audit</id>
      <repositories>
        <repository>
          <id>unibpm-local-publication-audit</id>
          <url>{repository_url}</url>
          <releases><enabled>true</enabled></releases>
          <snapshots><enabled>false</enabled></snapshots>
        </repository>
      </repositories>
    </profile>
  </profiles>
  <activeProfiles>
    <activeProfile>unibpm-local-publication-audit</activeProfile>
  </activeProfiles>
</settings>
''', encoding="utf-8")
PY

consumer_maven=(
  ./mvnw --batch-mode --no-transfer-progress -U
  --settings "$consumer_settings"
  -f "$consumer_pom"
  -Dmaven.repo.local="$fresh_m2"
)
"${consumer_maven[@]}" dependency:tree -Dverbose -DoutputFile="$tree_file"
"${consumer_maven[@]}" dependency:go-offline
"${consumer_maven[@]}" test

if [[ "${UNIBPM_GENERATE_SBOM:-false}" == "true" ]]; then
  sbom_name="unibpm-release-sbom"
  sbom_log="$audit_root/cyclonedx.log"
  set +e
  "${consumer_maven[@]}" \
    org.cyclonedx:cyclonedx-maven-plugin:2.9.2:makeBom \
    -DoutputFormat=json \
    -DoutputName="$sbom_name" \
    -DoutputDirectory="$consumer_dir/target" \
    -DschemaVersion=1.6 \
    -DincludeTestScope=false \
    -Dcyclonedx.skipAttach=true \
    2>&1 | tee "$sbom_log"
  sbom_exit="${PIPESTATUS[0]}"
  set -e
  if [[ "$sbom_exit" -ne 0 ]]; then
    echo "ERROR: CycloneDX Maven generation failed" >&2
    exit "$sbom_exit"
  fi
  if grep -Fq 'Unable to create Maven project' "$sbom_log"; then
    echo "ERROR: CycloneDX could not resolve complete Maven project metadata" >&2
    exit 1
  fi
  sbom_source="$consumer_dir/target/$sbom_name.json"
  sbom_destination="build/reports/unibpm-release-sbom.cdx.json"
  [[ -s "$sbom_source" ]] || { echo "ERROR: CycloneDX JSON SBOM output is missing" >&2; exit 1; }
  cp "$sbom_source" "$sbom_destination"
  python3 scripts/ci/verify_release_sbom.py "$sbom_destination"
fi

python3 - "$tree_file" "$fork_version" <<'PY'
from pathlib import Path
import re
import sys

tree = Path(sys.argv[1]).read_text(encoding="utf-8")
version = sys.argv[2]
required = [
    f"org.camunda.bpm.webapp:camunda-webapp-webjar:jar:{version}",
    f"org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes:{version}",
    f"org.camunda.bpm:camunda-engine-rest-core-jakarta:jar:{version}",
    f"org.camunda.bpm:camunda-engine-spring-6:jar:{version}",
    f"org.camunda.spin:camunda-spin-dataformat-json-jackson:jar:{version}",
]
missing = [coordinate for coordinate in required if coordinate not in tree]
if missing:
    raise SystemExit(f"required consumer dependency paths are missing: {missing}")

for raw in tree.splitlines():
    marker = raw.find("org.camunda.")
    if marker < 0:
        continue
    coordinate = raw[marker:].strip()
    fields = coordinate.split(":")
    if len(fields) not in {5, 6}:
        continue
    group, artifact = fields[0], fields[1]
    fork_owned = group == "org.camunda.bpm" or group.startswith("org.camunda.bpm.") or group in {
        "org.camunda.commons", "org.camunda.spin"
    }
    if not fork_owned:
        continue
    actual_version = fields[-2]
    if actual_version != version:
        raise SystemExit(f"fork-owned dependency has unexpected version: {coordinate}")
    forbidden = re.compile(
        r"(?:connect|(?:^|-)cdi(?:-|$)|javaee|ejb|wildfly|jboss|tomcat|quarkus|"
        r"camunda-bpm-run|external-task-client|enterprise)", re.IGNORECASE
    )
    if forbidden.search(artifact):
        raise SystemExit(f"unsupported fork dependency resolved: {coordinate}")
print("PASS: fresh consumer resolved the required fork surface at one fork version with no excluded module")
PY

cat > build/reports/publication-consumer-smoke.txt <<'EOF'
UniBPM publication consumer smoke test
Result: SUCCESS
Fork version: 7.24.0-unibpm.1
Staged publication coordinates: 37
Fresh Maven dependency cache: YES
dependency:tree: SUCCESS
dependency:go-offline: SUCCESS
test: SUCCESS
Webjar resolved: YES
Jakarta Webapp classes classifier resolved: YES
Jakarta REST resolved: YES
Spring 6 resolved: YES
Spin JSON resolved: YES
Excluded fork modules resolved: NO
Fork-owned 7.24.0 runtime artifacts resolved: NO
External publication performed: NO
EOF

echo "PASS: isolated publication consumer smoke test completed"
