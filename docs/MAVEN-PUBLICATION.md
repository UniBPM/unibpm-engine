# Protected Maven publication procedure

No Maven artifact is published by task 8037. `scripts/publish-allowlisted-artifacts.sh` is preparation for a later, manually approved protected-tag pipeline.

## Preconditions

- The checked-out commit is tagged exactly `7.24.0-unibpm.1` or `v7.24.0-unibpm.1`.
- GitLab reports `CI_COMMIT_REF_PROTECTED=true` and `CI_COMMIT_TAG` matches that exact tag.
- Java 17 and the upstream Maven 3.8.8 Wrapper are active.
- All verification scripts and the supported `clean verify` build have passed without skipped tests.
- The 37 expected files exist and the generated manifest matches the allowlist.
- `MAVEN_REPOSITORY_URL`, `MAVEN_REPOSITORY_ID`, and a Maven settings file provide the protected registry configuration.

Credentials belong in protected masked CI variables or Maven `settings.xml`. Do not put tokens in command-line arguments, the repository, logs, manifests, or checksum files.

## Upload behavior

The prepared script performs a remote existence preflight using an isolated local repository, aborts if any target coordinate already exists, publishes supporting parents in dependency order, publishes runtime files in dependency order, and publishes the supported BOM last. It invokes only `deploy:deploy-file`; it never runs reactor `deploy`.

Published root POMs are self-contained: any root that formerly imported the non-published `camunda-core-internal-dependencies` POM contains the complete corresponding upstream 7.24.0 dependency-management catalog. The shared parent intentionally carries only the narrower cross-reactor constraints needed by supported modules, avoiding unintended precedence over child-managed BOMs.

The Webapp steps upload `target/camunda-webapp-jakarta-classes.jar` with packaging `jar` and classifier `classes`, followed by the Webjar required by the Spring Boot Webapp starter. They do not upload the main WAR.

After upload, the script resolves every exact coordinate from the configured repository, records SHA-256 checksums for local source files, and fails on missing or extra allowlist metadata. A registry-side immutable-version policy should also be enabled in GitLab.

## Manual GitLab steps

1. Review and merge the MR after all task-8037 guards pass.
2. Configure a protected Maven repository ID and URL in CI without committing credentials.
3. Protect the release tag pattern and restrict tag creation and protected jobs to release maintainers.
4. Create the exact release tag on the reviewed commit.
5. Run the publication job manually and retain its manifest, checksums, and verification log.
6. Inspect GitLab Package Registry and confirm exactly 37 allowlisted coordinates; confirm the Jakarta Webapp WAR is absent.
7. Update the consumer in a separate reviewed change. This repository must not modify or deploy the consumer.
