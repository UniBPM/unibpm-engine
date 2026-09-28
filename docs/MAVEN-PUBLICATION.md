# Protected Maven publication procedure

No Maven artifact is published by this implementation change.
`scripts/publish-allowlisted-artifacts.sh` is preparation for a later, explicit
manual action in a protected `development` pipeline, before consumer migration
and dev/stage validation.

GitLab pipeline wiring, runner requirements, protected variables, protected-ref
configuration, and manual Owner/Maintainer actions are documented in
`docs/GITLAB-CI-RELEASE.md`.

## Preconditions

- GitLab reports `CI_COMMIT_BRANCH=development`, an empty `CI_COMMIT_TAG`, and
  `CI_COMMIT_REF_PROTECTED=true`; the script repeats these checks before any
  remote read or write.
- `CI_COMMIT_SHA` is a complete SHA and exactly matches the checked-out commit.
- Java major 17 and the upstream Maven 3.8.8 Wrapper are active; the scripts do not select a workstation-specific JDK.
- The supported `clean verify` reactor, all compatibility/static guards, the
  report-only dependency scan, the 44-coordinate manifest, and the isolated
  fresh-cache consumer test pass before the first remote request or upload.
- Every primary artifact and its publication POM exists locally and has a recorded SHA-256. The allowlist contains no WAR.
- GitLab predefined `CI_API_V4_URL`, `CI_PROJECT_ID`, `CI_PROJECT_PATH`, and the per-job `CI_JOB_TOKEN` identify and authenticate the same-project Maven endpoint. Project ID must be `14` and path must be `reunico/unibpm-engine`.
- A GitLab Owner has configured the exact targeted server-side immutability
  policy below and confirmed that `development` is protected.
- `GITLAB_URL`, `GITLAB_NAMESPACE`, and `GITLAB_API_TOKEN` are protected CI variables used to verify that namespace policy immediately before upload.

The Maven repository URL is derived as `${CI_API_V4_URL}/projects/${CI_PROJECT_ID}/packages/maven`; it is not user-configurable. It and `GITLAB_URL` must be HTTPS, without credentials, and identify the same GitLab origin. Maven upload and authenticated preflight use GitLab's fixed `Job-Token` header with `CI_JOB_TOKEN`. The script creates a mode-0600 temporary Maven settings file containing the literal indirect reference `${env.CI_JOB_TOKEN}`, then deletes it on exit. The token value is never written to that file, passed in a URL or process argument, retained as an artifact, or printed.

