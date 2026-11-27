#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

./scripts/verify-build-toolchain.sh
./scripts/verify-publication-manifest.sh

fork_version="7.25.1"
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
if len(rows) != 47 or len(expected) != 47:
    raise SystemExit(f"expected 47 unique allowlist coordinates, got rows={len(rows)} unique={len(expected)}")
if actual != expected:
    raise SystemExit(f"staging coordinate mismatch: missing={sorted(expected-actual)} extra={sorted(actual-expected)}")
if any(path.suffix == ".war" for path in repository.rglob("*.war")):
    raise SystemExit("unsupported WAR entered the local staging repository")
webjar = repository / "org/camunda/bpm/webapp/camunda-webapp-webjar" / version / f"camunda-webapp-webjar-{version}.jar"
classes = repository / "org/camunda/bpm/webapp/camunda-webapp-jakarta" / version / f"camunda-webapp-jakarta-{version}-classes.jar"
if not webjar.is_file() or not classes.is_file():
    raise SystemExit("required Webjar or Jakarta classes classifier is missing from staging")
print("PASS: local staging contains exactly 47 allowlisted coordinates and no WAR")
PY

for boot_major in 3 4; do
consumer_dir="$audit_root/consumer-$boot_major"
fresh_m2="$audit_root/consumer-m2-$boot_major"
tree_file="$audit_root/dependency-tree-$boot_major.txt"
mkdir -p "$consumer_dir" "$fresh_m2"
consumer_pom="$consumer_dir/pom.xml"
python3 - "$consumer_pom" "$repository_url" "$fork_version" "$boot_major" <<'PY'
from pathlib import Path
import sys

path, repository_url, version = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
boot_major = sys.argv[4]
boot_version = "4.1.3" if boot_major == "4" else "3.5.16"
starter_suffix = "-4" if boot_major == "4" else ""
keycloak_dependency = ""
if boot_major == "4":
    # The public platform BOM is the only dependency-management input.
    management = f"""      <dependency>
        <groupId>org.camunda.bpm</groupId>
        <artifactId>camunda-bom-spring-boot-4</artifactId>
        <version>{version}</version>
        <type>pom</type><scope>import</scope>
      </dependency>
"""
    keycloak_dependency = """    <dependency>
      <groupId>org.camunda.bpm.extension</groupId>
      <artifactId>camunda-platform-7-keycloak-spring-7</artifactId>
    </dependency>
    <dependency>
      <groupId>org.apache.httpcomponents.core5</groupId>
      <artifactId>httpcore5-h2</artifactId>
    </dependency>
"""
else:
    management = f"""      <dependency>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-dependencies</artifactId>
        <version>{boot_version}</version>
        <type>pom</type><scope>import</scope>
      </dependency>
      <dependency>
        <groupId>org.camunda.bpm</groupId>
        <artifactId>camunda-bom</artifactId>
        <version>{version}</version>
        <type>pom</type><scope>import</scope>
      </dependency>
"""
path.write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>audit.consumer</groupId>
  <artifactId>unibpm-publication-consumer-smoke-{boot_major}</artifactId>
  <version>1.0.0</version>
  <licenses>
    <license>
      <name>Apache License, Version 2.0</name>
      <url>https://www.apache.org/licenses/LICENSE-2.0.txt</url>
    </license>
  </licenses>
  <properties>
    <maven.compiler.release>17</maven.compiler.release>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
  </properties>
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
{management}    </dependencies>
  </dependencyManagement>
  <dependencies>
{keycloak_dependency}    <dependency>
      <groupId>org.camunda.bpm.springboot</groupId>
      <artifactId>camunda-bpm-spring-boot-starter{starter_suffix}-rest</artifactId>
    </dependency>
    <dependency>
      <groupId>org.camunda.bpm.springboot</groupId>
      <artifactId>camunda-bpm-spring-boot-starter{starter_suffix}-webapp</artifactId>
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
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-jdbc</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-actuator</artifactId>
    </dependency>
    <dependency>
      <groupId>com.h2database</groupId>
      <artifactId>h2</artifactId>
      <scope>test</scope>
    </dependency>
    <dependency>
      <groupId>junit</groupId>
      <artifactId>junit</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
  <build>
    <plugins>
      <plugin>
        <groupId>org.apache.maven.plugins</groupId>
        <artifactId>maven-compiler-plugin</artifactId>
        <version>3.14.1</version>
      </plugin>
      <plugin>
        <groupId>org.apache.maven.plugins</groupId>
        <artifactId>maven-surefire-plugin</artifactId>
        <version>3.5.6</version>
        <configuration>
          <failIfNoTests>true</failIfNoTests>
          <systemPropertyVariables>
            <verification.boot.major>{boot_major}</verification.boot.major>
          </systemPropertyVariables>
        </configuration>
      </plugin>
    </plugins>
  </build>
