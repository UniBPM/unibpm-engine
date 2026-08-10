# Protected Maven publication procedure

No Maven artifact is published by task 8037. `scripts/publish-allowlisted-artifacts.sh` is preparation for a later, separately approved protected-tag pipeline.

## Preconditions

- The checked-out commit is tagged exactly `7.24.0-unibpm.1` or `v7.24.0-unibpm.1`.
- GitLab reports `CI_COMMIT_REF_PROTECTED=true` and `CI_COMMIT_TAG` matches that exact tag.
- Java major 17 and the upstream Maven 3.8.8 Wrapper are active; the scripts do not select a workstation-specific JDK.
- The supported `clean verify` reactor, all compatibility/static guards, the 37-coordinate manifest, and the isolated fresh-cache consumer test pass before the first remote request or upload.
- Every primary artifact and its publication POM exists locally and has a recorded SHA-256. The allowlist contains no WAR.
- `MAVEN_REPOSITORY_URL`, `MAVEN_REPOSITORY_ID`, `MAVEN_SETTINGS_FILE`, `MAVEN_REPOSITORY_AUTH_HEADER_NAME`, and `MAVEN_REPOSITORY_AUTH_TOKEN` are protected CI variables.

The repository URL must be HTTPS and must not contain credentials. The header-name variable supports the authenticated header required by the target GitLab installation, such as a job-token header. The token value must remain a protected, masked CI value. Maven upload credentials belong in the protected settings file. Neither credential form may be committed, passed in the repository URL, written to reports, or printed by the preflight helper.

## Fail-closed remote preflight

After every local check succeeds, the script performs an authenticated `GET` for every exact primary artifact and publication POM. It accepts only:

- authenticated `404` as `ABSENT`; or
- authenticated `200` whose streamed SHA-256 is byte-for-byte identical to the expected local file as `IDENTICAL`.

Authentication/authorization failures, redirects, TLS errors, timeouts, network errors, server errors, unexpected statuses, and different content all abort publication. They are never interpreted as absence. The helper uses the platform TLS trust store, refuses redirects so the authentication header is not forwarded, and does not expose the token in process arguments or output.

All 37 coordinates are preflighted before the first upload. A non-POM coordinate is safe only when its primary artifact and POM are both absent or both identical. If only one file is present, the coordinate is partial and requires manual recovery. Conflicting immutable content is never overwritten.

## Upload and recovery behavior

The preferred repository capability is atomic `stage → verify complete release → promote`. The target GitLab Maven repository is not assumed to provide that capability, so this procedure does not claim atomic publication.

When atomic promotion is unavailable, the script uses an explicit idempotent recovery protocol:

1. Build and test the complete supported reactor.
2. Validate effective publication closure and all 37 local inputs.
3. Generate normalized SHA-256 evidence for every primary artifact and POM.
4. Stage only the allowlist and pass the fresh-cache consumer's `dependency:tree`, `dependency:go-offline`, and `test` phases.
5. Authenticated-preflight all remote files before the first upload.
6. Upload in dependency order with the supported BOM last.
7. Immediately read back the primary artifact and POM and require exact SHA-256 matches.
8. Append each transition to `build/reports/publication-progress.tsv`.

On rerun, a fully identical coordinate is skipped and recorded as a safe resume. A fully absent coordinate may be uploaded. A partial, conflicting, or unknown coordinate aborts. If an upload command fails, the progress log marks the state unknown; the next run must repeat authenticated content preflight rather than assume absence or success.

The progress report is append-only and contains UTC time, event, Maven coordinate, state, and a non-sensitive detail. The checksum report uses Maven repository-relative paths, not local workstation paths.

## Exact publication surface

The upload script invokes only `deploy:deploy-file`; it never runs reactor `deploy`. It publishes 13 supporting POMs and 24 runtime artifacts in dependency order, for 37 unique Maven coordinates total.

Published root POMs are self-contained: any root that formerly imported the non-published `camunda-core-internal-dependencies` POM contains the corresponding upstream 7.24.0 dependency-management catalog. The shared parent carries only the narrower cross-reactor constraints needed by supported modules.

The Webapp steps upload `camunda-webapp-jakarta` as packaging `jar`, classifier `classes`, followed by `camunda-webapp-webjar`, which the Spring Boot Webapp starter requires. The main Jakarta Webapp WAR is never uploaded.

## Manual GitLab steps

1. Review and merge the MR after all task-8037 guards pass.
2. Prefer a repository with atomic staging/promotion. Otherwise obtain explicit release-owner approval for the recovery protocol above.
3. Configure protected masked authentication variables and a protected Maven settings file without committing credentials.
4. Enable immutable-version/conflict rejection in the registry where available.
5. Protect the release tag pattern and restrict tag creation and protected jobs to release maintainers.
6. Create the exact release tag on the reviewed commit.
7. Run the publication job manually and retain its manifest, normalized checksums, append-only progress, and verification evidence.
8. Confirm exactly 37 allowlisted coordinates in the registry and confirm the main Jakarta Webapp WAR is absent.
9. Update the consumer only in a separate reviewed change. This repository must not modify or deploy the consumer.
