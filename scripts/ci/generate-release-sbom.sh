#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

sbom="build/reports/unibpm-release-sbom.cdx.json"
consumer_digests="build/reports/sbom-consumer-inputs.sha256"
consumer_inputs=(
  build/reports/publication-inputs.json
  build/reports/publication-consumer-smoke.txt
  build/reports/unibpm-release-sbom-boot4.cdx.json
  "$sbom"
  build/reports/unibpm-run-4-sbom.cdx.json
  build/reports/webapp-dependencies.cdx.json
)

case "${1:-}" in
  "")
    UNIBPM_GENERATE_SBOM=true ./scripts/test-publication-consumer.sh
    ;;
  --record-consumer)
    sha256sum "${consumer_inputs[@]}" > "$consumer_digests"
    exit 0
    ;;
  --from-consumer)
    if ! sha256sum "${consumer_inputs[@]}" | cmp -s "$consumer_digests" -; then
      echo "ERROR: SBOM inputs differ from the verified consumer artifacts" >&2
      exit 1
    fi
    python3 scripts/ci/verify_release_sbom.py "$sbom"
    ;;
  *)
    echo "Usage: $0 [--record-consumer|--from-consumer]" >&2
    exit 2
    ;;
esac

if [[ ! -s "$sbom" ]]; then
  echo "ERROR: release SBOM was not generated" >&2
  exit 1
fi
python3 - "$sbom" <<'PY'
from pathlib import Path
import hashlib
import sys

path = Path(sys.argv[1])
digest = hashlib.sha256(path.read_bytes()).hexdigest()
Path(str(path) + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
PY

python3 scripts/ci/verify_release_licenses.py \
  "$sbom" \
  ci/approved-runtime-licenses.txt \
  build/reports/license-compliance.txt

echo "PASS: validated CycloneDX JSON SBOM and license policy for the supported fork runtime surface"
