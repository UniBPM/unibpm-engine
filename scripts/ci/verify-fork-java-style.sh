#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

baseline_ref="upstream/7.24"
if ! git cat-file -e "$baseline_ref^{commit}" 2>/dev/null; then
  echo "ERROR: immutable Checkstyle baseline is unavailable: $baseline_ref" >&2
  exit 1
fi

tracked_java="$(git diff --name-only --diff-filter=ACMR "$baseline_ref" -- '*.java')"
untracked_java="$(git ls-files --others --exclude-standard -- '*.java')"
changed_java="$(printf '%s\n%s\n' "$tracked_java" "$untracked_java" | sort -u)"
java_files=()
while IFS= read -r path; do
  [[ -n "$path" ]] && java_files+=("$path")
done <<< "$changed_java"

mkdir -p build/reports
report="build/reports/checkstyle.txt"
if [[ "${#java_files[@]}" -eq 0 ]]; then
  printf '%s\n' "PASS: no Java source differs from $baseline_ref; Checkstyle input is empty" | tee "$report"
  exit 0
fi

# A temporary Maven project checks fork-changed paths, including test sources.
# Existing upstream findings are matched to their original source lines.
checkstyle_dir="$(mktemp -d "${TMPDIR:-/tmp}/unibpm-checkstyle.XXXXXX")"
trap 'rm -rf "$checkstyle_dir"' EXIT
python3 - "$checkstyle_dir" "$repo_root" "$baseline_ref" "${java_files[@]}" <<'PYCONFIG'
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

work, source = (Path(argument).resolve() for argument in sys.argv[1:3])
ref, *files = sys.argv[3:]
sys.path.insert(0, str(source / "scripts/lib"))
from fork_release import original_java_path

baseline = work / "upstream"
upstream_paths = set(subprocess.check_output(
    ["git", "ls-tree", "-r", "--name-only", ref], text=True
).splitlines())
baseline_files = []
for path in files:
    original = path if path in upstream_paths else original_java_path(path)
    if original not in upstream_paths:
        continue
    baseline_files.append(path)
    target = baseline / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(subprocess.check_output(["git", "show", f"{ref}:{original}"]))

ns = "http://maven.apache.org/POM/4.0.0"
ET.register_namespace("", ns)

def add(parent, name, value=None):
    child = ET.SubElement(parent, f"{{{ns}}}{name}")
    child.text = value
    return child

for name, directory, paths in (("current", source, files), ("upstream", baseline, baseline_files)):
    if not paths:
        continue
    root = ET.Element(f"{{{ns}}}project")
    for tag, value in (("modelVersion", "4.0.0"), ("groupId", "org.unibpm.verification"),
                       ("artifactId", f"fork-java-style-{name}"), ("version", "1")):
        add(root, tag, value)
    plugin = add(add(add(root, "build"), "plugins"), "plugin")
    add(plugin, "groupId", "org.apache.maven.plugins")
    add(plugin, "artifactId", "maven-checkstyle-plugin")
    add(plugin, "version", "3.5.0")
    config = add(plugin, "configuration")
    add(add(config, "sourceDirectories"), "sourceDirectory", str(directory))
    add(config, "includes", ",".join(paths))
    add(config, "includeResources", "false")
    add(config, "includeTestResources", "false")
    add(config, "configLocation", "google_checks.xml")
    add(config, "encoding", "UTF-8")
    add(config, "suppressionsLocation", str(source / "ci/checkstyle-suppressions.xml"))
    add(config, "suppressionsFileExpression", "org.checkstyle.google.suppressionfilter.config")
    add(config, "outputFile", str(work / f"{name}-violations.xml"))
    add(config, "consoleOutput", "false")
    add(config, "failsOnError", "false")
    add(config, "failOnViolation", "false")
    add(config, "violationSeverity", "warning")
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(work / f"{name}-pom.xml", encoding="utf-8")
PYCONFIG

for snapshot in upstream current; do
  if [[ -f "$checkstyle_dir/$snapshot-pom.xml" ]]; then
    checkstyle_log="$checkstyle_dir/$snapshot.log"
    if ! ./mvnw --batch-mode --no-transfer-progress \
        -f "$checkstyle_dir/$snapshot-pom.xml" \
        org.apache.maven.plugins:maven-checkstyle-plugin:3.5.0:check \
        > "$checkstyle_log" 2>&1; then
      tail -40 "$checkstyle_log" | tee "$report"
      exit 1
    fi
  fi
done

python3 - "$checkstyle_dir" "$repo_root" "${java_files[@]}" <<'PYCHECK' | tee "$report"
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

work, source = (Path(argument).resolve() for argument in sys.argv[1:3])
baseline = work / "upstream"
current_paths = {Path(path) for path in sys.argv[3:]}
baseline_paths = {path for path in current_paths if (baseline / path).is_file()}

def violations(name, root, expected_paths):
    document = ET.parse(work / f"{name}-violations.xml").getroot()
    if document.find(".//exception") is not None:
        sys.exit(f"ERROR: Checkstyle could not process the {name} Java sources")
    files = document.findall("file")
    paths = [Path(file.attrib["name"]).resolve().relative_to(root) for file in files]
    if document.tag != "checkstyle" or len(paths) != len(expected_paths) or set(paths) != expected_paths:
        sys.exit(f"ERROR: Checkstyle {name} report does not cover the requested Java files")
    for path, file in zip(paths, files):
        for error in file.findall("error"):
            if error.attrib["severity"] in {"warning", "error"}:
                yield path, int(error.attrib["line"]), error.get("column", "0"), error.attrib["source"], error.attrib["message"]

baseline_violations = Counter(
    entry[:4] for entry in violations("upstream", baseline, baseline_paths)
) if baseline_paths else Counter()
line_maps = {}
failed = False
for path, line, column, check, message in violations("current", source, current_paths):
    if path not in line_maps:
        mapping = {}
        old_file = baseline / path
        if old_file.is_file():
            before = old_file.read_text(encoding="utf-8").splitlines()
            after = (source / path).read_text(encoding="utf-8").splitlines()
            mapping[0] = 0
            for old, new, size in SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks():
                mapping.update((new + offset + 1, old + offset + 1) for offset in range(size))
        line_maps[path] = mapping
    previous = (path, line_maps[path].get(line), column, check)
    if baseline_violations[previous]:
        baseline_violations[previous] -= 1
    else:
        failed = True
        print(f"{path}:{line}:{column}: {message} ({check.rsplit('.', 1)[-1]})")
if failed:
    sys.exit(1)
print(f"PASS: pinned Checkstyle verified fork changes across {len(current_paths)} Java sources")
PYCHECK
