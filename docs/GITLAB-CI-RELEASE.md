# GitLab CI and protected release runbook

This runbook applies to the `reunico/unibpm-engine` fork release prepared by
task 8037. The pipeline verifies the accepted 24-runtime-artifact, 13-supporting-
POM, 37-coordinate Maven surface. It does not broaden that surface or turn the
retained upstream modules into supported UniBPM products.

## Pipeline behavior

Merge request pipelines, branch pipelines without an open merge request, and
the `development` branch run the following non-publishing jobs:

- `fork:toolchain`
- `fork:release-tooling-tests`
- `fork:checkstyle`
- `fork:compatibility`
- `fork:negative-controls`
- `fork:maven-verify`
- `fork:fresh-consumer`
- `fork:postgresql16`
- `fork:sbom`
- `fork:docker-scope`

When a branch has an open merge request, GitLab runs the merge request pipeline
and suppresses the duplicate branch pipeline. No feature, merge request, or
`development` pipeline contains an available publication job.

An exact tag matching `^7\.24\.0-unibpm\.[0-9]+$` runs the same complete
verification set. If and only if GitLab also reports the tag as protected, it
adds `release:maven-policy` and the manual `release:maven-publish` job. The
publication job is serialized with a resource group and cannot start until all
verification jobs and the real immutable-package-policy gate succeed.

The current publication script and allowlist target `7.24.0-unibpm.1`, so a
different matching future tag still fails closed until a separately reviewed
version change updates the accepted release inputs.

## Runner requirements

Jobs explicitly use the Linux `maven:3.9-eclipse-temurin-17-noble` image and the
repository Maven Wrapper. The wrapper, not the image's `mvn` command, is the
authoritative Maven executable and is checked to be version 3.8.8 on Java 17.

Runners require:

- enough CPU, memory, and disk for the accepted 50-project Maven reactor;
- network access to the configured third-party Maven repositories, the base
  image's Ubuntu package repositories, the npm registry, Node.js distribution,
  and existing upstream GitHub-hosted frontend dependencies;
- permission to start the `postgres:16` GitLab service;
- no Docker-in-Docker capability for this fork release pipeline;
- Git history and tags (`GIT_DEPTH=0`) so the immutable baseline can be proven.

The job bootstrap installs `git` or `python3` only when the selected image does
not already contain them. The PostgreSQL job also installs the client utilities
used to wait for and positively query the service version.

`fork:checkstyle` runs the pinned Maven Checkstyle Plugin 3.5.0 with Google
checks against Java files changed by the fork from the immutable
`upstream/7.24` baseline. Imported upstream source is deliberately not
reformatted or made subject to a retroactive style policy. Any new or changed
fork Java source is a mandatory release input and fails the pipeline on a
violation.

## Maven cache and job hand-off

Normal Maven verification uses a branch-scoped `.m2/repository` cache for
third-party downloads only. Targets and staged fork artifacts are not cached.

After `fork:maven-verify` succeeds, a helper packages exactly the 24 allowlisted
runtime build outputs and records their SHA-256 values. Downstream fresh-
consumer and SBOM jobs accept only that exact archive membership and verify
every digest before restoring it.

`fork:fresh-consumer` then uses temporary staging, bootstrap, and consumer Maven
repositories created by `scripts/test-publication-consumer.sh`. Its cache is
disabled, so the shared runner cache cannot provide any fork artifact. The
temporary consumer verifies all 37 publication coordinates, the complete
24-coordinate runtime graph, the Webjar-to-Jakarta-classes path, and the absence
of excluded fork modules or upstream fork versions.

## PostgreSQL 16 gate

`fork:postgresql16` starts an ephemeral `postgres:16` service with trust
authentication limited to the isolated CI service network. It does not use a
password or contact an external database. Before Maven starts, `psql` queries
`server_version` and `server_version_num`; any major other than 16 fails.

The job reuses the upstream engine's `database,postgresql` Maven profiles and
runs the `camunda-engine` verification reactor with its existing PostgreSQL JDBC
version. This covers schema lifecycle and the engine persistence test suite for
runtime, history, jobs, tasks, and DMN-backed engine behavior already exercised
by those tests. The result is evidence for PostgreSQL 16 compatibility only
after a real GitLab job succeeds. Local implementation without the GitLab
service is not such a claim.

## SBOM scope

`fork:sbom` generates CycloneDX 1.6 JSON with the CycloneDX Maven plugin from
the isolated accepted consumer graph. It validates that all 24 supported fork
runtime coordinates are present at `7.24.0-unibpm.1`, the Jakarta Webapp entry
is the `classes` classifier, and no extra or forbidden fork module appears.
The SBOM and its SHA-256 are retained as job artifacts and are not uploaded.
The same job requires every component to have license metadata and requires the
observed labels to match `ci/approved-runtime-licenses.txt` exactly. Missing,
new, prohibited, or stale-approved labels fail closed and the compliance report
is retained with the SBOM.

The SBOM describes the supported fork runtime dependency graph. Retained source
modules such as WildFly, Java EE, Quarkus, Camunda Run, and QA utilities are not
presented as the supported UniBPM product surface.

## Vulnerability-scan release blocker

This GitLab pipeline does not yet contain an approved, current vulnerability-
database scan for the supported runtime surface. The retained
`.github/workflows/java-dependency-check.yml` and CodeQL workflow are GitHub-
only automation and do not execute as GitLab release gates. SBOM creation and
license policy validation are not substitutes for vulnerability analysis.

