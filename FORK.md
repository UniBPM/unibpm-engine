# UniBPM Camunda Platform 7 fork

This repository is the UniBPM-maintained fork of Camunda Platform 7. The fork is based on the immutable Camunda `7.24.0` tag at commit `2d8b7ed86ba912991613a99eea25ce7c486604d9`.

The UniBPM fork preserves Camunda Platform 7.24.0
compatibility for the Maven artifacts, APIs, REST contracts, Webapps,
serialization formats and database schema used by the UniBPM runtime.

The fork retains the imported Git history. The [internal allowlist](ci/maven-publication-allowlist.txt)
and [public coordinate map](ci/public-maven-coordinate-map.txt) define the Maven publication
scope. See the [module scope](docs/MODULE-SCOPE.md) for the supported build.

The UniBPM runtime is a custom Spring Boot application built in the consumer repository. It embeds the process engine, Spring Boot integration, Jakarta REST, Jakarta Webapps, Cockpit, Admin, combined Tasklist resources, and Spin JSON serialization. The supported publication surface includes both the Jakarta Webapp classes JAR and the Webjar required by the upstream Spring Boot Webapp starter. Camunda Run is not the production runtime.

UniBPM Engine Run 4 provides REST, Webapps, optional OAuth2 and Invoice as
ZIP and TAR.GZ archives. GitHub Releases receives the archives tested by CI.
[Build and local launch guide](docs/BUILDING.md).

See:

- [`docs/ADR-8037-MODULE-SCOPE.md`](docs/ADR-8037-MODULE-SCOPE.md) for the architectural decision and audit evidence;
- [`docs/MODULE-SCOPE.md`](docs/MODULE-SCOPE.md) for source, build, and support boundaries;
- [`docs/PUBLICATION-SCOPE.md`](docs/PUBLICATION-SCOPE.md) for the exact publication policy;
- [`docs/VERSIONING.md`](docs/VERSIONING.md) for the fork versioning rules;
- [`docs/MAVEN-PUBLICATION.md`](docs/MAVEN-PUBLICATION.md) for the future protected release procedure.

This preparation does not publish Maven artifacts or Docker images. Maven
publication is a later manual action from the protected `development` commit,
after all fork gates pass and before the separate consumer migration. PostgreSQL
16 compatibility is claimed only when the mandatory real `fork:postgresql16`
GitLab service job succeeds for the reviewed commit; local preparation alone is
not evidence.

## Test infrastructure deviations

The Connect HTTP and SOAP WireMock tests use WireMock 1.58 dynamic HTTP ports instead of the upstream fixed port `51234`. Test request URLs read the port selected by the running `WireMockRule`. This test-only isolation avoids collisions with other processes or concurrent test runs and does not change Connect production behavior or the publication surface.

The future protected-`development` publication job requires GitLab server-side
Maven duplicate rejection for all packages in the internal allowlist.
For the shared `reunico` group, the required setting is **Allow duplicates ON**
with the exception `7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+`; GitLab then rejects duplicates
for the UniBPM release family while preserving duplicate behavior for unrelated
Maven projects. The caller requires `SAFE_TARGETED_IMMUTABLE` through GitLab
GraphQL immediately before upload and fails closed for unsafe, partial,
ambiguous, or unknown policies. Publication is still a multi-file, non-atomic
client operation; authenticated preflight, checksums, readback, receipt, and
resume controls are defence-in-depth around the mandatory server policy. The
later final tag points to the approved release commit and runs the public release checks.

`fork:dependency-scan` scans the dependency inventory with pinned OSV-Scanner
2.4.0. Protected public release tags enforce the policy for Maven, Run 4 and
Webapps. The [maintainer runbook](docs/GITLAB-CI-RELEASE.md) describes the
scan gates and the public release jobs.

See the [migration guide](docs/SPRING-BOOT-4-MIGRATION.md) and
[architecture decision](docs/ADR-SPRING-BOOT-4.md) for the supported Spring stack.
