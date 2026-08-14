#!/usr/bin/env bash
set -euo pipefail
set +x

if [[ "$#" -ne 2 ]]; then
  echo "usage: generate-maven-job-token-settings.sh OUTPUT SERVER_ID" >&2
  exit 2
fi

output="$1"
server_id="$2"
job_token="${CI_JOB_TOKEN:-}"

if [[ -z "$job_token" || "$job_token" == *$'\r'* || "$job_token" == *$'\n'* ]]; then
  echo "ERROR: CI_JOB_TOKEN must be a non-empty single-line GitLab job token" >&2
  exit 1
fi
if [[ -z "$output" || "$output" == "-" ]]; then
  echo "ERROR: a real output path is required for ephemeral Maven settings" >&2
  exit 1
fi
if [[ ! "$server_id" =~ ^[A-Za-z0-9_.-]+$ ]]; then
  echo "ERROR: Maven repository server id has an invalid representation" >&2
  exit 1
fi

umask 077
{
  printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>'
  printf '%s\n' '<settings xmlns="http://maven.apache.org/SETTINGS/1.0.0"'
  printf '%s\n' '          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
  printf '%s\n' '          xsi:schemaLocation="http://maven.apache.org/SETTINGS/1.0.0 https://maven.apache.org/xsd/settings-1.0.0.xsd">'
  printf '%s\n' '  <servers>'
  printf '%s\n' '    <server>'
  printf '      <id>%s</id>\n' "$server_id"
  printf '%s\n' '      <configuration>'
  printf '%s\n' '        <httpHeaders>'
  printf '%s\n' '          <property>'
  printf '%s\n' '            <name>Job-Token</name>'
  printf '%s\n' '            <value>${env.CI_JOB_TOKEN}</value>'
  printf '%s\n' '          </property>'
  printf '%s\n' '        </httpHeaders>'
  printf '%s\n' '      </configuration>'
  printf '%s\n' '    </server>'
  printf '%s\n' '  </servers>'
  printf '%s\n' '</settings>'
} > "$output"
chmod 600 "$output"

echo "Generated ephemeral Maven settings for GitLab CI job-token authentication"
