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
done < <(
  {
    git diff --name-only --diff-filter=ACMR "$baseline_ref" -- '*.java'
    git ls-files --others --exclude-standard -- '*.java'
  } | sort -u
)

mkdir -p build/reports
report="build/reports/checkstyle.txt"
if [[ "${#java_files[@]}" -eq 0 ]]; then
  printf '%s\n' "PASS: no Java source differs from $baseline_ref; Checkstyle input is empty" | tee "$report"
  exit 0
fi

# A standalone Checkstyle project checks the exact source paths, including tests.
# The plugin does not expose includeTestSourceDirectory as a -D user property.
checkstyle_dir="$(mktemp -d "${TMPDIR:-/tmp}/unibpm-checkstyle.XXXXXX")"
trap 'rm -rf "$checkstyle_dir"' EXIT
python3 - "$checkstyle_dir/pom.xml" "$repo_root" "${java_files[@]}" <<'PYCONFIG'
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ns = "http://maven.apache.org/POM/4.0.0"
ET.register_namespace("", ns)
def add(parent, name, value=None):
    child = ET.SubElement(parent, "{" + ns + "}" + name)
    child.text = value
    return child

root = ET.Element("{" + ns + "}project")
for name, value in [("modelVersion", "4.0.0"), ("groupId", "org.unibpm.verification"),
                    ("artifactId", "fork-java-style"), ("version", "1")]:
    add(root, name, value)
plugin = add(add(add(root, "build"), "plugins"), "plugin")
add(plugin, "groupId", "org.apache.maven.plugins")
add(plugin, "artifactId", "maven-checkstyle-plugin")
add(plugin, "version", "3.5.0")
config = add(plugin, "configuration")
add(add(config, "sourceDirectories"), "sourceDirectory", sys.argv[2])
add(config, "includes", ",".join(sys.argv[3:]))
add(config, "includeResources", "false")
add(config, "includeTestResources", "false")
add(config, "configLocation", "google_checks.xml")
add(config, "encoding", "UTF-8")
add(config, "suppressionsLocation", str(Path(sys.argv[2]) / "ci/checkstyle-suppressions.xml"))
add(config, "suppressionsFileExpression", "org.checkstyle.google.suppressionfilter.config")
add(config, "consoleOutput", "true")
add(config, "failOnViolation", "true")
add(config, "violationSeverity", "warning")
ET.indent(root, space="  ")
ET.ElementTree(root).write(sys.argv[1], encoding="utf-8", xml_declaration=True)
PYCONFIG

./mvnw --batch-mode --no-transfer-progress \
  -f "$checkstyle_dir/pom.xml" \
  org.apache.maven.plugins:maven-checkstyle-plugin:3.5.0:check \
  2>&1 | tee "$report"

echo "PASS: pinned Checkstyle validated ${#java_files[@]} fork-changed Java source files, including tests" | tee -a "$report"
