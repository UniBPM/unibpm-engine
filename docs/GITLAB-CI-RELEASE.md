# GitLab CI and protected release runbook

This runbook applies to releases of `reunico/unibpm-engine`.
The pipeline verifies the accepted 31-runtime-artifact, 16-supporting-
POM, 47-coordinate internal Maven surface and the Run 4 distribution.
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

After the MR is merged, create a pipeline on protected `development` with
`UNIBPM_PREPARE_RELEASE_CANDIDATE=true` and play `pipeline:start`. This opens
the manual `release:maven-publish` job after verification, dependency scanning,
and `release:maven-policy` succeed. The publisher checks the protected ref,
checkout and candidate again and serializes publication with a resource group.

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
third-party downloads only. `fork:maven-verify` writes the cache and other
jobs can read it. Targets and staged fork artifacts are not cached.

To confirm cache sharing on `stage`, compare two successful jobs on the same
ref on different pods. Check for an upload to the shared cache server in the
first job and a successful extraction in the second. Compare cache transfer
and Maven times. Keep the protected cache keys separate. An approved internal CI
image with Java 17, Git and Python 3 can avoid repeated package installations
through the existing bootstrap's tool checks. Keep release and signing tools
available to the jobs that use them.

After `fork:maven-verify` succeeds, a helper packages exactly the 31 allowlisted
runtime build outputs and records their SHA-256 values. Downstream fresh-
consumer and SBOM jobs accept only that exact archive membership and verify
every digest before restoring it.

`fork:fresh-consumer` then uses temporary staging, bootstrap, and consumer Maven
repositories created by `scripts/test-publication-consumer.sh`. Its cache is
disabled, so the shared runner cache cannot provide any fork artifact. The
temporary consumer verifies the 47 allowlisted reactor outputs, the complete
31-coordinate runtime inventory for the Boot 4 application, the Webjar-to-Jakarta-classes
path, and the absence of excluded fork modules or upstream fork versions.

The job also runs both Clirr checks for the engine, BPMN, CMMN, and DMN models,
and the DMN engine against Camunda `7.24.0`. It uses the original baseline JARs
and their non-test dependencies. The restrictive control removes
`ExternalTaskQuery.matchVariableNamesIgnoreCase()` from a temporary copy and
requires Clirr to report the removal as error `7002`. A missing comparison
fails the job. The reports and input hashes
are available under `build/reports/clirr/`. Retry `fork:fresh-consumer` while
the verified `fork:maven-verify` artifacts are available.

Candidate and protected `7.25.x` tag pipelines test the staged Maven ZIP with
Sources and Javadoc. `fork:fresh-consumer` first resolves the Jakarta Webapp
from the GitLab layout with an empty Maven cache, then resolves it with both
repository orders using that cache. The consumer imports the shared BOM and
declares the Webapp without a version or classifier. The job also tests the
embedded engine and both Spring Boot 4 integration paths and records the ZIP's
SHA-256. Public test reports and dependency trees are available under
`build/reports/public-maven-consumers/`.

`release:maven-publish` validates the commit, ZIP, consumer and scan evidence,
then publishes the shared POMs and JARs from that ZIP and the GitLab-only POMs.
`release:central-prepare` checks the same evidence in the tag pipeline and
compares each shared POM and JAR against GitLab before retaining the ZIP.

## PostgreSQL 16 gate

For a protected `7.25.x` tag, `fork:postgresql16` first looks for a successful
PostgreSQL 16 job in a `development` pipeline of the same commit. It uses the
existing protected `GITLAB_API_TOKEN` to verify the pipeline, the PostgreSQL 16
and Maven policy jobs, and the original PostgreSQL report. The job saves the
report with the source pipeline and job IDs. It runs the full tests when GitLab
cannot provide matching verification evidence, including when the report has expired.

The full test path uses an ephemeral `postgres:16` service with trust
authentication limited to the isolated CI service network. It does not use a
password or contact an external database. Before Maven starts, `psql` queries
`server_version` and `server_version_num`; any major other than 16 fails.

The job reuses the upstream engine's `database,postgresql` Maven profiles and
runs the `unibpm-engine` verification reactor with its existing PostgreSQL JDBC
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

