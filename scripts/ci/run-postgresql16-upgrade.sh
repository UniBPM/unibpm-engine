#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

if [[ "${PGHOST:-}" != "127.0.0.1" && ( "${CI:-}" != "true" || "${PGHOST:-}" != "postgres" ) ]]; then
  echo "ERROR: use a local test PostgreSQL server or the ephemeral GitLab service" >&2
  exit 1
fi
: "${PGPORT:?Set PGPORT to the PostgreSQL test server port}"
: "${PGUSER:?Set PGUSER for the PostgreSQL test server}"
: "${PGDATABASE:?Set PGDATABASE to the PostgreSQL maintenance database}"
if [[ ! "$PGPORT" =~ ^[0-9]{1,5}$ || ! "$PGDATABASE" =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ]]; then
  echo "ERROR: PGPORT must be a port number and PGDATABASE a literal test database name" >&2
  exit 1
fi
# Keep libpq and JDBC on the same host even if the caller uses a libpq service file.
unset PGHOSTADDR PGSERVICE
server_version="$(psql -X -A -t -v ON_ERROR_STOP=1 -c 'SHOW server_version_num')"
if [[ ! "$server_version" =~ ^16[0-9]{4}$ ]]; then
  echo "ERROR: the upgrade smoke test requires PostgreSQL 16" >&2
  exit 1
fi

./scripts/verify-build-toolchain.sh
maven=(./mvnw --batch-mode --no-transfer-progress "$@")
fixture="$repo_root/qa/test-db-instance-migration/unibpm-724-smoke"
work_dir="$(mktemp -d)"
source_db="unibpm_upgrade_$$_seed"
copy_db="unibpm_upgrade_$$_copy"
source_created=false
copy_created=false
cleanup() {
  if [[ "$copy_created" == true ]]; then
    dropdb --maintenance-db="$PGDATABASE" "$copy_db" || true
  fi
  if [[ "$source_created" == true ]]; then
    dropdb --maintenance-db="$PGDATABASE" "$source_db" || true
  fi
  rm -rf -- "$work_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

"${maven[@]}" -f "$fixture/seed-pom.xml" \
  org.apache.maven.plugins:maven-dependency-plugin:3.9.0:build-classpath \
  -DincludeScope=runtime -Dmdep.outputFile="$work_dir/camunda.classpath"

baseline_classpath="$(cat "$work_dir/camunda.classpath")"
legacy_jar="$work_dir/legacy-delegate.jar"
mkdir "$work_dir/classes"
javac --release 17 -proc:none -cp "$baseline_classpath" -d "$work_dir/classes" \
  "$fixture/LegacyUpgradeDelegate.java"
jar --create --file "$legacy_jar" -C "$work_dir/classes" .

createdb --maintenance-db="$PGDATABASE" --template=template0 "$source_db"
source_created=true
java --class-path "$baseline_classpath" "$fixture/MigrationSeed.java" \
  "jdbc:postgresql://$PGHOST:$PGPORT/$source_db" "$fixture" "$work_dir/seed.properties"

createdb --maintenance-db="$PGDATABASE" --template="$source_db" "$copy_db"
copy_created=true
pg_dump --schema-only --no-owner --no-privileges "$copy_db" \
  | grep -v -E '^\\(un)?restrict ' > "$work_dir/schema-before.sql"

"${maven[@]}" -pl :unibpm-engine-spring-boot-starter-4-webapp -am verify \
  -Dtest=BootRuntimeSmokeTest,PostgresqlUpgradeSmokeTest \
  -Dsurefire.failIfNoSpecifiedTests=false -DskipITs=true \
  "-Dverification.upgrade.jdbc.url=jdbc:postgresql://$PGHOST:$PGPORT/$copy_db" \
  "-Dmaven.test.additionalClasspath=$legacy_jar" \
  "-Dverification.upgrade.delegate.jar=$legacy_jar" \
  "-Dverification.upgrade.seed=$work_dir/seed.properties" \
  "-Dverification.upgrade.fixture=$fixture" \
  -Duser.timezone=Europe/Berlin

# The reactor allows modules with no selected tests, so verify both smoke tests ran.
python3 - "$work_dir/camunda.classpath" <<'PY'
from pathlib import Path
import sys
from xml.etree import ElementTree

started = Path(sys.argv[1]).stat().st_mtime_ns
reports = Path("spring-boot-4-starter/starter-webapp/target/surefire-reports")
for test in ("BootRuntimeSmokeTest", "PostgresqlUpgradeSmokeTest"):
    report = reports / f"TEST-org.unibpm.verification.{test}.xml"
    if not report.is_file() or report.stat().st_mtime_ns <= started:
        sys.exit(f"ERROR: missing current Surefire report for {test}")
    result = ElementTree.parse(report).getroot()
    if int(result.get("tests", "0")) < 1 or any(
        int(result.get(key, "0")) for key in ("errors", "failures", "skipped")
    ):
        sys.exit(f"ERROR: {test} must run successfully without skips")
PY

pg_dump --schema-only --no-owner --no-privileges "$copy_db" \
  | grep -v -E '^\\(un)?restrict ' > "$work_dir/schema-after.sql"
diff -u "$work_dir/schema-before.sql" "$work_dir/schema-after.sql"
echo "PASS: Boot 4 completed the Camunda 7.24.0 instance using its DMN and legacy JavaDelegate"
echo "PASS: The original BPMN, DMN, Spin JSON, history and database schema were preserved"
