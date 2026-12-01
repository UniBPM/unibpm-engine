#!/usr/bin/env bash
set -euo pipefail

requested=(git python3)
for argument in "$@"; do
  case "$argument" in
    postgresql-client)
      requested+=(postgresql-client)
      ;;
    gnupg)
      requested+=(gnupg)
      ;;
    curl)
      requested+=(curl)
      ;;
    *)
      echo "ERROR: unsupported CI tool request: $argument" >&2
      exit 1
      ;;
  esac
done

packages=()
for requested_package in "${requested[@]}"; do
  case "$requested_package" in
    git)
      command -v git >/dev/null 2>&1 || packages+=(git)
      ;;
    python3)
      command -v python3 >/dev/null 2>&1 || packages+=(python3)
      ;;
    curl)
      command -v curl >/dev/null 2>&1 || packages+=(curl)
      ;;
    gnupg)
      if ! command -v gpg >/dev/null 2>&1 || ! command -v gpgconf >/dev/null 2>&1; then
        packages+=(gnupg)
      fi
      ;;
    postgresql-client)
      if ! command -v psql >/dev/null 2>&1 || ! command -v pg_isready >/dev/null 2>&1; then
        packages+=(postgresql-client)
      fi
      ;;
  esac
done

if [[ "${#packages[@]}" -eq 0 ]]; then
  exit 0
fi
if ! command -v apt-get >/dev/null 2>&1; then
  echo "ERROR: CI image lacks required tools and apt-get is unavailable: ${packages[*]}" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends "${packages[@]}"