`fork:fresh-consumer` generates CycloneDX 1.6 JSON from the Boot 4 consumer
graph during the consumer run and adds the libraries embedded in MyBatis.
`fork:sbom` accepts the successful consumer's bundle and validates the input
checksums before passing the SBOMs and public ZIP to dependency scanning.
It validates that all 31 supported fork
runtime coordinates appear in the reactor inventory at the version selected by
the manifest, including the Jakarta Webapp reactor attachment with the
`classes` classifier. The release dependency scan uses the staged Maven
inventory, where Webapp is the primary JAR.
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
the binary. The public Maven gate uses
`build/reports/unibpm-public-maven-sbom.cdx.json` from `fork:fresh-consumer`.
It inventories compile and runtime dependencies from the embedded, Boot 4 BOM
and Boot 4 parent consumers of the public ZIP. It also reads the embedded
libraries from the staged MyBatis JAR. CI checks the fork coordinates against
the shared and Boot 4 entries in the public coordinate map. The scan validates
a non-zero Maven component universe and retains the complete JSON result plus a
summary containing scanner version, scan time, SBOM path, component count, and
Critical/High/Medium/Low/Unknown counts. The build job also extracts
`build/reports/unibpm-run-4-sbom.cdx.json` from the packaged Run 4 ZIP using
packaged Maven metadata and the build's resolved Maven cache. The Run inventory
includes the HTTP and SOAP Connect libraries and records the ZIP SHA-256.

