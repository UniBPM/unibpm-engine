#!/usr/bin/env bash
# Prepared for a future manual protected-development pipeline. This change must not execute it.
set -euo pipefail
set +x

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

fork_version="7.25.3"
release_branch="${CI_COMMIT_BRANCH:-}"
release_tag="${CI_COMMIT_TAG:-}"
protected_ref="${CI_COMMIT_REF_PROTECTED:-false}"
ci_commit_sha="${CI_COMMIT_SHA:-}"
ci_pipeline_id="${CI_PIPELINE_ID:-}"
ci_pipeline_url="${CI_PIPELINE_URL:-}"
ci_api_v4_url="${CI_API_V4_URL:-}"
ci_project_id="${CI_PROJECT_ID:-}"
ci_project_path="${CI_PROJECT_PATH:-}"
ci_job_token="${CI_JOB_TOKEN:-}"
repository_id="unibpm-gitlab-maven"
repository_url=""
settings_file=""
gitlab_url="${GITLAB_URL:-}"
gitlab_namespace="${GITLAB_NAMESPACE:-}"
gitlab_api_token="${GITLAB_API_TOKEN:-}"
allowlist="ci/maven-publication-allowlist.txt"
checksum_report="build/reports/publication-checksums.sha256"
progress_report="build/reports/publication-progress.tsv"
progress_header=$'timestamp_utc\tevent\tcoordinate\tstate\tdetail'

cleanup() {
  if [[ -n "${settings_file:-}" && -f "$settings_file" ]]; then
    rm -f -- "$settings_file"
  fi
}
trap cleanup EXIT

if [[ "$release_branch" != "development" ]]; then
  echo "ERROR: publication is allowed only from the development branch" >&2
  exit 1
fi
if [[ -n "$release_tag" ]]; then
  echo "ERROR: publication must not run in a tag pipeline" >&2
  exit 1
fi
if [[ "$protected_ref" != "true" ]]; then
  echo "ERROR: the development branch must be a protected GitLab ref" >&2
  exit 1
fi
if [[ ! "$ci_commit_sha" =~ ^[0-9a-f]{40}$ ]]; then
  echo "ERROR: CI_COMMIT_SHA must be a complete lowercase Git commit SHA" >&2
  exit 1
fi
if ! checked_out_sha="$(git rev-parse HEAD 2>/dev/null)" || [[ "$checked_out_sha" != "$ci_commit_sha" ]]; then
  echo "ERROR: CI_COMMIT_SHA does not identify the checked-out publication commit" >&2
  exit 1
fi
if [[ ! "$ci_pipeline_id" =~ ^[0-9]+$ ]]; then
  echo "ERROR: CI_PIPELINE_ID must be numeric" >&2
  exit 1
fi
if [[ -z "$ci_api_v4_url" ]]; then
  echo "ERROR: CI_API_V4_URL is required for the GitLab Maven project endpoint" >&2
  exit 1
fi
if [[ ! "$ci_project_id" =~ ^[0-9]+$ || "$ci_project_id" != "14" ]]; then
  echo "ERROR: CI_PROJECT_ID must identify the approved reunico/unibpm-engine project (14)" >&2
  exit 1
fi
if [[ "$ci_project_path" != "reunico/unibpm-engine" ]]; then
  echo "ERROR: CI_PROJECT_PATH must be reunico/unibpm-engine" >&2
  exit 1
fi
if [[ -z "$ci_job_token" || "$ci_job_token" == *$'\r'* || "$ci_job_token" == *$'\n'* ]]; then
  echo "ERROR: CI_JOB_TOKEN must be a non-empty single-line GitLab job token" >&2
  exit 1
fi
if [[ -z "$gitlab_url" || -z "$gitlab_namespace" || -z "$gitlab_api_token" ]]; then
  echo "ERROR: GITLAB_URL, GITLAB_NAMESPACE, and GITLAB_API_TOKEN are required" >&2
  exit 1