`GITLAB_NAMESPACE` is the full path of the group/namespace whose package setting governs the target Maven project. `GITLAB_API_TOKEN` needs only the API read permission required for the GraphQL namespace query and remains a distinct protected/masked credential. The release Maintainer who starts the manual job supplies the permission context for the ephemeral job token; GitLab documents Developer as the ordinary minimum for publishing packages. Same-project job-token access requires no cross-project allowlist. See the official [Maven registry](https://docs.gitlab.com/user/packages/maven_repository/#publish-to-the-gitlab-package-registry) and [CI job token](https://docs.gitlab.com/ci/jobs/ci_job_token/) documentation.

The former `MAVEN_REPOSITORY_URL`, `MAVEN_REPOSITORY_ID`,
`MAVEN_SETTINGS_FILE`, `MAVEN_REPOSITORY_AUTH_HEADER_NAME`, and
`MAVEN_REPOSITORY_AUTH_TOKEN` variables are not consumed by this project. Do
not inspect or delete their live values as part of this task. Deploy tokens
remain a GitLab-supported alternative, but are intentionally not used because
same-project CI can use a short-lived job token.

## Mandatory server-side Maven immutability

GitLab matches the Maven duplicate exception independently against the complete package name and the complete version. GitLab's Maven package name is its slash-separated repository path without the version, such as `org/camunda/bpm/camunda-engine`; it is not only the artifact ID or `groupId:artifactId`. The current GitLab implementation wraps the configured expression in full-value anchors before testing `package.name` and `package.version`. The reverse ON-plus-blocking-exception behavior is required to be permanently available in GitLab 17.9 or newer; the checker verifies `metadata.version` before accepting that mode. It also accepts only a conservative RE2-compatible subset so a Python-only regex interpretation cannot prove an unsafe server policy safe. See the [GitLab Maven duplicate-package documentation](https://docs.gitlab.com/user/packages/maven_repository/#do-not-allow-duplicate-maven-packages) and the [GitLab package-setting implementation](https://gitlab.com/gitlab-org/gitlab/-/blob/master/app/models/namespace/package_setting.rb).

For the shared `reunico` group, the recommended configuration is:

```text
Maven Allow duplicates = ON
Exceptions = 7\.24\.0-unibpm\.[0-9]+
```

With duplicates enabled, a matching exception prohibits duplicates. Every one of the 44 UniBPM publication coordinates has a version in that family, so the version match makes every release package immutable. Package names and versions outside that family do not match, so unrelated Maven projects retain their existing duplicate and SNAPSHOT behavior.

Immediately after remote file preflight and immediately before the first upload
or safe-resume decision, `check_gitlab_maven_policy.py` queries the supported
GitLab GraphQL namespace `packageSettings` fields. The task-8043 publication
caller proceeds only as `SAFE_TARGETED_IMMUTABLE`. Missing credentials or
fields, unauthorized responses, GraphQL errors, unknown response shapes,
invalid or ambiguous regexes, redirects, network/TLS failures, partial package
coverage, and unsupported behavior all abort as `UNKNOWN` or `UNSAFE`. There is
no preflight-only fallback.

This server-side duplicate rejection is the release immutability mechanism that prevents a competing publisher from introducing conflicting content for an existing Maven release version. It does not make the client-side, multi-file upload atomic: partial publication remains possible and is handled through the recovery protocol below. Checksums, content preflight, post-upload readback, and safe-resume logic remain defence-in-depth.

## Fail-closed remote preflight

After every local check succeeds, the script performs an authenticated `GET` for every exact primary artifact and publication POM. It accepts only:

- authenticated `404` as `ABSENT`; or
- authenticated `200` whose streamed SHA-256 is byte-for-byte identical to the expected local file as `IDENTICAL`.

Authentication/authorization failures, redirects, TLS errors, timeouts, network errors, server errors, unexpected statuses, and different content all abort publication. They are never interpreted as absence. The helper uses the platform TLS trust store, refuses redirects so the authentication header is not forwarded, and does not expose the token in process arguments or output.

All 44 coordinates are preflighted before the first upload. A non-POM coordinate is safe only when its primary artifact and POM are both absent or both identical. If only one file is present, the coordinate is partial and requires manual recovery. This client-side observation does not eliminate the race between preflight and upload; mandatory server-side duplicate rejection closes the conflicting-content race. No release coordinate may be overwritten.

## Upload and recovery behavior

The preferred repository capability is atomic `stage → verify complete release → promote`. The target GitLab Maven repository is not assumed to provide that capability, so this procedure does not claim atomic publication.

When atomic promotion is unavailable, the script uses an explicit idempotent recovery protocol:

1. Build and test the complete supported reactor.
2. Validate effective publication closure and all 44 local inputs.
3. Generate normalized SHA-256 evidence for every primary artifact and POM.
4. Stage only the allowlist and pass the fresh-cache consumer's `dependency:tree`, `dependency:go-offline`, and `test` phases.
5. Authenticated-preflight all remote files before the first upload.
6. Query GitLab namespace package policy and prove targeted duplicate rejection
   for the complete UniBPM release family/publication surface.
7. Upload in dependency order with the supported BOM last.
8. Immediately read back the primary artifact and POM and require exact SHA-256 matches.
9. Append each transition to `build/reports/publication-progress.tsv`.
10. After all 44 coordinates are remotely proven identical, write JSON and text
    publication receipts containing the exact source commit and non-secret
    publication metadata.

On rerun, a fully identical coordinate is skipped and recorded as a safe resume. A fully absent coordinate may be uploaded. A partial, conflicting, or unknown coordinate aborts. If an upload command fails, the progress log marks the state unknown; the next run must repeat authenticated content preflight rather than assume absence or success.

The progress report is append-only and contains UTC time, event, Maven coordinate, state, and a non-sensitive detail. The checksum report uses Maven repository-relative paths, not local workstation paths.

`build/reports/maven-publication-receipt.json` and `.txt` are created only after
the successful final remote verification. They record `7.24.0-unibpm.2`, the
exact `development` commit SHA/ref, pipeline ID/URL when available, repository
URL, publication-manifest SHA-256, the count of 44 coordinates, and UTC
publication time. They contain no token or credential and must be retained for
the later final tag and GitLab Release.

## Exact publication surface

The upload script invokes only `deploy:deploy-file`; it never runs reactor `deploy`. It publishes 14 supporting POMs and 30 runtime artifacts in dependency order, for 44 unique Maven coordinates total.

Published root POMs are self-contained: any root that formerly imported the non-published `camunda-core-internal-dependencies` POM contains the corresponding upstream 7.24.0 dependency-management catalog. The shared parent carries only the narrower cross-reactor constraints needed by supported modules.

The Webapp steps upload `camunda-webapp-jakarta` as packaging `jar`, classifier `classes`, followed by `camunda-webapp-webjar`, which the Spring Boot Webapp starter requires. The main Jakarta Webapp WAR is never uploaded.

## Manual GitLab steps

1. Review and merge the MR after all task-8037 guards pass.
2. **PROTECT DEVELOPMENT BRANCH** and restrict protected manual jobs to approved
   release maintainers; confirm its pipeline reports
   `CI_COMMIT_REF_PROTECTED=true`.
3. Prefer a repository with atomic staging/promotion. Otherwise obtain explicit
   release-owner approval for the recovery protocol above.
4. As a GitLab Owner of the shared `reunico` group, open **Settings → Packages
   and registries → Maven duplicate packages**, leave **Allow duplicates**
   **ON**, and set **Exceptions** exactly to
   `7\.24\.0-unibpm\.[0-9]+`.
5. Configure `GITLAB_URL`, the governing `GITLAB_NAMESPACE`, and a
   protected/masked `GITLAB_API_TOKEN` for read-only policy verification.
6. Confirm predefined project ID `14`, project path
   `reunico/unibpm-engine`, same-project package access, and OSV release/API
   network access; do not configure a static Maven credential or settings file.
7. If the target GitLab release supports package protection, restrict push
   access for the release packages as defence-in-depth.
8. Require the protected `development` verification pipeline, including
   `fork:dependency-scan` and `release:maven-policy`, to pass.
9. Run `release:maven-publish` manually and retain its manifest, normalized
   checksums, progress report, receipt, and verification evidence.
10. Confirm exactly 44 allowlisted coordinates in the registry and confirm the
    main Jakarta Webapp WAR is absent.
11. Update the consumer only in a separate reviewed change, then perform the
    dependency/build/PostgreSQL/Jib/Compose/Helm/dev/stage sequence.
12. Only after dev and stage pass, create final tag `7.24.0-unibpm.2` on the
    exact receipt SHA. Its tag pipeline performs no Maven write.

## Approved replacement of `.2` with the Keycloak extension

The Keycloak addition keeps `7.24.0-unibpm.2` at the maintainer's request.
Before publishing this replacement, remove the previous `.2` Maven packages
through GitLab administration and refresh that version in consumer caches.
The publisher still rejects conflicting or partial remote content; it does not
delete packages or disable immutability. A successful publication receipt must
describe the new 44-coordinate manifest.
Existing Git tags and GitLab Releases are not moved by these scripts; the
replacement release must reference the new receipt's source SHA.
