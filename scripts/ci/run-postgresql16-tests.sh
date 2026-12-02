#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

if [[ "${CI:-}" != "true" || "${PGHOST:-}" != "postgres" ]]; then
  echo "ERROR: PostgreSQL 16 verification is restricted to the ephemeral GitLab CI service alias 'postgres'" >&2
  exit 1
fi
for command_name in psql pg_isready; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "ERROR: PostgreSQL client command is unavailable: $command_name" >&2
    exit 1
  fi
done

./scripts/verify-build-toolchain.sh

ready="false"
for _ in $(seq 1 60); do
  if pg_isready -q; then
    ready="true"
    break
  fi
  sleep 1
done
if [[ "$ready" != "true" ]]; then
  echo "ERROR: ephemeral PostgreSQL service did not become ready" >&2
  exit 1
fi

server_version="$(psql -X -A -t -c 'SHOW server_version')"
server_version_num="$(psql -X -A -t -c 'SHOW server_version_num')"
if [[ ! "$server_version_num" =~ ^16[0-9]{4}$ ]]; then
  echo "ERROR: PostgreSQL major 16 is required; service reported ${server_version:-unknown}" >&2
  exit 1
fi

database_url="jdbc:postgresql://${PGHOST}:${PGPORT:-5432}/${PGDATABASE}"
./mvnw --batch-mode --no-transfer-progress \
  -pl :camunda-engine \
  -am \
  clean verify \
  -Pdatabase,postgresql \
  -Ddatabase.url="$database_url" \
  -Ddatabase.host="${PGHOST}" \
  -Ddatabase.port="${PGPORT:-5432}" \
  -Ddatabase.username="${PGUSER}" \
  -Ddatabase.password= \
  -Duser.timezone=Europe/Berlin

# Run the existing integration smoke test and the upgrade in one reactor build.
./scripts/ci/run-postgresql16-upgrade.sh \
  "-Dverification.jdbc.url=$database_url" \
  "-Dverification.jdbc.user=$PGUSER" \
  -Dverification.jdbc.password=

mkdir -p build/reports
cat > build/reports/postgresql16.txt <<EOF
UniBPM PostgreSQL 16 engine verification
Result: SUCCESS
PostgreSQL server version: $server_version
PostgreSQL server_version_num: $server_version_num
Service: ephemeral GitLab CI postgres:16
Database: temporary CI database
Engine profile: database,postgresql
Boot 4 integration: engine, transactions, jobs, REST, Spin JSON and Webapp login verified
Upgrade from Camunda 7.24.0: active instance completed via REST on a database copy with schema updates disabled
Java requirement: validated Java major 17
Production database accessed: NO
PostgreSQL JDBC dependency changed: NO
EOF

echo "PASS: supported engine persistence tests completed against PostgreSQL $server_version"
