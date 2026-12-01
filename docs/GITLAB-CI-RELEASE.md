# GitLab CI and protected release runbook

This runbook applies to the `reunico/unibpm-engine` fork release prepared by
task 8037. The pipeline verifies the accepted 31-runtime-artifact, 16-supporting-
POM, 47-coordinate Maven surface and the separate Boot 3 and Boot 4 Run distributions.
Run does not broaden the public Maven surface; retained modules outside these
explicit boundaries remain unsupported.

## Pipeline behavior

GitLab automatically creates a visible pipeline on branch pushes, merge request
updates, and release tags. If a branch has an open MR, only the MR pipeline is
created for the push, avoiding a duplicate branch pipeline.

Every pipeline initially waits at the blocking manual job **`pipeline:start`**.
Open the existing pipeline and press **Play** next to this job once. Verification
then runs automatically; no build or test jobs run before that click. Creating a
new pipeline through **Build > Pipelines > New pipeline / Run pipeline** remains
available, but is not needed for an ordinary push. Such pipelines also wait at
`pipeline:start`.

After the start job succeeds, the following non-publishing jobs run:

- `fork:toolchain`
- `fork:release-tooling-tests`
- `fork:checkstyle`
- `fork:compatibility`
- `fork:negative-controls`
- `fork:maven-verify`
- `fork:camunda-run`
- `fork:fresh-consumer`
- `fork:postgresql16`
- `fork:sbom`
- `fork:dependency-scan`
- `fork:docker-scope`

Before merging an MR, press Play in its latest pipeline and verify that it passes
for the latest commit. No feature branch or unprotected ref
contains an available publication job.

After the MR is merged, press Play on `pipeline:start` in the new `development`
pipeline. It adds `release:maven-policy`
and the manual `release:maven-publish` job only when GitLab reports
`CI_COMMIT_REF_PROTECTED=true` and `CI_COMMIT_TAG` is empty. The publication job
is serialized with a resource group and cannot start until every verification
job, including dependency scanning, and the real immutable-package-policy gate
succeed. The publisher repeats all three ref checks before any network write.
It is never started automatically on a `development` commit.

