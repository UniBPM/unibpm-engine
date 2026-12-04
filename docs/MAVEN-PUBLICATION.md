# Protected Maven publication procedure

Run `release:maven-publish` manually from a protected `development` candidate
pipeline before consumer migration and dev/stage validation.

GitLab pipeline wiring, runner requirements, protected variables, protected-ref
configuration, and manual Owner/Maintainer actions are documented in
`docs/GITLAB-CI-RELEASE.md`.

## Preconditions

- Create the pipeline from the GitLab UI with
  `UNIBPM_PREPARE_RELEASE_CANDIDATE=true` on protected `development`.
- `CI_COMMIT_SHA` is a complete SHA and exactly matches the checked-out commit.
- Java major 17 and the upstream Maven 3.8.8 Wrapper are active; the scripts do not select a workstation-specific JDK.
- Complete the supported `clean verify` reactor, compatibility checks, release
  dependency scans, and isolated consumer tests for the verified candidate ZIP.
- Verify the 47-coordinate manifest and the SHA-256 of every staged POM and JAR,
  including Sources and Javadoc.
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

GitLab matches the Maven duplicate exception independently against the complete package name and the complete version. GitLab's Maven package name is its slash-separated repository path without the version, such as `com/unibpm/engine/unibpm-engine`; it is not only the artifact ID or `groupId:artifactId`. The current GitLab implementation wraps the configured expression in full-value anchors before testing `package.name` and `package.version`. The reverse ON-plus-blocking-exception behavior is required to be permanently available in GitLab 17.9 or newer; the checker verifies `metadata.version` before accepting that mode. It also accepts only a conservative RE2-compatible subset so a Python-only regex interpretation cannot prove an unsafe server policy safe. See the [GitLab Maven duplicate-package documentation](https://docs.gitlab.com/user/packages/maven_repository/#do-not-allow-duplicate-maven-packages) and the [GitLab package-setting implementation](https://gitlab.com/gitlab-org/gitlab/-/blob/master/app/models/namespace/package_setting.rb).

For the shared `reunico` group, the recommended configuration is:

```text
Maven Allow duplicates = ON
Exceptions = 7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+
```

With duplicates enabled, a matching exception prohibits duplicates. Every one of the 47 UniBPM publication coordinates has a version in that family, so the version match makes every release package immutable. Package names and versions outside that family do not match, so unrelated Maven projects retain their existing duplicate and SNAPSHOT behavior.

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

After every local check succeeds, the script performs an authenticated `GET` for every staged POM and JAR. It accepts only:

- authenticated `404` as `ABSENT`; or
- authenticated `200` whose streamed SHA-256 is byte-for-byte identical to the expected local file as `IDENTICAL`.

Authentication/authorization failures, redirects, TLS errors, timeouts, network errors, server errors, unexpected statuses, and different content all abort publication. They are never interpreted as absence. The helper uses the platform TLS trust store, refuses redirects so the authentication header is not forwarded, and does not expose the token in process arguments or output.

All 47 coordinates are preflighted before the first upload. A coordinate can proceed when all of its files are absent or all match their SHA-256. A partially uploaded coordinate requires manual recovery. Server-side duplicate rejection prevents a conflicting upload between preflight and publication.

## Upload and recovery behavior

The preferred repository capability is atomic `stage → verify complete release → promote`. The target GitLab Maven repository is not assumed to provide that capability, so this procedure does not claim atomic publication.

When atomic promotion is unavailable, the script uses an explicit idempotent recovery protocol:

1. Check the candidate ZIP against the commit, pipeline, consumer report, and
   release dependency scans.
2. Stage the shared files from that ZIP and the 13 GitLab-only POMs from the
   verified source checkout. Validate the 47 coordinates against the allowlist.
3. Generate SHA-256 evidence for every staged POM and JAR.
4. Require the exact candidate ZIP tested by `fork:fresh-consumer` with both
   registry layouts and a warm Maven cache.