fi
repository_url="${ci_api_v4_url%/}/projects/${ci_project_id}/packages/maven"
python3 - "$repository_url" "$gitlab_url" <<'PY'
import sys
from urllib.parse import urlsplit

repository = urlsplit(sys.argv[1])
gitlab = urlsplit(sys.argv[2])
for name, url in (("derived GitLab Maven repository URL", repository), ("GITLAB_URL", gitlab)):
    if url.scheme != "https" or not url.netloc or url.username is not None or url.password is not None:
        raise SystemExit(f"ERROR: {name} must be an absolute HTTPS URL without embedded credentials")
    if url.query or url.fragment:
        raise SystemExit(f"ERROR: {name} must not contain a query or fragment")
repository_origin = (repository.hostname.lower(), repository.port or 443)
gitlab_origin = (gitlab.hostname.lower(), gitlab.port or 443)
if repository_origin != gitlab_origin:
    raise SystemExit("ERROR: derived GitLab Maven repository URL and GITLAB_URL must use the same origin")
gitlab_base_path = gitlab.path.rstrip("/")
if gitlab_base_path and not repository.path.startswith(gitlab_base_path + "/"):
    raise SystemExit("ERROR: derived GitLab Maven repository URL must be below GITLAB_URL")
PY

./scripts/verify-build-toolchain.sh
python3 scripts/lib/fork_release.py verify-supported-static
./scripts/verify-fork-version.sh
./scripts/verify-third-party-versions.sh
./scripts/verify-bom-scope.sh
./scripts/verify-publication-manifest.sh
python3 scripts/ci/publication_input_bundle.py restore-for-publication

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

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

remote_state() {
  python3 scripts/lib/check_maven_repository.py \
    --base-url "$repository_url" \
    --relative-path "$1" \
    --expected-file "$2"
}

progress() {
  local event="$1" coordinate="$2" state="$3" detail="$4"
  printf '%s\t%s\t%s\t%s\t%s\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$event" "$coordinate" "$state" "$detail" \
    >> "$progress_report"
}

publish_row() {
  local row="$1"
  local kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  local pom_file="$module_path/pom.xml"
  [[ "$module_path" == "." ]] && pom_file="pom.xml"
  local deploy_args=(
    deploy:deploy-file
    -DrepositoryId="$repository_id"
    -Durl="$repository_url"
    -Dfile="$expected_output"
    -DpomFile="$pom_file"
    -DgeneratePom=false
  )
  [[ "$packaging" != "pom" ]] && deploy_args+=(-Dpackaging="$packaging")
  [[ "$classifier" != "-" ]] && deploy_args+=(-Dclassifier="$classifier")
  "${maven[@]}" "${deploy_args[@]}"
}

