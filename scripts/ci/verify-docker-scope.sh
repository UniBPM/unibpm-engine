#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

docker_targets="$(git ls-files | awk '
  /(^|\/)Dockerfile([^\/]*)$/ || /(^|\/)docker-compose[^\/]*\.ya?ml$/ || /(^|\/)compose\.ya?ml$/ { print }
')"
if [[ -n "$docker_targets" ]]; then
  echo "ERROR: repository Docker targets now exist; review and replace the task-8037 N/A decision" >&2
  printf '%s\n' "$docker_targets" >&2
  exit 1
fi
if ! grep -Fq 'Its image is assembled there with Jib.' docs/ADR-8037-MODULE-SCOPE.md \
  || ! grep -Fq 'It does not launch Camunda Run.' docs/ADR-8037-MODULE-SCOPE.md; then
  echo "ERROR: accepted consumer-owned Docker architecture evidence is missing" >&2
  exit 1
fi

mkdir -p build/reports
cat > build/reports/docker-scope.txt <<'EOF'
UniBPM fork Docker verification scope
Result: N/A IN THIS REPOSITORY
Fork Maven release Docker target present: NO
Camunda Run production image introduced: NO
Docker image built: NO
Docker image published: NO
Reason: fork outputs are the 44-coordinate Maven release and Run ZIP/TAR.GZ; neither is a Docker image.
Required follow-up: verify the consumer-owned Jib image in the subsequent UniBPM migration MR.
EOF

echo "PASS: Docker verification is truthfully scoped to the consumer-owned Jib build"