An exact tag matching `^(7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+)$` creates a pipeline that waits
at `pipeline:start`, then runs the same verification set. GitLab Maven Registry
publication stays on protected `development`. A protected `7.25.x` tag also
offers the manual [Maven Central publication job](#publish-to-maven-central-from-gitlab).
Create the final release tag after dev and stage verification on the exact
commit recorded by the GitLab publication receipt.

## Runner requirements

All jobs inherit the `stage` runner tag from `.gitlab-ci.yml`, including
`pipeline:start`, the protected Maven policy check, and `release:maven-publish`.
The start job skips repository checkout, tool installation, and cache access.
Runner selection uses `tags`. The `stage` keyword determines the pipeline phase.

The runner tagged `stage` must be enabled for this project and eligible for the
branch, merge request, or tag being built. A new pipeline on the updated commit
uses the new routing. Retried jobs use their original pipeline configuration.

Jobs explicitly use the Linux `maven:3.9-eclipse-temurin-17-noble` image and the
repository Maven Wrapper. The wrapper, not the image's `mvn` command, is the
authoritative Maven executable and is checked to be version 3.8.8 on Java 17.

Runners require:

- enough CPU, memory, and disk for the verification reactor including the Run distribution;
- network access to the configured third-party Maven repositories, the base
  image's Ubuntu package repositories, the npm registry, Node.js distribution,
  existing upstream GitHub-hosted frontend dependencies, the pinned OSV-Scanner
  GitHub release asset, and `api.osv.dev`;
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

After `fork:maven-verify` succeeds, a helper packages exactly the 31 allowlisted
runtime build outputs and records their SHA-256 values. Downstream fresh-
consumer and SBOM jobs accept only that exact archive membership and verify
every digest before restoring it.

`fork:fresh-consumer` then uses temporary staging, bootstrap, and consumer Maven
repositories created by `scripts/test-publication-consumer.sh`. Its cache is
disabled, so the shared runner cache cannot provide any fork artifact. The
temporary consumer verifies all 47 publication coordinates, the complete
31-coordinate runtime inventory across separate Boot 3 and Boot 4 applications, the Webjar-to-Jakarta-classes path, and the absence
of excluded fork modules or upstream fork versions.

On protected `development`, `release:maven-publish` receives the archive and
reports forwarded by `fork:fresh-consumer`. It verifies the pipeline, commit,
JAR and source POM digests and checks that the successful consumer report
identifies that bundle before contacting the Registry.

On protected `7.25.x` tags, `fork:maven-verify` also stages the public Maven
ZIP with Sources and Javadoc from its verified reactor. `fork:fresh-consumer`
resolves the public artifacts from that ZIP, tests the embedded engine and both
Spring Boot 4 integration paths, and records its SHA-256. Public test reports
and dependency trees are available under `build/reports/public-maven-consumers/`.
`release:central-prepare` validates the recorded digests and retains the ZIP.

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

The same job deploys BPMN and DMN on the original Camunda 7.24.0 engine and
starts an instance with a Spin JSON variable. UniBPM Boot 4 opens the copy with
schema updates and auto-deployment disabled. It completes the original task over
REST, evaluates the original DMN and calls a JavaDelegate compiled against
Camunda 7.24.0. The assertions cover resource bytes, persisted identities,
decision and task history, the delegate result and the original JSON variable.
The schema dumps before and after the test must match. To run this scenario on a local PostgreSQL 16 test
server, set `PGHOST=127.0.0.1`, `PGPORT`, `PGUSER` and `PGDATABASE`, then run
`./scripts/ci/run-postgresql16-upgrade.sh` from the repository root. The database
role needs permission to create the two temporary test databases.

## SBOM and dependency-scan scope

`fork:sbom` generates CycloneDX 1.6 JSON with the CycloneDX Maven plugin from
the separately resolved Boot 3 and Boot 4 consumer graphs. Their merged SBOM is a release inventory, not one application classpath. It validates that all 31 supported fork
runtime coordinates are present at the version selected by the manifest, the Jakarta Webapp entry
is the `classes` classifier, and no extra or forbidden fork module appears.
The SBOM and its SHA-256 are retained as job artifacts and are not uploaded.
The same job requires every component to have license metadata and requires the
observed labels to match `ci/approved-runtime-licenses.txt` exactly. Missing,
new, prohibited, or stale-approved labels fail closed and the compliance report
is retained with the SBOM.

This artifact is the **FORK PUBLICATION DEPENDENCY-EXPOSURE SBOM**. It describes
the synthetic consumers, all 31 supported runtime fork artifacts, and their
direct/transitive Maven dependency closure without test scope or the Maven
plugin graph. Retained source modules such as Java EE,
the separate Run distribution, and QA utilities are not presented as the Maven publication
surface.

`fork:dependency-scan` downloads the platform binary from the pinned official
OSV-Scanner `v2.4.0` release. Before execution it verifies the committed
official `osv-scanner_SHA256SUMS` data by its published SHA-256 and then verifies
the binary. It scans `build/reports/unibpm-release-sbom.cdx.json`, validates a
non-zero Maven component universe, and retains the complete JSON result plus a
summary containing scanner version, scan time, SBOM path, component count, and
Critical/High/Medium/Low/Unknown counts. The build job also extracts
`build/reports/unibpm-run-4-sbom.cdx.json` from the packaged Run 4 ZIP using
packaged Maven metadata and the build's resolved Maven cache. The Run inventory
includes the HTTP and SOAP Connect libraries and records the ZIP SHA-256.

The build also retains `webapp-dependencies.cdx.json` from the installed
production npm dependencies. On a protected public release tag the
dependency-scan job downloads the public Maven and npm advisory databases and
matches them offline against the Run and Webapp inventories. Reports are kept
under `build/reports/run-4-dependency-scan/` and
`build/reports/webapp-dependency-scan/`. Match the reported package
versions against the backports applied to the Webapp bundle when reviewing
findings. [OSV-Scanner offline mode](https://google.github.io/osv-scanner/usage/offline-mode/).

The first-release policy is `REPORT_ONLY_FOR_FINDINGS`: a valid OSV
exit code `1` and parsed findings are reported but do not fail the job. No
severity threshold or vulnerability exception is introduced. Binary download,
checksum, execution, advisory/network, absent/malformed/empty SBOM, malformed
scanner output, or inconsistent exit/result failures all fail closed. OSV's
official [return-code contract](https://google.github.io/osv-scanner/output/#return-codes)
defines `0` as a valid clean scan and `1` as a valid scan with findings; all
other codes are operational/result errors for this job. The pinned release and
official verification guidance are recorded in the [OSV-Scanner v2.4.0 release](https://github.com/google/osv-scanner/releases/tag/v2.4.0)
and [installation documentation](https://google.github.io/osv-scanner/installation/#verifying-builds).

This is not the actual UniBPM Jib image SBOM and makes no deployed-runtime
claim. Scanning and validating the real custom Spring Boot Jib image remains a
later consumer/deployment responsibility.

## Docker decision

Fork Maven release Docker verification is **N/A in this repository**. There is
no relevant Dockerfile or compose target here. The additional Run ZIP/TAR.GZ
is a standalone distribution, not a Docker image. `fork:docker-scope`
records this decision and fails if a Docker target appears without review.

The production runtime is the separate consumer-owned Spring Boot application.
Consumer Jib image verification is required in the subsequent UniBPM migration
MR in that repository. Compose/Helm changes, the real Jib image, dev smoke, and
stage smoke remain **PENDING**. This pipeline neither builds nor publishes an
image and does not claim those checks passed.

## Required manual GitLab settings

An Owner or appropriately authorized Maintainer must perform and review these
actions. The pipeline does not change GitLab settings.

### Immutable Maven packages

Open **Group/Namespace → Settings → Packages and registries → Maven duplicate
packages**. For the shared `reunico` group, keep **Allow duplicates** **ON** and
set **Exceptions** exactly to:

```text
7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+
```

In GitLab's current Maven contract, the exception is full-value matched
independently against the slash-separated package repository path and the
package version. When duplicates are ON, a match prohibits duplicates. The
recommended expression therefore makes every UniBPM `7.24.0-unibpm.<integer>` and `7.25.<integer>`
package immutable without changing duplicate behavior for unrelated names and
versions. This targeted mode requires GitLab 17.9 or newer; the checker reads
the instance version from the same GraphQL response and fails closed for an
older or unrecognized version.

`release:maven-policy` queries this setting immediately before publication can
be offered. The task-8037 release caller accepts only
`SAFE_TARGETED_IMMUTABLE`. Missing, partial, ambiguous, unauthorized,
malformed, network, TLS, or server-error results all fail closed. The currently
configured live state cannot be proven from repository evidence; duplicates ON
with an empty exception would be `UNSAFE`.

### Protected development branch and final tag

Protect `development`, restrict merge and protected manual-job access to the
approved maintainers, and confirm its pipeline reports
`CI_COMMIT_REF_PROTECTED=true`. **PROTECT DEVELOPMENT BRANCH** is a mandatory
manual action before the first Maven publication; repository files cannot prove
or change the live setting.

Protect both `7.24.0-unibpm.*` and `7.25.*`, or the stricter equivalents supported by the installed
GitLab version, and limit tag creation to release maintainers. Verify that an
exact release tag pipeline points at the commit from the retained publication
receipt. The tag pipeline can publish to Maven Central after manual approval.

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
`MAVEN_REPOSITORY_AUTH_TOKEN` variables are not consumed by this repository.
Do not inspect their values or delete them automatically; an Owner may review
them separately after confirming that no unrelated pipeline uses them. GitLab
deploy-token authentication remains supported by GitLab but is not used here
because it would introduce a long-lived same-project credential.

## Publish to Maven Central from GitLab

Maven Central can be the first public channel. Verify the
`com.unibpm.engine` namespace or its parent in
[Central Portal](https://central.sonatype.org/register/namespace/).
Restrict the release environments to authorized maintainers. Scope new
protected variables to the jobs' environments as shown below. Existing
protected variables in the default `*` scope are also available. Disable
expansion for credentials and keep debug tracing disabled.

| Scope | Variable | Value |
| --- | --- | --- |
| `public-maven-signing` | `GPG_PRIVATE_KEY` | File variable containing the exported secret signing key |
| `public-maven-signing` | `GPG_KEY_FINGERPRINT`, `MAVEN_GPG_PASSPHRASE` | Full fingerprint and masked passphrase for an encrypted key |
| `maven-central` | `MAVEN_CENTRAL_USERNAME`, `MAVEN_CENTRAL_PASSWORD` | Masked Central Portal user token pair |

After GitLab Maven publication and dev/stage smoke tests, protect the release
tag matching the Maven version before tagging the release commit. On the
protected `7.25.x` tag, play `pipeline:start`. `fork:maven-verify` builds
the candidate and stages the unsigned public Maven ZIP with Sources and Javadoc.
Its manifest identifies the version, commit, pipeline and SHA-256 of the ZIP and
of the build inputs. `fork:fresh-consumer` uses that ZIP as a Maven repository for
the embedded engine, Spring Boot 4 BOM and Spring Boot 4 parent. It verifies that
consumers resolve UniBPM JARs and POMs from the ZIP with one engine on the
classpath. `release:central-prepare` checks the build and ZIP digests against
the successful consumer report and retains the verified ZIP.

1. Review the verified ZIP, including the source JARs and generated POMs, for
   public disclosure. With no GitHub mirror configured, the POMs use the
   Reunico GitLab project URL and the release tag as SCM metadata.
2. Play `release:public-maven-sign` to sign the verified ZIP. Keep its manifest
   and ZIP together in GitLab.
3. Play `release:central-publish` to submit the signed ZIP for automatic
   publication. After Central Portal reports `PUBLISHED`, the job verifies the
   public JARs, POMs and signatures against the ZIP. Keep the receipt with the
   deployment ID and signed ZIP hash.

If a job stops after uploading, check Central Portal for the existing deployment.
Pass its ID as `MAVEN_CENTRAL_DEPLOYMENT_ID` to `release:central-publish` on the
same pipeline to resume polling and complete the anonymous verification. Use
`release:central-status` for status checks after the preparation artifacts
expire. For an upload that returned no ID, use the deployment name printed in
the job log to find it before retrying. Reuse the original signing job artifact
for retries after a public upload.

## Publish source mirrors and additional channels

These jobs are included when the protected tag pipeline is created with
`PUBLIC_SOURCE_GITHUB_URL` configured in the default `*` scope. Configure
the other variables when enabling these channels. To make the GitHub SCM link
in the POMs resolve to the release tag at publication time, play
`release:public-sources` before `release:central-publish`.

| Scope | Variable | Value |
| --- | --- | --- |
| `*` | `PUBLIC_SOURCE_GITHUB_URL` | Public HTTPS web URL of the GitHub project without `.git`. It is also recorded in generated Maven POMs |
| `public-sources` | `PUBLIC_SOURCE_GITFLIC_URL` | Public GitFlic project URL in web form without `.git` |
| `public-sources` | `PUBLIC_SOURCE_APPROVED_TAG_OBJECT` | Full output of `git rev-parse refs/tags/<version>` after reviewing the tag object and its reachable source history |
| `public-sources` | `PUBLIC_SOURCE_GITHUB_TOKEN` | Masked GitHub repository token with Contents write access |
| `public-sources` | `PUBLIC_SOURCE_GITFLIC_USERNAME`, `PUBLIC_SOURCE_GITFLIC_TOKEN` | GitFlic deploy-token owner alias and masked token with repository write access |
| `public-russian-maven` | `PUBLIC_MAVEN_S3_BUCKET` | Public Object Storage bucket for the Maven repository under `/maven/` |
| `public-run` | `PUBLIC_RUN_S3_BUCKET`, `PUBLIC_RUN_GITHUB_TOKEN` | Public Object Storage bucket for Run and masked GitHub Contents-write token |
| `public-russian-maven`, `public-run` | `YANDEX_STORAGE_ACCESS_KEY_ID`, `YANDEX_STORAGE_SECRET_ACCESS_KEY` | Masked static key pair limited to the destination bucket and release prefixes |

1. Play `release:public-sources` after reviewing the tag and all its reachable
   history for public disclosure. The job copies the exact release tag to both
   public projects and verifies the tag object and commit anonymously. Keep the
   mirror projects writable only by authorized maintainers. [GitFlic deploy tokens](https://docs.gitflic.ru/latest/project/deployment_token/).
2. After `release:central-publish` succeeds, play `release:russian-maven-publish`
   to publish the same signed files to Object Storage. Yandex documents
   authenticated access for Cloud Registry Maven. The Object Storage repository
   provides anonymous HTTPS access for consumers that pin the published
   version. Give anonymous clients read access to release objects and configure
   the writer policy for conditional uploads.
   [Cloud Registry Maven setup](https://yandex.cloud/ru/docs/cloud-registry/operations/maven/installation) · [Object Storage writes](https://yandex.cloud/en/docs/storage/operations/objects/upload).
3. Play `release:public-run` to distribute the verified Boot 4 ZIP and TAR.GZ,
   `SHA256SUMS` and the tagged release notes. The job verifies the digests from
   the Java matrix, prepares the GitHub Release and checks anonymous downloads
   from both providers. If a failed upload leaves an empty GitHub `starter`
   asset, remove that incomplete asset from the draft and retry the job.
   [GitHub Release assets](https://docs.github.com/en/rest/releases/assets#upload-a-release-asset).

## Evidence retention

Verification jobs retain compatibility reports, publication manifests, fresh-
consumer evidence, JUnit XML, PostgreSQL evidence, the CycloneDX SBOM, its
checksum, and the Docker scope decision. A manually executed publication job
also retains normalized publication checksums, the append-only progress report,
and JSON/text publication receipts. The receipt records the exact fork version,
source commit/ref, pipeline, repository URL, publication-manifest SHA-256,
47-coordinate count, and publication time. It contains no credentials and must
be preserved for the later GitLab Release. Credentials, settings files, private
keys, and environment dumps are never archived.

## Release procedure

Before step 1, merge only after the pipeline released by `pipeline:start`
passes for the latest MR commit and review succeeds; protect
`development`; configure the exact targeted duplicate policy and protected
read-only `GITLAB_API_TOKEN`; and require the protected `development` pipeline,
including `fork:dependency-scan`, to pass.

1. Manually publish the 47 Maven artifacts from the protected `development`
   commit.
2. Preserve the publication receipt and its exact source SHA.
3. Switch the separate UniBPM consumer BOM/version to the published version.
4. Verify the consumer dependency tree.
5. Build the consumer.
6. Verify PostgreSQL 16 and Camunda schema invariance.
7. Build and scan the actual custom Spring Boot Jib runtime image.
8. Update the existing Compose/Helm deployment definitions.
9. Deploy and smoke-test dev.
10. Deploy and smoke-test stage.
11. Create the final release tag on the exact published fork commit.
12. On the protected tag pipeline, wait for `release:central-prepare` to validate
    and archive the verified public Maven bundle. Follow the Maven Central
    procedure above and preserve the publication receipt. Run the jobs for any
    additional channels configured for that pipeline.
13. Prepare the GitLab Release and attach the release evidence.

The release maintainer performs steps 3–13.

## Standalone Run build and verification

`fork:maven-verify` also builds `:camunda-bpm-run` and `:camunda-bpm-run-4` with
tests enabled and retains their ZIP/TAR.GZ in `distro/run/distro/target` and
`distro/run-4/distro/target` as pipeline artifacts for seven days.
The Boot 3 security module also runs its OAuth2 integration tests during normal
`verify`; the upstream profile that skips unit tests is not required.
`fork:camunda-run` consumes those exact archives with its Maven cache disabled.
It runs the packaged smoke on Java 17 and 21 for Run 3 and on Java 17 through 27
for Run 4. The job uses the image's JDK 17 and verifies the SHA-256 of the
Temurin GA runtimes it downloads for the other Java versions. Reports are in
`build/reports/camunda-run/boot-<line>-java-<major>/`. The smoke checks archive layout,
Boot/Framework/Tomcat versions, Webapp login, REST
process/task operations, a JavaScript task using a Java class, JSON/XML variables,
H2 restart persistence, Basic auth,
REST-only with unconfigured OAuth2, the login redirect with a registered OAuth2
client, and Webapps with the Invoice example.
JUnit, server logs, library inventory and archive checksum are retained for
14 days. Both Maven release jobs require this gate. Configure the GitLab artifact
size limit for the runtime publication inputs, all four Run archives (ZIP and
TAR.GZ for each Boot line), and the extra public Maven ZIP on protected release tags.

The Maven publication SBOM remains scoped to its 47 coordinates; it must not be
presented as a complete Run distribution SBOM. Run adds LDAP, Connect, XML,
scripting and optional OAuth2 libraries. Archive verification inventories the
packaged JARs; project release acceptance must scan the selected Run deployment,
including JDBC drivers and any userlib extensions. See [BUILDING.md](BUILDING.md).