# Exact dependency order: parents first, runtime foundations before consumers, shared BOM, platform BOM and application parent last.
publication_order=(
  'com.unibpm.engine:unibpm-engine-root:pom:-'
  'com.unibpm.engine:unibpm-engine-parent:pom:-'
  'org.camunda.bpm:camunda-database-settings:pom:-'
  'org.camunda.bpm.model:camunda-model-apis:pom:-'
  'org.camunda.commons:camunda-commons-root:pom:-'
  'org.camunda.bpm.dmn:camunda-engine-dmn-root:pom:-'
  'org.camunda.bpm:camunda-engine-plugins:pom:-'
  'org.camunda.bpm:camunda-engine-rest-root:pom:-'
  'org.camunda.connect:camunda-connect-root:pom:-'
  'org.camunda.spin:camunda-spin-root:pom:-'
  'org.camunda.bpm.springboot.project:camunda-bpm-spring-boot-4-starter-root:pom:-'
  'org.camunda.bpm.webapp:camunda-webapp-root:pom:-'
  'com.unibpm.engine:unibpm-engine-bom-root:pom:-'
  'com.unibpm.engine.model:unibpm-engine-xml-model:jar:-'
  'com.unibpm.engine.commons:unibpm-engine-commons-logging:jar:-'
  'com.unibpm.engine.commons:unibpm-engine-commons-utils:jar:-'
  'com.unibpm.engine.commons:unibpm-engine-commons-typed-values:jar:-'
  'com.unibpm.engine.model:unibpm-engine-bpmn-model:jar:-'
  'com.unibpm.engine.model:unibpm-engine-cmmn-model:jar:-'
  'com.unibpm.engine.model:unibpm-engine-dmn-model:jar:-'
  'com.unibpm.engine.juel:unibpm-engine-juel:jar:-'
  'com.unibpm.engine.dmn:unibpm-engine-feel-api:jar:-'
  'com.unibpm.engine.dmn:unibpm-engine-feel-juel:jar:-'
  'com.unibpm.engine.dmn:unibpm-engine-feel-scala:jar:-'
  'com.unibpm.engine.dmn:unibpm-engine-dmn:jar:-'
  'com.unibpm.engine:unibpm-engine-mybatis:jar:-'
  'com.unibpm.engine:unibpm-engine:jar:-'
  'com.unibpm.engine:unibpm-engine-rest-core-jakarta:jar:-'
  'com.unibpm.engine.spin:unibpm-engine-spin-core:jar:-'
  'com.unibpm.engine.spin:unibpm-engine-spin-dataformat-json-jackson:jar:-'
  'com.unibpm.engine:unibpm-engine-plugin-spin:jar:-'
  'com.unibpm.engine.connect:unibpm-engine-connect-core:jar:-'
  'com.unibpm.engine.connect:unibpm-engine-connect-http-client:jar:-'
  'com.unibpm.engine.connect:unibpm-engine-connect-soap-http-client:jar:-'
  'com.unibpm.engine:unibpm-engine-plugin-connect:jar:-'
  'com.unibpm.engine.spin:unibpm-engine-spin-dataformat-xml-dom-jakarta:jar:-'
  'com.unibpm.engine.webapp:unibpm-engine-webapp-jakarta-classes:jar:classes'
  'com.unibpm.engine.webapp:unibpm-engine-webapp-webjar:jar:-'
  'com.unibpm.engine:unibpm-engine-spring-7:jar:-'
  'com.unibpm.engine.springboot:unibpm-engine-spring-boot-starter-4:jar:-'
  'com.unibpm.engine.springboot:unibpm-engine-spring-boot-starter-4-rest:jar:-'
  'com.unibpm.engine.springboot:unibpm-engine-spring-boot-starter-4-webapp-core:jar:-'
  'com.unibpm.engine.springboot:unibpm-engine-spring-boot-starter-4-webapp:jar:-'
  'com.unibpm.engine.extension:unibpm-engine-keycloak-spring-7:jar:-'
  'com.unibpm.engine:unibpm-engine-bom:pom:-'
  'com.unibpm.engine:unibpm-engine-bom-spring-boot-4:pom:-'
  'com.unibpm.engine:unibpm-engine-spring-boot-4-parent:pom:-'
)

if [[ "${#publication_order[@]}" -ne 47 ]]; then
  echo "ERROR: publication order must contain exactly 47 entries" >&2
  exit 1
fi

rows=()
for key in "${publication_order[@]}"; do
  rows+=("$(allowlist_row "$key")")
done

# Validate the exact inputs exercised by fork:fresh-consumer before accessing the registry.
for row in "${rows[@]}"; do
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  pom_file="$module_path/pom.xml"
  [[ "$module_path" == "." ]] && pom_file="pom.xml"
  if [[ "$version" != "$fork_version" || ! -f "$expected_output" || ! -f "$pom_file" ]]; then
    echo "ERROR: allowlisted publication input is missing or has the wrong version: $group_id:$artifact_id" >&2
    exit 1
  fi
  if [[ "$packaging" != "jar" && "$packaging" != "pom" ]]; then
    echo "ERROR: unsupported publication packaging for $group_id:$artifact_id: $packaging" >&2
    exit 1
  fi
  if [[ "$expected_output" == *.war ]]; then
    echo "ERROR: a WAR entered the publication allowlist: $group_id:$artifact_id" >&2
    exit 1
  fi
