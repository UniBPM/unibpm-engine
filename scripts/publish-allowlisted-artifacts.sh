#!/usr/bin/env bash
# Prepared for a future protected release pipeline. Task 8037 must not execute this script.
set -euo pipefail
set +x

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

fork_version="7.24.0-unibpm.1"
release_tag="${CI_COMMIT_TAG:-}"
protected_ref="${CI_COMMIT_REF_PROTECTED:-false}"
repository_url="${MAVEN_REPOSITORY_URL:-}"
repository_id="${MAVEN_REPOSITORY_ID:-}"
settings_file="${MAVEN_SETTINGS_FILE:-}"
allowlist="ci/maven-publication-allowlist.txt"
checksum_report="build/reports/publication-checksums.sha256"

if [[ "$protected_ref" != "true" ]]; then
  echo "ERROR: publication is allowed only from a protected GitLab ref" >&2
  exit 1
fi
if [[ "$release_tag" != "$fork_version" && "$release_tag" != "v$fork_version" ]]; then
  echo "ERROR: CI_COMMIT_TAG must be $fork_version or v$fork_version" >&2
  exit 1
fi
if [[ "$(git describe --tags --exact-match HEAD 2>/dev/null || true)" != "$release_tag" ]]; then
  echo "ERROR: the checked-out commit is not the exact protected release tag" >&2
  exit 1
fi
if [[ -z "$repository_url" || -z "$repository_id" || -z "$settings_file" ]]; then
  echo "ERROR: MAVEN_REPOSITORY_URL, MAVEN_REPOSITORY_ID, and MAVEN_SETTINGS_FILE are required" >&2
  exit 1
fi
if [[ ! -f "$settings_file" ]]; then
  echo "ERROR: configured Maven settings file does not exist" >&2
  exit 1
fi

./scripts/verify-fork-version.sh
./scripts/verify-third-party-versions.sh
./scripts/verify-bom-scope.sh
./scripts/verify-publication-manifest.sh

maven=(./mvnw --settings "$settings_file" --batch-mode --no-transfer-progress)
remote_repository="${repository_id}::default::${repository_url}"
isolated_repo="$(mktemp -d "${TMPDIR:-/tmp}/unibpm-publication-check.XXXXXX")"
trap 'rm -rf "$isolated_repo"' EXIT

allowlist_row() {
  local key="$1"
  awk -F'|' -v key="$key" '
    !/^#/ && $1 != "kind" {
      candidate=$3 ":" $4 ":" $6 ":" $7
      if (candidate == key) { print; found=1 }
    }
    END { if (!found) exit 1 }
  ' "$allowlist"
}

artifact_spec() {
  local group_id="$1" artifact_id="$2" packaging="$3" classifier="$4"
  if [[ "$classifier" == "-" ]]; then
    printf '%s:%s:%s:%s' "$group_id" "$artifact_id" "$fork_version" "$packaging"
  else
    printf '%s:%s:%s:%s:%s' "$group_id" "$artifact_id" "$fork_version" "$packaging" "$classifier"
  fi
}

preflight_absent() {
  local row="$1"
  local kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  local spec
  spec="$(artifact_spec "$group_id" "$artifact_id" "$packaging" "$classifier")"
  if "${maven[@]}" -Dmaven.repo.local="$isolated_repo/preflight" dependency:get \
      -Dartifact="$spec" -DremoteRepositories="$remote_repository" -Dtransitive=false \
      >/dev/null 2>&1; then
    echo "ERROR: target version already exists for $spec" >&2
    exit 1
  fi
}

publish_row() {
  local row="$1"
  local kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  local pom_file
  if [[ "$module_path" == "." ]]; then
    pom_file="pom.xml"
  else
    pom_file="$module_path/pom.xml"
  fi
  if [[ ! -f "$expected_output" ]]; then
    echo "ERROR: expected allowlisted output is missing: $expected_output" >&2
    exit 1
  fi
  local deploy_args=(
    deploy:deploy-file
    -DrepositoryId="$repository_id"
    -Durl="$repository_url"
    -Dfile="$expected_output"
    -DpomFile="$pom_file"
    -DgeneratePom=false
  )
  if [[ "$packaging" != "pom" ]]; then
    deploy_args+=(-Dpackaging="$packaging")
  fi
  if [[ "$classifier" != "-" ]]; then
    deploy_args+=(-Dclassifier="$classifier")
  fi
  "${maven[@]}" "${deploy_args[@]}"
}

