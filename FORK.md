# UniBPM Camunda Platform 7 fork

This repository is the UniBPM-maintained fork of Camunda Platform 7. The fork is based on the immutable Camunda `7.24.0` tag at commit `2d8b7ed86ba912991613a99eea25ce7c486604d9` and is versioned `7.24.0-unibpm.2`.

The UniBPM fork preserves Camunda Platform 7.24.0
compatibility for the Maven artifacts, APIs, REST contracts, Webapps,
serialization formats and database schema used by the UniBPM runtime.

The fork retains the complete imported source tree and Git history. Support and publication are narrower than source retention: only the 29 runtime artifacts and 14 supporting POMs in [`ci/maven-publication-allowlist.txt`](ci/maven-publication-allowlist.txt), 43 coordinates total, may be published to the Maven registry. App-server distributions and other excluded modules remain available as source donors but are neither supported nor publishable by this release.

The UniBPM runtime is a custom Spring Boot application built in the consumer repository. It embeds the process engine, Spring Boot integration, Jakarta REST, Jakarta Webapps, Cockpit, Admin, combined Tasklist resources, and Spin JSON serialization. The supported publication surface includes both the Jakarta Webapp classes JAR and the Webjar required by the upstream Spring Boot Webapp starter. Camunda Run is not the production runtime.

Camunda BPM Run for Boot 3 and Boot 4 is additionally built as standalone
ZIP/TAR.GZ distributions from `distro/run` and `distro/run-4`. Boot 4 is the
default; `--boot 3` selects Boot 3. Both reuse the shared Run sources and provide
REST, Webapps, optional OAuth2 and the Invoice example. Their internal modules
are not added to the Maven publication allowlist. See the
[build and local launch guide](docs/BUILDING.md).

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
Maven duplicate rejection for the complete 43-coordinate publication surface.
For the shared `reunico` group, the required setting is **Allow duplicates ON**
with the exception `7\.24\.0-unibpm\.[0-9]+`; GitLab then rejects duplicates
for the UniBPM release family while preserving duplicate behavior for unrelated
Maven projects. The caller requires `SAFE_TARGETED_IMMUTABLE` through GitLab
GraphQL immediately before upload and fails closed for unsafe, partial,
ambiguous, or unknown policies. Publication is still a multi-file, non-atomic
client operation; authenticated preflight, checksums, readback, receipt, and
resume controls are defence-in-depth around the mandatory server policy. The
later final tag points to the receipt SHA and its pipeline performs no Maven
write.

`fork:dependency-scan` scans the **FORK PUBLICATION DEPENDENCY-EXPOSURE SBOM**
with pinned OSV-Scanner 2.4.0. Valid findings are reported without inventing a
first-release severity threshold; scanner/integrity/input/network failures fail
closed. This SBOM is not the deployed UniBPM image. The actual runtime is the
custom consumer Spring Boot application assembled with Jib, so Jib image,
Compose/Helm, dev, and stage validation remain pending consumer-stage work.

Spring Boot 4 is a separate starter line; see [migration instructions](docs/SPRING-BOOT-4-MIGRATION.md) and [the architecture decision](docs/ADR-SPRING-BOOT-4.md). Boot 3 dependency versions remain unchanged.