The build also retains `webapp-dependencies.cdx.json` from the installed
production npm dependencies. In candidate pipelines on protected `development`
and on protected release tags, the dependency-scan job downloads the
public Maven and npm advisory databases and
matches them offline against the Run and Webapp inventories. Reports are kept
under `build/reports/run-4-dependency-scan/` and
`build/reports/webapp-dependency-scan/`. Match the reported package
versions against the backports applied to the Webapp bundle when reviewing
findings. [OSV-Scanner offline mode](https://google.github.io/osv-scanner/usage/offline-mode/).

On regular branch and MR pipelines the internal Maven inventory is scanned
for internal diagnostics under `build/reports/internal-dependency-scan/`.
Operational errors in that scan fail the job. Its findings remain visible in
the report.

The dependency scan gates the public Maven, Run 4 and Webapp inventories.
Candidate and tag jobs fail if any of them blocks the release.
GitLab retains the raw OSV JSON, the summary and the
`fork-dependency-scan-triage.json` report for each completed scan.
The job checks that all inputs are from the same verified build. Before
allowing publication, `release:maven-publish` and `release:central-prepare`
check the successful scan reports against the verified public Maven ZIP digest.

| Result | Release action |
| --- | --- |
| Critical | Block publication |
| High | Block publication unless a current, approved exception matches the finding |
| Medium | Register a defect using the advisory and package identity in the triage report |
| Low | Retain in the report for information |
| Unknown severity or scan error | Block publication pending classification or a successful scan |

The wrapper treats OSV exit `0` as clean and exit `1` as findings when
the severity groups cover every reported advisory. Both codes require an
error-free scan. The error-only log can reveal a partial scan even when OSV
returns `1`. The wrapper also checks the scanner SHA-256, SBOM, raw result and
exit status. An additional severity vector that OSV did not score is reported
as Unknown unless a Critical rating is already known. OSV runs with the
repository's [scan configuration](../ci/osv-release-scan.toml)
so the raw findings remain available for review. [OSV return codes](https://google.github.io/osv-scanner/output/#return-codes).

Use the [exception registry](../ci/dependency-scan-exceptions.json) for
formally approved High findings. Each entry records the exact `scope`
(`maven`, `run4` or `webapp`), `ecosystem` (`maven` or `npm`),
`package` (Maven `groupId:artifactId` or npm name), `version` and
`advisory` (CVE, or GHSA if no CVE is assigned). Record a `reason`, an
`approval` reference and an `expires` date in UTC in `YYYY-MM-DD` format.
Proposed entries use `null` for both fields and grant no exception.
For `kind: backport`, also give the applied `patch` path in the repository,
its `patchSha256`, and the `verification` test of the shipped code.
Use `kind: risk-acceptance` for
an explicit decision to accept the residual risk temporarily.

After reviewing the candidate's artifacts, set the protected
`DEPENDENCY_SCAN_EXCEPTION_APPROVAL` CI variable to
`<candidate-commit-SHA>:<registry-SHA-256>`. The approval must match the
checked-out commit and registry bytes on a protected ref. The approval should
refer to the tested patch and release evidence.
Register the Medium findings marked `REGISTER_DEFECT` and record their
references in release review.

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
be offered. The release caller accepts only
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

Verify the `com.unibpm.engine` namespace or its parent in
[Central Portal](https://central.sonatype.org/register/namespace/).
Restrict the release environments to authorized maintainers. Scope new
protected variables to the jobs' environments as shown below. Existing
protected variables in the default `*` scope are also available. Disable
expansion for credentials and keep debug tracing disabled.

| Scope | Variable | Value |
| --- | --- | --- |
| `*` | `PUBLIC_SOURCE_GITHUB_URL` | Public HTTPS project URL without `.git`, used in generated Maven POMs |
| `public-sources` | `PUBLIC_SOURCE_APPROVED_TAG_OBJECT` | Full output of `git rev-parse refs/tags/<version>` after reviewing the tag, its commit for GitHub `main`, and the reachable history |
| `public-sources` | `PUBLIC_SOURCE_GITHUB_TOKEN` | Masked GitHub token scoped to the public repository, with Contents write access and Workflows write access when publishing workflow files |
| `public-maven-signing` | `GPG_PRIVATE_KEY` | File variable containing the exported secret signing key |
| `public-maven-signing` | `GPG_KEY_FINGERPRINT`, `MAVEN_GPG_PASSPHRASE` | Full fingerprint and masked passphrase for an encrypted key |
| `maven-central` | `MAVEN_CENTRAL_USERNAME`, `MAVEN_CENTRAL_PASSWORD` | Masked Central Portal user token pair |

To prepare a candidate once, create a pipeline on the protected `development`
branch with the pipeline variable `UNIBPM_PREPARE_RELEASE_CANDIDATE=true`.
Start it with `pipeline:start` and wait for `release:maven-policy` to pass.
The Maven job does a full verification with Sources and Javadoc and
retains the unsigned public ZIP, Run archives, inventories and build evidence.
Play `release:maven-publish` and retain the publication receipt before tagging.

After GitLab Maven publication and dev/stage smoke tests, protect the release
tag matching the Maven version and tag the exact verified commit. Play
`pipeline:start` on the protected `7.25.x` tag. The read-only
`release:central-preflight` job checks runner connectivity and acceptance of the
Central Portal token during validation, before the Maven reactor starts.
Central checks the namespace and bundle when it receives the ZIP.

`release:maven-publish` retains the exact Maven ZIP, Run archives, inventories
and build evidence for one year alongside the receipt. On the tag,
`fork:maven-verify` uses the existing protected `GITLAB_API_TOKEN` to find
that successful job for the same commit and to verify the retained artifacts
against the receipt and candidate manifest. The input manifest records the
tag pipeline, the original build, policy and publish job IDs, and the original
manifest checksum. If this evidence is missing, the tag stops before a Maven
build. Restore the original publication artifacts to resume the release.

`fork:fresh-consumer` uses the unsigned public ZIP as a Maven repository for
the embedded engine, Spring Boot 4 BOM and Spring Boot 4 parent. It verifies that
consumers resolve UniBPM JARs and POMs from the ZIP with one engine on the
classpath. After verification and security checks pass, `release:central-prepare`
checks the build and ZIP digests and downloads every shared POM and JAR from
GitLab with `CI_JOB_TOKEN` to compare SHA-256. A missing or different file stops
the release. Use the already-published candidate artifacts to resume a release.

Merge request pipelines stage the same public runtime coordinates locally and
run the consumer tests, the extension probes and the Enforcer negative
control. The public release bundle includes the documentation JARs and the
tag pipeline binds its consumer, Run smoke and security checks to the
artifacts selected for publication.

1. Review the tagged tree, its entire reachable Git history and the verified
   ZIP for public disclosure. Include deleted files, commit and tag messages,
   source JARs and generated POMs. The POMs use the public GitHub project URL
   and version tag as SCM metadata. If the branch history is unsuitable for
   disclosure, prepare a candidate based on public upstream history and run
   the release checks against that candidate's exact commit.
2. Record the approved tag object in `PUBLIC_SOURCE_APPROVED_TAG_OBJECT`.
   Play `release:public-sources`. It pushes the exact tag object and advances
   GitHub `main` to the same commit using an atomic, fast-forward push.
   GitHub must allow that branch update. The job verifies both refs
   anonymously and retains `public-source-publication.json`.
3. Play `release:public-maven-sign` after public access to the tag is verified.
   Keep its manifest and ZIP together in GitLab.
4. Play `release:central-publish` to submit the signed ZIP for automatic
   publication and save `maven-central-upload.json`. The automatic
   `release:central-verify` job checks that receipt against the signed ZIP and the
   current tag, commit and pipeline. It polls the deployment and verifies the
   public JARs, POMs and signatures against the ZIP after Central reports
   `PUBLISHED`. Keep both receipts.
5. After `release:public-sources`, play `release:public-run`. The job checks
   both ZIP and TAR.GZ against the successful Java 17–27 smoke reports and
   matches the Run ZIP and Webapp inventories with the dependency scan evidence.
   It uploads the archives, `SHA256SUMS` and the tagged release notes to
   GitHub Releases, and verifies all four downloads anonymously.
   Retain `public-run-publication.json`. A retry can complete a draft
   with matching notes and asset checksums. It retries an expected empty asset
   left in the draft by an interrupted upload.

The Central jobs report whether a request failed during upload, status polling,
or anonymous download. Publisher API HTTP failures include a troubleshooting
hint and the Cloudflare request ID when available. When Central marks a deployment
`FAILED`, the log shows up to 20 validation messages with the affected Maven
coordinates. The job retains the sanitized messages in `validationErrors` in
`build/reports/maven-central-publication.json`. Use the deployment ID to inspect
the complete error in Central Portal.

If verification stops after a successful upload, retry `release:central-verify`
on the same pipeline with the original signing artifact and upload receipt.
If the upload stopped before saving its receipt, look for the deployment name
from the job log in Central Portal. Pass the existing ID as
`MAVEN_CENTRAL_DEPLOYMENT_ID` when retrying `release:central-publish`.
The job records that ID for automatic verification. Use `release:central-status`
with the ID for a status check after the signing or upload artifacts expire.

## Evidence retention

Verification jobs retain compatibility reports, publication manifests, fresh-
consumer evidence, JUnit XML, PostgreSQL evidence, the CycloneDX SBOM, its
checksum, and the Docker scope decision. A manually executed publication job
also retains normalized publication checksums, the append-only progress report,
and JSON/text publication receipts. The receipt records the exact fork version,
source commit/ref, pipeline, repository URL, publication-manifest and candidate ZIP SHA-256,
47-coordinate count, and publication time. It contains no credentials and must
be preserved for the later GitLab Release. Credentials, settings files, private
keys, and environment dumps are never archived.

## Release procedure

Before step 1, merge only after the pipeline released by `pipeline:start`
passes for the latest MR commit and review succeeds; protect
`development`; configure the exact targeted duplicate policy and protected
read-only `GITLAB_API_TOKEN`; and require the protected `development` pipeline,
including `fork:dependency-scan`, to pass.

1. Manually publish the 47 Maven coordinates from the protected
   `development` pipeline with `UNIBPM_PREPARE_RELEASE_CANDIDATE=true`.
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
    and archive the verified public Maven bundle. Approve the audited tag and
    verify public access on GitHub before signing and publishing to Central.
    Preserve the source and Maven publication receipts.
13. Prepare the GitLab Release and attach the release evidence.

The release maintainer performs steps 3–13.

## Standalone Run build and verification

`fork:maven-verify` builds `:camunda-bpm-run-4` with tests enabled and
retains its ZIP and TAR.GZ under `distro/run-4/distro/target` for seven days.
`fork:camunda-run` exercises both archives on Java 17–27. The job uses the
image's JDK 17 and verifies the SHA-256 of downloaded Temurin GA runtimes.
Reports are in `build/reports/camunda-run/boot-4-java-<major>/`. The smoke checks archive layout,
Boot/Framework/Tomcat versions, Webapp login, REST
process/task operations, a JavaScript task using a Java class, JSON/XML variables,
H2 restart persistence, Basic auth,
REST-only with unconfigured OAuth2, the login redirect with a registered OAuth2
client, and Webapps with the Invoice example.
JUnit, server logs, library inventory and archive checksum are retained for
14 days. Both Maven release jobs require this gate. Configure the GitLab artifact
size limit for the runtime publication inputs, both Run archives and the
public Maven ZIP on protected release tags.

The Run distribution has its own SBOM for packaged components, including
LDAP, Connect, Spin XML, scripting and optional OAuth2 libraries. Archive verification inventories the
packaged JARs; project release acceptance must scan the selected Run deployment,
including JDBC drivers and any userlib extensions. See [BUILDING.md](BUILDING.md).