verify_remote() {
  local row="$1"
  local kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  local spec
  spec="$(artifact_spec "$group_id" "$artifact_id" "$packaging" "$classifier")"
  "${maven[@]}" -U -Dmaven.repo.local="$isolated_repo/verify" dependency:get \
    -Dartifact="$spec" -DremoteRepositories="$remote_repository" -Dtransitive=false
}

# Exact dependency order: parents first, runtime foundations before consumers, supported BOM last.
publication_order=(
  'org.camunda.bpm:camunda-root:pom:-'
  'org.camunda.bpm:camunda-parent:pom:-'
  'org.camunda.bpm:camunda-database-settings:pom:-'
  'org.camunda.bpm.model:camunda-model-apis:pom:-'
  'org.camunda.commons:camunda-commons-root:pom:-'
  'org.camunda.bpm.dmn:camunda-engine-dmn-root:pom:-'
  'org.camunda.bpm:camunda-engine-plugins:pom:-'
  'org.camunda.bpm:camunda-engine-rest-root:pom:-'
  'org.camunda.spin:camunda-spin-root:pom:-'
  'org.camunda.bpm.springboot.project:camunda-bpm-spring-boot-starter-root:pom:-'
  'org.camunda.bpm.webapp:camunda-webapp-root:pom:-'
  'org.camunda.bpm:camunda-bom-root:pom:-'
  'org.camunda.bpm.model:camunda-xml-model:jar:-'
  'org.camunda.commons:camunda-commons-logging:jar:-'
  'org.camunda.commons:camunda-commons-utils:jar:-'
  'org.camunda.commons:camunda-commons-typed-values:jar:-'
  'org.camunda.bpm.model:camunda-bpmn-model:jar:-'
  'org.camunda.bpm.model:camunda-cmmn-model:jar:-'
  'org.camunda.bpm.model:camunda-dmn-model:jar:-'
  'org.camunda.bpm.juel:camunda-juel:jar:-'
  'org.camunda.bpm.dmn:camunda-engine-feel-api:jar:-'
  'org.camunda.bpm.dmn:camunda-engine-feel-juel:jar:-'
  'org.camunda.bpm.dmn:camunda-engine-feel-scala:jar:-'
  'org.camunda.bpm.dmn:camunda-engine-dmn:jar:-'
  'org.camunda.bpm:camunda-engine:jar:-'
  'org.camunda.bpm:camunda-engine-spring-6:jar:-'
  'org.camunda.bpm:camunda-engine-rest-core-jakarta:jar:-'
  'org.camunda.spin:camunda-spin-core:jar:-'
  'org.camunda.spin:camunda-spin-dataformat-json-jackson:jar:-'
  'org.camunda.bpm:camunda-engine-plugin-spin:jar:-'
  'org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes'
  'org.camunda.bpm.webapp:camunda-webapp-webjar:jar:-'
  'org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter:jar:-'
  'org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-rest:jar:-'
  'org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-webapp-core:jar:-'
  'org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-webapp:jar:-'
  'org.camunda.bpm:camunda-bom:pom:-'
)

if [[ "${#publication_order[@]}" -ne 37 ]]; then
  echo "ERROR: publication order must contain exactly 37 entries" >&2
  exit 1
fi

rows=()
for key in "${publication_order[@]}"; do
  rows+=("$(allowlist_row "$key")")
done

for row in "${rows[@]}"; do
  preflight_absent "$row"
done

: > "$checksum_report"
for row in "${rows[@]}"; do
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$expected_output" >> "$checksum_report"
  else
    shasum -a 256 "$expected_output" >> "$checksum_report"
  fi
  publish_row "$row"
done

for row in "${rows[@]}"; do
  verify_remote "$row"
done

echo "Published and verified exactly 37 allowlisted Maven artifacts for $fork_version"