Therefore a release tag must not be created until the release owner provisions
an approved scanner and current advisory feed, scopes it to the supported SBOM,
defines the severity/exception policy, and adds its successful GitLab job as a
required dependency of both release jobs. This audit does not invent an
unverified network scanner or suppress this blocker.

## Docker decision

Fork Maven release Docker verification is **N/A in this repository**. There is
no relevant Dockerfile or compose target here, and introducing Camunda Run or a
new image would contradict the accepted architecture. `fork:docker-scope`
records this decision and fails if a Docker target appears without review.

The production runtime is the separate consumer-owned Spring Boot application.
Consumer Jib image verification is required in the subsequent UniBPM migration
MR in that repository. This pipeline neither builds nor publishes an image.

## Required manual GitLab settings

An Owner or appropriately authorized Maintainer must perform and review these
actions. The pipeline does not change GitLab settings.

### Immutable Maven packages

Open **Group/Namespace → Settings → Packages and registries → Maven duplicate
packages**. For the shared `reunico` group, keep **Allow duplicates** **ON** and
set **Exceptions** exactly to:

```text
7\.24\.0-unibpm\.[0-9]+
```

In GitLab's current Maven contract, the exception is full-value matched
independently against the slash-separated package repository path and the
package version. When duplicates are ON, a match prohibits duplicates. The
recommended expression therefore makes every UniBPM `7.24.0-unibpm.<integer>`
package immutable without changing duplicate behavior for unrelated names and
versions. This targeted mode requires GitLab 17.9 or newer; the checker reads
the instance version from the same GraphQL response and fails closed for an
older or unrecognized version.

For a dedicated namespace, **Allow duplicates** may instead be **OFF**. In that
mode a matching exception re-allows duplicates, so leave it empty or restrict
it to a policy that provably cannot match:

- `7.24.0-unibpm.1`;
- `7.24.0-unibpm.*`;
- any of the 37 slash-separated GitLab Maven package paths.

`release:maven-policy` queries this setting immediately before publication can
be offered. It accepts only `SAFE_GLOBAL_IMMUTABLE` or
`SAFE_TARGETED_IMMUTABLE`. Missing, partial, ambiguous, unauthorized,
malformed, network, TLS, or server-error results all fail closed. The currently
observed `reunico` state, duplicates ON with an empty exception, is `UNSAFE`.

### Protected tags

Protect `7.24.0-unibpm.*`, or the stricter equivalent supported by the installed
GitLab version, and limit tag creation to release maintainers. Verify that an
exact release tag pipeline reports `CI_COMMIT_REF_PROTECTED=true`.

### CI authentication and protected variables

The Maven project endpoint is derived from GitLab predefined variables as
`${CI_API_V4_URL}/projects/${CI_PROJECT_ID}/packages/maven`. Publication is
restricted to project ID `14` and path `reunico/unibpm-engine`. GitLab creates
`CI_JOB_TOKEN` automatically for each running job; Maven and authenticated
preflight use the fixed `Job-Token` HTTP header. The publisher generates a
mode-0600 temporary settings file containing only the indirect reference
`${env.CI_JOB_TOKEN}` and deletes it on exit. It is never retained as an
artifact.

The user who starts the manual job must have access to publish Maven packages;
the release procedure requires a release Maintainer, which exceeds GitLab's
Developer minimum for package publication unless a stricter package-protection
rule is configured. The same-project job token requires no allowlist entry.
See GitLab's official [Maven package registry authentication](https://docs.gitlab.com/user/packages/maven_repository/#publish-to-the-gitlab-package-registry)
and [CI job token](https://docs.gitlab.com/ci/jobs/ci_job_token/) documentation.

Configure only the policy-query variables below at protected scope. The API
token must be masked or hidden where GitLab supports it. Values must never be
committed or printed.

Real policy gate:

- `GITLAB_URL`
- `GITLAB_NAMESPACE`
- `GITLAB_API_TOKEN`

The former `MAVEN_REPOSITORY_URL`, `MAVEN_REPOSITORY_ID`,
`MAVEN_SETTINGS_FILE`, `MAVEN_REPOSITORY_AUTH_HEADER_NAME`, and
`MAVEN_REPOSITORY_AUTH_TOKEN` variables are obsolete and must be removed from
the project/group CI configuration after confirming no unrelated pipeline uses
them. GitLab deploy-token authentication remains supported by GitLab but is not
used here because it would introduce a long-lived same-project credential.

## Evidence retention

Verification jobs retain compatibility reports, publication manifests, fresh-
consumer evidence, JUnit XML, PostgreSQL evidence, the CycloneDX SBOM, its
checksum, and the Docker scope decision. A manually executed publication job
also retains normalized publication checksums and the append-only progress
report. Credentials, settings files, private keys, and environment dumps are
never archived.

## Release procedure

1. Merge only after the merge request pipeline and review succeed.
2. Resolve the vulnerability-scan blocker and make the approved scan a required
   release dependency.
3. Complete the manual package-policy, tag-protection, runner, and protected-
   variable configuration above.
4. Create the exact reviewed release tag.
5. Require the complete protected-tag verification pipeline to succeed.
6. Review the `release:maven-policy` evidence.
7. Have an authorized release maintainer start `release:maven-publish` manually.
8. Retain and review all release evidence, then validate exactly 37 coordinates
   and no Jakarta Webapp WAR in the registry.
9. Update the consumer only through its separate reviewed migration MR.