</project>
''', encoding="utf-8")
PY

mkdir -p "$consumer_dir/src/test/java/org/unibpm/verification"
cp spring-boot-4-starter/starter-webapp/src/test/java/org/unibpm/verification/BootRuntimeSmokeTest.java \
  "$consumer_dir/src/test/java/org/unibpm/verification/"
if [[ "$boot_major" == "4" ]]; then
  cp extensions/keycloak-spring-7/src/test/java/org/unibpm/verification/*.java \
    "$consumer_dir/src/test/java/org/unibpm/verification/"
fi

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
mkdir -p "build/reports/publication-consumer-$boot_major"
cp "$consumer_dir"/target/surefire-reports/TEST-*.xml "build/reports/publication-consumer-$boot_major/"
cp "$tree_file" "build/reports/publication-consumer-$boot_major/dependency-tree.txt"

if [[ "${UNIBPM_GENERATE_SBOM:-false}" == "true" ]]; then
  sbom_name="unibpm-release-sbom-boot$boot_major"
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
  sbom_destination="build/reports/unibpm-release-sbom-boot$boot_major.cdx.json"
  [[ -s "$sbom_source" ]] || { echo "ERROR: CycloneDX JSON SBOM output is missing" >&2; exit 1; }
  cp "$sbom_source" "$sbom_destination"

fi

python3 - "$tree_file" "$fork_version" "$boot_major" <<'PY'
from pathlib import Path
import re
import sys

tree = Path(sys.argv[1]).read_text(encoding="utf-8")
version = sys.argv[2]
boot_major = sys.argv[3]
sys.path.insert(0, str(Path("scripts/lib").resolve()))
from fork_release import verify_consumer_tomcat, verify_keycloak_http_components
try:
    verify_consumer_tomcat(tree, boot_major)
    if boot_major == "4":
        verify_keycloak_http_components(tree)
except ValueError as error:
    raise SystemExit(str(error)) from error
spring_major = "7" if boot_major == "4" else "6"
required = [
    f"org.camunda.bpm.webapp:camunda-webapp-webjar:jar:{version}",
    f"org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes:{version}",
    f"org.camunda.bpm:camunda-engine-rest-core-jakarta:jar:{version}",
    f"org.camunda.bpm:camunda-mybatis:jar:{version}",
    f"org.camunda.bpm:camunda-engine-spring-{spring_major}:jar:{version}",
    f"org.camunda.spin:camunda-spin-dataformat-json-jackson:jar:{version}",
]
if boot_major == "4":
    required.append(f"org.camunda.bpm.extension:camunda-platform-7-keycloak-spring-7:jar:{version}")
if re.search(r"org.camunda.bpm.extension:camunda-platform-7-keycloak:jar:", tree):
    raise SystemExit("upstream Keycloak plugin must not coexist with the Spring 7 fork")
missing = [coordinate for coordinate in required if coordinate not in tree]
if missing:
    raise SystemExit(f"required consumer dependency paths are missing: {missing}")

for raw in tree.splitlines():
    if "omitted for" in raw:
        continue
    spring = re.search(r"org.springframework:spring-[^:]+:jar:([^:]+):", raw)
    if spring and not spring.group(1).startswith(spring_major + "."):
        raise SystemExit(f"mixed Spring Framework versions: {raw}")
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
if "org.mybatis:mybatis:jar:" in tree:
    raise SystemExit("upstream MyBatis JAR appeared alongside the patched module")

print("PASS: fresh consumer resolved the required fork surface at one fork version with no excluded module")
PY

if [[ "$boot_major" == "4" ]]; then
  # Maven inherits Boot's dependency management before it imports a child BOM.
  # Explicitly downgrade Tomcat so this control does not depend on Boot's defaults.
  parent_consumer="$audit_root/parent-consumer-4"
  unsafe_consumer="$audit_root/unsafe-parent-consumer-4"
  python3 - "$consumer_pom" "$parent_consumer" "$unsafe_consumer" "$fork_version" <<'PYPARENT'
from pathlib import Path
import copy
import sys
import xml.etree.ElementTree as ET

ns = "http://maven.apache.org/POM/4.0.0"
ET.register_namespace("", ns)
q = lambda name: "{" + ns + "}" + name
base = ET.parse(sys.argv[1]).getroot()
for directory, group, artifact, version, keep_import in (
    (sys.argv[2], "org.camunda.bpm", "camunda-spring-boot-4-parent", sys.argv[4], False),
    (sys.argv[3], "org.springframework.boot", "spring-boot-starter-parent", "4.1.3", True),
):
    root = copy.deepcopy(base)
    parent = ET.Element(q("parent"))
    for key, value in (("groupId", group), ("artifactId", artifact), ("version", version), ("relativePath", "")):
        ET.SubElement(parent, q(key)).text = value
    root.insert(1, parent)
    if not keep_import:
        root.remove(root.find(q("dependencyManagement")))
    else:
        ET.SubElement(root.find(q("properties")), q("tomcat.version")).text = "11.0.26"
    Path(directory).mkdir(parents=True, exist_ok=True)
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(Path(directory) / "pom.xml", encoding="utf-8", xml_declaration=True)
PYPARENT
  for variant in "$unsafe_consumer" "$parent_consumer"; do
    ./mvnw -B -ntp --settings "$consumer_settings" -f "$variant/pom.xml" \
      -Dmaven.repo.local="$fresh_m2" dependency:tree -Dverbose \
      -DoutputFile="$variant/dependency-tree.txt"
  done
  python3 - "$unsafe_consumer/dependency-tree.txt" "$parent_consumer/dependency-tree.txt" <<'PYCHECKPARENT'
from pathlib import Path
import sys
sys.path.insert(0, str(Path("scripts/lib").resolve()))
from fork_release import verify_consumer_tomcat, verify_keycloak_http_components

unsafe, supported = [Path(p).read_text() for p in sys.argv[1:]]
# The deliberately downgraded parent must resolve the wrong Tomcat version
# regardless of the Tomcat version managed by the current Boot release.
verify_keycloak_http_components(unsafe)
try:
    verify_consumer_tomcat(unsafe, "4")
except ValueError as error:
    if "unexpected Boot 4 Tomcat dependency:" not in str(error) or "11.0.26" not in str(error):
        raise SystemExit(f"negative control failed for the wrong reason: {error}") from error
else:
    raise SystemExit("negative control did not detect the explicit parent Tomcat downgrade")
verify_keycloak_http_components(supported)
verify_consumer_tomcat(supported, "4")
print("PASS: public application parent preserves HTTP and Tomcat pins; explicit parent Tomcat downgrade detected")
PYCHECKPARENT
  cp -R "$consumer_dir/src" "$parent_consumer/src"
  ./mvnw -B -ntp --settings "$consumer_settings" -f "$parent_consumer/pom.xml" \
    -Dmaven.repo.local="$fresh_m2" test
  mkdir -p build/reports/publication-consumer-4-parent
  cp "$parent_consumer"/target/surefire-reports/TEST-*.xml build/reports/publication-consumer-4-parent/
  cp "$parent_consumer/dependency-tree.txt" build/reports/publication-consumer-4-parent/
fi

# Resolve the minimal starter separately so optional web/JPA/Actuator/Spin APIs
# cannot hide missing-class or JDBC autoconfiguration failures.
core_consumer_dir="$audit_root/core-consumer-$boot_major"
mkdir -p "$core_consumer_dir/src/test/java/org/unibpm/verification"
cp spring-boot-4-starter/starter-webapp/src/test/java/org/unibpm/verification/CoreRuntimeSmokeTest.java \
  "$core_consumer_dir/src/test/java/org/unibpm/verification/"
python3 - "$consumer_pom" "$core_consumer_dir/pom.xml" "$boot_major" <<'PYCORE'
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ns = "http://maven.apache.org/POM/4.0.0"
ET.register_namespace("", ns)
q = lambda name: "{" + ns + "}" + name
root = ET.parse(sys.argv[1]).getroot()
root.find(q("artifactId")).text += "-core"
dependencies = root.find(q("dependencies"))
dependencies.clear()
major = sys.argv[3]
entries = [("org.camunda.bpm.springboot", "camunda-bpm-spring-boot-starter" + ("-4" if major == "4" else ""), None),
           ("com.h2database", "h2", "test"), ("junit", "junit", "test")]
# Boot 3's existing contract leaves JDBC starter selection to the application.
if major == "3":
    entries.append(("org.springframework.boot", "spring-boot-starter-jdbc", None))
for group, artifact, scope in entries:
    dep = ET.SubElement(dependencies, q("dependency"))
    ET.SubElement(dep, q("groupId")).text = group
    ET.SubElement(dep, q("artifactId")).text = artifact
    if scope:
        ET.SubElement(dep, q("scope")).text = scope
ET.indent(root, space="  ")
ET.ElementTree(root).write(sys.argv[2], encoding="utf-8", xml_declaration=True)
PYCORE
./mvnw --batch-mode --no-transfer-progress --settings "$consumer_settings" \
  -f "$core_consumer_dir/pom.xml" -Dmaven.repo.local="$fresh_m2" \
  test -Dverification.core.only=true
cp "$core_consumer_dir"/target/surefire-reports/TEST-*.xml "build/reports/publication-consumer-$boot_major/"

done

if [[ "${UNIBPM_GENERATE_SBOM:-false}" == "true" ]]; then
  python3 scripts/ci/merge_release_sboms.py \
    build/reports/unibpm-release-sbom-boot3.cdx.json \
    build/reports/unibpm-release-sbom-boot4.cdx.json \
    "$staging_repo/org/camunda/bpm/camunda-mybatis/$fork_version/camunda-mybatis-$fork_version.jar" \
    build/reports/unibpm-release-sbom.cdx.json
  python3 scripts/ci/verify_release_sbom.py build/reports/unibpm-release-sbom.cdx.json
fi

cat > build/reports/publication-consumer-smoke.txt <<'EOF'
UniBPM publication consumer smoke test
Result: SUCCESS
Fork version: 7.25.1
Staged publication coordinates: 47
Fresh Maven dependency cache: YES
dependency:tree: SUCCESS
dependency:go-offline: SUCCESS
test: SUCCESS
Webjar resolved: YES
Jakarta Webapp classes classifier resolved: YES
Jakarta REST resolved: YES
Boot 3 / Spring 6 and Boot 4 / Spring 7 verified separately: YES
Tomcat versions: Boot 3 = 10.1.55; Boot 4 = 11.0.29
Engine, Spin JSON, rollback, REQUIRES_NEW, jobs, REST, health and Webapp login: SUCCESS
Core starter without web, JPA, Actuator or Spin: SUCCESS
Keycloak Spring 7 JAR: HTTP/startup tests, URI retry, form encoding and property binding: SUCCESS
Boot 4 dependency management: public platform BOM only; no injected overrides
Boot 4 parent inheritance: public application parent tested; explicit parent Tomcat downgrade rejected
Spin JSON resolved: YES
Excluded fork modules resolved: NO
Fork-owned 7.24.0 runtime artifacts resolved: NO
External publication performed: NO
EOF

echo "PASS: isolated publication consumer smoke test completed"