done

mkdir -p build/reports
: > "$checksum_report"
for row in "${rows[@]}"; do
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  pom_file="$module_path/pom.xml"
  [[ "$module_path" == "." ]] && pom_file="pom.xml"
  group_path="${group_id//./\/}"
  base_path="$group_path/$artifact_id/$version/$artifact_id-$version"
  suffix=""
  [[ "$classifier" != "-" ]] && suffix="-$classifier"
  primary_relative="$base_path$suffix.$packaging"
  pom_relative="$base_path.pom"
  printf '%s  %s\n' "$(sha256_file "$expected_output")" "$primary_relative" >> "$checksum_report"
  if [[ "$primary_relative" != "$pom_relative" ]]; then
    printf '%s  %s\n' "$(sha256_file "$pom_file")" "$pom_relative" >> "$checksum_report"
  fi
done

if [[ ! -e "$progress_report" ]]; then
  printf '%s\n' "$progress_header" >> "$progress_report"
elif [[ "$(head -n 1 "$progress_report")" != "$progress_header" ]]; then
  echo "ERROR: existing publication progress report has an unexpected format" >&2
  exit 1
fi
progress "RUN_STARTED" "-" "LOCAL_VALIDATED" "47 coordinates restored, checksummed, and consumer-tested in this pipeline"

# Preflight every primary file and POM before uploading any coordinate.
states=()
for row in "${rows[@]}"; do
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  pom_file="$module_path/pom.xml"
  [[ "$module_path" == "." ]] && pom_file="pom.xml"
  coordinate="$group_id:$artifact_id:$packaging:$classifier:$version"
  group_path="${group_id//./\/}"
  base_path="$group_path/$artifact_id/$version/$artifact_id-$version"
  suffix=""
  [[ "$classifier" != "-" ]] && suffix="-$classifier"
  primary_relative="$base_path$suffix.$packaging"
  pom_relative="$base_path.pom"
  primary_state="$(remote_state "$primary_relative" "$expected_output")"
  if [[ "$primary_relative" == "$pom_relative" ]]; then
    pom_state="$primary_state"
  else
    pom_state="$(remote_state "$pom_relative" "$pom_file")"
  fi
  if [[ "$primary_state" == "ABSENT" && "$pom_state" == "ABSENT" ]]; then
    states+=("ABSENT")
    progress "PREFLIGHT" "$coordinate" "ABSENT" "primary and POM are confirmed absent"
  elif [[ "$primary_state" == "IDENTICAL" && "$pom_state" == "IDENTICAL" ]]; then
    states+=("IDENTICAL")
    progress "PREFLIGHT" "$coordinate" "IDENTICAL" "primary and POM match expected SHA-256"
  else
    progress "PREFLIGHT" "$coordinate" "PARTIAL" "primary=$primary_state POM=$pom_state"
    echo "ERROR: partial remote coordinate requires manual recovery: $coordinate" >&2
    exit 1
  fi
done

# The authenticated file preflight is defence-in-depth, but it cannot close the
# preflight-to-upload race. Positively verify GitLab's server-side duplicate
# rejection immediately before the first upload or safe-resume decision.
policy_args=(--target-version "$fork_version")
for row in "${rows[@]}"; do
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  gitlab_package_name="${group_id//./\/}/$artifact_id"
  policy_args+=(--package-name "$gitlab_package_name")