5. Authenticated-preflight all remote files before the first upload.
6. Query GitLab namespace package policy and prove targeted duplicate rejection
   for the complete UniBPM release family/publication surface.
7. Upload in dependency order with the shared BOM, platform BOM and application parent last.
8. Immediately read back all files for the coordinate and require exact SHA-256 matches.
9. Append each transition to `build/reports/publication-progress.tsv`.
10. After all 47 coordinates are remotely proven identical, write JSON and text
    publication receipts containing the exact source commit and non-secret
    publication metadata.

On rerun, a fully identical coordinate is skipped and recorded as a safe resume. A fully absent coordinate may be uploaded. A partial, conflicting, or unknown coordinate aborts. If an upload command fails, the progress log marks the state unknown; the next run must repeat authenticated content preflight rather than assume absence or success.

Retry the publication job with the original `fork:fresh-consumer` artifacts in
the same pipeline. The handoff artifacts have a configured expiry of 14 days.
Missing artifacts or a bundle that differs from the one tested by the consumer
stop publication before the first registry request.

The progress report is append-only and contains UTC time, event, Maven coordinate, state, and a non-sensitive detail. The checksum report uses Maven repository-relative paths, not local workstation paths.

`build/reports/maven-publication-receipt.json` and `.txt` are created only after
the successful final remote verification. They record the published version, the
exact `development` commit SHA/ref, pipeline ID/URL when available, repository
URL, publication-manifest and candidate ZIP SHA-256, the count of 47 coordinates, and UTC
publication time. They contain no token or credential and must be retained for
the later final tag and GitLab Release.

## Exact publication surface

The upload script invokes only `deploy:deploy-file`; it never runs reactor `deploy`. It publishes 16 supporting POMs and 31 runtime artifacts in dependency order, for 47 unique Maven coordinates total.

Published root POMs are self-contained: any root that formerly imported the non-published `camunda-core-internal-dependencies` POM contains the corresponding upstream 7.24.0 dependency-management catalog. The shared parent carries only the narrower cross-reactor constraints needed by supported modules.

Both registries publish `unibpm-engine-webapp-jakarta-classes` as the primary
JAR. The same ZIP includes `unibpm-engine-webapp-webjar`, which the Spring Boot
Webapp starter requires.

## Manual GitLab steps

1. Review and merge the MR after all release guards pass.
2. **PROTECT DEVELOPMENT BRANCH** and restrict protected manual jobs to approved
   release maintainers; confirm its pipeline reports
   `CI_COMMIT_REF_PROTECTED=true`.
3. Prefer a repository with atomic staging/promotion. Otherwise obtain explicit
   release-owner approval for the recovery protocol above.
4. As a GitLab Owner of the shared `reunico` group, open **Settings → Packages
   and registries → Maven duplicate packages**, leave **Allow duplicates**
   **ON**, and set **Exceptions** exactly to
   `7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+`.
5. Configure `GITLAB_URL`, the governing `GITLAB_NAMESPACE`, and a
   protected/masked `GITLAB_API_TOKEN` for read-only policy verification.
6. Confirm predefined project ID `14`, project path
   `reunico/unibpm-engine`, same-project package access, and OSV release/API
   network access; do not configure a static Maven credential or settings file.
7. If the target GitLab release supports package protection, restrict push
   access for the release packages as defence-in-depth.
8. Start the protected `development` pipeline with
   `UNIBPM_PREPARE_RELEASE_CANDIDATE=true` and wait for `release:maven-policy`.
9. Run `release:maven-publish` manually and retain its manifest, normalized
   checksums, progress report, receipt, and verification evidence.
10. Confirm exactly 47 allowlisted coordinates in the registry and confirm the
    main Jakarta Webapp WAR is absent.
11. Update the consumer only in a separate reviewed change, then perform the
    dependency/build/PostgreSQL/Jib/Compose/Helm/dev/stage sequence.
12. After dev and stage pass, create the final protected tag on the exact
    receipt SHA. The tag pipeline compares shared files with GitLab before
    preparing the Maven Central publication.
