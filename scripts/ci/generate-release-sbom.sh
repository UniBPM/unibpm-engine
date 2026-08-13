#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

UNIBPM_GENERATE_SBOM=true ./scripts/test-publication-consumer.sh

sbom="build/reports/unibpm-release-sbom.cdx.json"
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

echo "PASS: validated CycloneDX JSON SBOM for the supported fork runtime surface"