done
policy_result="$(
  GITLAB_URL="$gitlab_url" \
  GITLAB_NAMESPACE="$gitlab_namespace" \
  GITLAB_API_TOKEN="$gitlab_api_token" \
    python3 scripts/lib/check_gitlab_maven_policy.py "${policy_args[@]}"
)"
case "$policy_result" in
  "Maven immutability policy: SAFE_TARGETED_IMMUTABLE")
    policy_mode="SAFE_TARGETED_IMMUTABLE"
    ;;
  *)
    echo "ERROR: Maven policy checker returned an unknown success state" >&2
    exit 1
    ;;
esac
printf '%s\n' "$policy_result"
progress "POLICY_VERIFIED" "-" "$policy_mode" "GitLab server rejects duplicates for all 47 release packages"

# Create credentials only after every local and server-side release gate has
# passed. The file references GitLab's ephemeral CI_JOB_TOKEN environment
# variable and is deleted on every exit; it never contains the token value.
settings_file="$(mktemp "${TMPDIR:-/tmp}/unibpm-maven-settings.XXXXXX.xml")"
./scripts/ci/generate-maven-job-token-settings.sh "$settings_file" "$repository_id"
maven=(./mvnw --settings "$settings_file" --batch-mode --no-transfer-progress)

index=0
for row in "${rows[@]}"; do
  IFS='|' read -r kind module_path group_id artifact_id version packaging classifier expected_output publication_reason consumer_path <<< "$row"
  pom_file="$module_path/pom.xml"
  [[ "$module_path" == "." ]] && pom_file="pom.xml"
  coordinate="$group_id:$artifact_id:$packaging:$classifier:$version"
  group_path="${group_id//./\/}"
  base_path="$group_path/$artifact_id/$version/$artifact_id-$version"
  suffix=""
  [[ "$classifier" != "-" ]] && suffix="-$classifier"
  primary_relative="$base_path$suffix.$packaging"
  pom_relative="$base_path.pom"

  if [[ "${states[$index]}" == "IDENTICAL" ]]; then
    progress "UPLOAD_SKIPPED" "$coordinate" "IDENTICAL" "safe resume; remote content already verified"
    index="$((index + 1))"
    continue
  fi

  progress "UPLOAD_STARTED" "$coordinate" "ABSENT" "deploy-file started"
  if ! publish_row "$row"; then
    progress "UPLOAD_FAILED" "$coordinate" "UNKNOWN" "rerun must preflight remote primary and POM"
    exit 1
  fi
  primary_state="$(remote_state "$primary_relative" "$expected_output")"
  if [[ "$primary_relative" == "$pom_relative" ]]; then
    pom_state="$primary_state"
  else
    pom_state="$(remote_state "$pom_relative" "$pom_file")"
  fi
  if [[ "$primary_state" != "IDENTICAL" || "$pom_state" != "IDENTICAL" ]]; then
    progress "UPLOAD_FAILED" "$coordinate" "UNVERIFIED" "post-upload content was not proven identical"
    echo "ERROR: uploaded coordinate could not be verified byte-for-byte: $coordinate" >&2
    exit 1
  fi
  progress "UPLOAD_VERIFIED" "$coordinate" "IDENTICAL" "primary and POM match expected SHA-256"
  index="$((index + 1))"
done

python3 scripts/ci/write_maven_publication_receipt.py \
  --manifest build/reports/publication-manifest.json \
  --repository-url "$repository_url" \
  --fork-version "$fork_version" \
  --git-commit-sha "$ci_commit_sha" \
  --git-ref "$release_branch" \
  --pipeline-id "$ci_pipeline_id" \
  --pipeline-url "$ci_pipeline_url" \
  --coordinate-count 47 \
  --json-output build/reports/maven-publication-receipt.json \
  --text-output build/reports/maven-publication-receipt.txt
progress "RUN_COMPLETED" "-" "SUCCESS" "all 47 coordinates are remotely identical and receipt is written"
echo "Published or safely resumed and verified exactly 47 allowlisted Maven coordinates for $fork_version"
