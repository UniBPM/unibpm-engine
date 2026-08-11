# Protected Maven publication procedure

No Maven artifact is published by task 8037. `scripts/publish-allowlisted-artifacts.sh` is preparation for a later, separately approved protected-tag pipeline.

GitLab pipeline wiring, runner requirements, protected variables, protected-tag
configuration, and manual Owner/Maintainer actions are documented in
`docs/GITLAB-CI-RELEASE.md`.

## Preconditions

- The checked-out commit is tagged exactly `7.24.0-unibpm.1` or `v7.24.0-unibpm.1`.
- GitLab reports `CI_COMMIT_REF_PROTECTED=true` and `CI_COMMIT_TAG` matches that exact tag.
- Java major 17 and the upstream Maven 3.8.8 Wrapper are active; the scripts do not select a workstation-specific JDK.
- The supported `clean verify` reactor, all compatibility/static guards, the 37-coordinate manifest, and the isolated fresh-cache consumer test pass before the first remote request or upload.
- Every primary artifact and its publication POM exists locally and has a recorded SHA-256. The allowlist contains no WAR.
- `MAVEN_REPOSITORY_URL`, `MAVEN_REPOSITORY_ID`, `MAVEN_SETTINGS_FILE`, `MAVEN_REPOSITORY_AUTH_HEADER_NAME`, and `MAVEN_REPOSITORY_AUTH_TOKEN` are protected CI variables.
- A GitLab Owner has disabled Maven duplicates for the namespace and confirmed that no duplicate exception matches `7.24.0-unibpm.*`.
- `GITLAB_URL`, `GITLAB_NAMESPACE`, and `GITLAB_API_TOKEN` are protected CI variables used to verify that namespace policy immediately before upload.

The repository and GitLab URLs must be HTTPS, without credentials, and must identify the same GitLab origin. `GITLAB_NAMESPACE` is the full path of the group/namespace whose package setting governs the target Maven project. `GITLAB_API_TOKEN` needs only the API read permission required for the GraphQL namespace query. The header-name variable supports the authenticated header required by the target GitLab installation, such as a job-token header. Token values must remain protected, masked CI variables. Maven upload credentials belong in the protected settings file. No credential may be committed, passed in a repository URL, written to reports, or printed by either verification helper.

## Mandatory server-side Maven immutability

Before any release job is enabled, a GitLab Owner must configure the target group/namespace under **Settings → Packages and registries → Maven duplicate packages** with **Allow duplicates** turned **OFF**. The duplicate exception must be empty or narrowly limited to a policy that cannot match the version `7.24.0-unibpm.1`, any member of `7.24.0-unibpm.*`, or any published package name. A SNAPSHOT-only exception is acceptable; an ambiguous exception is not.

Immediately after remote file preflight and immediately before the first upload or safe-resume decision, `check_gitlab_maven_policy.py` queries the supported GitLab GraphQL namespace `packageSettings` fields. Publication proceeds only when `mavenDuplicatesAllowed` is exactly `false` and `mavenDuplicateExceptionRegex` is proven safe. Missing credentials or settings, unauthorized responses, GraphQL errors, unknown response shapes, invalid regexes, ambiguous exceptions, redirects, network/TLS failures, and unsupported behavior all abort. There is no preflight-only fallback.

This server-side duplicate rejection is the release immutability mechanism that prevents a competing publisher from introducing conflicting content for an existing Maven release version. It does not make the client-side, multi-file upload atomic: partial publication remains possible and is handled through the recovery protocol below. Checksums, content preflight, post-upload readback, and safe-resume logic remain defence-in-depth.

## Fail-closed remote preflight

After every local check succeeds, the script performs an authenticated `GET` for every exact primary artifact and publication POM. It accepts only:

- authenticated `404` as `ABSENT`; or
- authenticated `200` whose streamed SHA-256 is byte-for-byte identical to the expected local file as `IDENTICAL`.

