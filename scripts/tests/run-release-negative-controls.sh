#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
audit_root="$(mktemp -d "${TMPDIR:-/tmp}/unibpm-negative-controls.XXXXXX")"
audit_worktree="$audit_root/worktree"

cleanup() {
  git -C "$repo_root" worktree remove --force "$audit_worktree" >/dev/null 2>&1 || true
  if [[ "$audit_root" == *"/unibpm-negative-controls."* ]]; then
    rm -rf "$audit_root"
  fi
}
trap cleanup EXIT

git -C "$repo_root" worktree add --detach "$audit_worktree" HEAD >/dev/null

replace_once() {
  local relative_path="$1" old="$2" new="$3"
  python3 - "$audit_worktree/$relative_path" "$old" "$new" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
old, new = sys.argv[2:]
text = path.read_text(encoding="utf-8")
if text.count(old) != 1:
    raise SystemExit(f"expected exactly one occurrence in {path}: {old!r}")
path.write_text(text.replace(old, new), encoding="utf-8")
PY
}

remove_matching_line() {
  local relative_path="$1" marker="$2"
  python3 - "$audit_worktree/$relative_path" "$marker" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
marker = sys.argv[2]
lines = path.read_text(encoding="utf-8").splitlines()
kept = [line for line in lines if marker not in line]
if len(lines) - len(kept) != 1:
    raise SystemExit(f"expected exactly one matching line in {path}: {marker!r}")
path.write_text("\n".join(kept) + "\n", encoding="utf-8")
PY
}

expect_failure() {
  local label="$1" expected="$2"
  shift 2
  local output status
  set +e
  output="$(cd "$audit_worktree" && "$@" 2>&1)"
  status="$?"
  set -e
  if [[ "$status" -eq 0 ]]; then
    echo "ERROR: negative control unexpectedly passed: $label" >&2
    exit 1
  fi
  if [[ "$output" != *"$expected"* ]]; then
    echo "ERROR: negative control failed for the wrong reason: $label" >&2
    printf '%s\n' "$output" >&2
    exit 1
  fi
  echo "PASS: $label -> FAIL as required"
}

restore_path() {
  git -C "$audit_worktree" restore --source=HEAD --worktree -- "$1"
}

database_path="spring-boot-4-starter/starter/src/test/resources/db/sql/insert-history-data.sql"
replace_once "$database_path" "values ('historyLevel', '3', 1);" "values ('historyLevel', '4', 1);"
expect_failure "database resource mutation" "modified governed database resources" ./scripts/compatibility/verify-database-resources.sh
restore_path "$database_path"

database_xml_path="engine/src/main/resources/org/camunda/bpm/engine/impl/mapping/entity/Attachment.xml"
replace_once "$database_xml_path" '${prefix}ACT_HI_ATTACHMENT (ID_' '${prefix}ACT_HI_ATTACHMENT_AUDIT (ID_'
expect_failure "ACT table XML mapping mutation" "modified governed database resources" ./scripts/compatibility/verify-database-resources.sh
restore_path "$database_xml_path"

java_path="model-api/bpmn-model/src/main/java/org/camunda/bpm/model/bpmn/Bpmn.java"
replace_once "$java_path" "package org.camunda.bpm.model.bpmn;" "package org.camunda.bpm.model.bpmn.auditcontrol;"
expect_failure "Java package mutation" "Java package declarations changed" ./scripts/compatibility/verify-java-packages.sh
restore_path "$java_path"

xml_path="model-api/bpmn-model/src/main/java/org/camunda/bpm/model/bpmn/impl/BpmnModelConstants.java"
replace_once "$xml_path" "http://www.omg.org/spec/BPMN/20100524/MODEL" "http://audit.invalid/spec/BPMN/20100524/MODEL"
expect_failure "BPMN namespace mutation" "BPMN/DMN XML namespace constants changed" ./scripts/compatibility/verify-xml-namespaces.sh
restore_path "$xml_path"

literal_rest_path="engine-rest/engine-rest/src/main/java/org/camunda/bpm/engine/rest/DeploymentRestService.java"
replace_once "$literal_rest_path" '@Path("/create")' '@Path("/audit-control-create")'
expect_failure "literal REST path mutation" "public REST contract changed" ./scripts/compatibility/verify-rest-contract.sh
restore_path "$literal_rest_path"

constant_rest_path="engine-rest/engine-rest/src/main/java/org/camunda/bpm/engine/rest/history/HistoryRestService.java"
replace_once "$constant_rest_path" 'String PATH = "/history";' 'String PATH = "/audit-control-history";'
expect_failure "constant-backed REST path mutation" "public REST contract changed" ./scripts/compatibility/verify-rest-contract.sh
restore_path "$constant_rest_path"

third_party_path="parent/pom.xml"
replace_once "$third_party_path" "<version.slf4j>1.7.26</version.slf4j>" "<version.slf4j>1.7.27</version.slf4j>"
expect_failure "third-party version mutation" "third-party version changes detected" ./scripts/compatibility/verify-third-party-dependencies.sh
restore_path "$third_party_path"

module_pom="model-api/bpmn-model/pom.xml"
rm "$audit_worktree/$module_pom"
expect_failure "module POM deletion" "baseline POM removed" ./scripts/compatibility/verify-no-module-removal.sh
restore_path "$module_pom"

allowlist_path="ci/maven-publication-allowlist.txt"
remove_matching_line "$allowlist_path" "|unibpm-engine-webapp-webjar|"
expect_failure "publication allowlist missing Webjar" "requires non-allowlisted fork dependency" ./scripts/verify-publication-manifest.sh
restore_path "$allowlist_path"

if [[ -n "$(git -C "$audit_worktree" status --short)" ]]; then
  echo "ERROR: negative-control worktree was not restored" >&2
  git -C "$audit_worktree" status --short >&2
  exit 1
fi

echo "PASS: all release negative controls failed closed and all mutations were discarded"