Authentication/authorization failures, redirects, TLS errors, timeouts, network errors, server errors, unexpected statuses, and different content all abort publication. They are never interpreted as absence. The helper uses the platform TLS trust store, refuses redirects so the authentication header is not forwarded, and does not expose the token in process arguments or output.

All 37 coordinates are preflighted before the first upload. A non-POM coordinate is safe only when its primary artifact and POM are both absent or both identical. If only one file is present, the coordinate is partial and requires manual recovery. This client-side observation does not eliminate the race between preflight and upload; mandatory server-side duplicate rejection closes the conflicting-content race. No release coordinate may be overwritten.

## Upload and recovery behavior

The preferred repository capability is atomic `stage → verify complete release → promote`. The target GitLab Maven repository is not assumed to provide that capability, so this procedure does not claim atomic publication.

When atomic promotion is unavailable, the script uses an explicit idempotent recovery protocol:

1. Build and test the complete supported reactor.
2. Validate effective publication closure and all 37 local inputs.
3. Generate normalized SHA-256 evidence for every primary artifact and POM.
4. Stage only the allowlist and pass the fresh-cache consumer's `dependency:tree`, `dependency:go-offline`, and `test` phases.
5. Authenticated-preflight all remote files before the first upload.
6. Query GitLab namespace package policy and prove Maven duplicates are disabled with no matching release exception.
7. Upload in dependency order with the supported BOM last.
8. Immediately read back the primary artifact and POM and require exact SHA-256 matches.
9. Append each transition to `build/reports/publication-progress.tsv`.

On rerun, a fully identical coordinate is skipped and recorded as a safe resume. A fully absent coordinate may be uploaded. A partial, conflicting, or unknown coordinate aborts. If an upload command fails, the progress log marks the state unknown; the next run must repeat authenticated content preflight rather than assume absence or success.

The progress report is append-only and contains UTC time, event, Maven coordinate, state, and a non-sensitive detail. The checksum report uses Maven repository-relative paths, not local workstation paths.

## Exact publication surface

The upload script invokes only `deploy:deploy-file`; it never runs reactor `deploy`. It publishes 13 supporting POMs and 24 runtime artifacts in dependency order, for 37 unique Maven coordinates total.

Published root POMs are self-contained: any root that formerly imported the non-published `camunda-core-internal-dependencies` POM contains the corresponding upstream 7.24.0 dependency-management catalog. The shared parent carries only the narrower cross-reactor constraints needed by supported modules.

The Webapp steps upload `camunda-webapp-jakarta` as packaging `jar`, classifier `classes`, followed by `camunda-webapp-webjar`, which the Spring Boot Webapp starter requires. The main Jakarta Webapp WAR is never uploaded.

## Manual GitLab steps

1. Review and merge the MR after all task-8037 guards pass.
2. Prefer a repository with atomic staging/promotion. Otherwise obtain explicit release-owner approval for the recovery protocol above.
3. As a GitLab Owner, open the target **Group/Namespace → Settings → Packages and registries → Maven duplicate packages**, turn **Allow duplicates** **OFF**, and remove any exception that could match `7.24.0-unibpm.*`.
4. Configure `GITLAB_URL`, the governing `GITLAB_NAMESPACE`, and a protected/masked `GITLAB_API_TOKEN` for read-only policy verification.
5. Configure protected masked Maven authentication variables and a protected Maven settings file without committing credentials.
6. If the target GitLab release supports package protection, restrict push access for the release packages as an additional access-control layer. Package protection is defence-in-depth, not a replacement for duplicate rejection, and this task does not mutate it automatically.
7. Protect the release tag pattern and restrict tag creation and protected jobs to release maintainers.
8. Create the exact release tag on the reviewed commit.
9. Run the publication job manually and retain its manifest, normalized checksums, append-only progress, and verification evidence.
10. Confirm exactly 37 allowlisted coordinates in the registry and confirm the main Jakarta Webapp WAR is absent.
11. Update the consumer only in a separate reviewed change. This repository must not modify or deploy the consumer.
