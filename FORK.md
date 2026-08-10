# UniBPM Camunda Platform 7 fork

This repository is the UniBPM-maintained fork of Camunda Platform 7. The first fork release is based on the immutable Camunda `7.24.0` tag at commit `2d8b7ed86ba912991613a99eea25ce7c486604d9` and is versioned `7.24.0-unibpm.1`.

The first UniBPM fork release preserves Camunda Platform 7.24.0
compatibility for the Maven artifacts, APIs, REST contracts, Webapps,
serialization formats and database schema used by the UniBPM runtime.

The fork retains the complete imported source tree and Git history. Support and publication are narrower than source retention: only the artifacts in [`ci/maven-publication-allowlist.txt`](ci/maven-publication-allowlist.txt) may be published. App-server distributions and other excluded modules remain available as source donors but are neither supported nor publishable by this release.

The UniBPM runtime is a custom Spring Boot application built in the consumer repository. It embeds the process engine, Spring Boot integration, Jakarta REST, Jakarta Webapps, Cockpit, Admin, combined Tasklist resources, and Spin JSON serialization. The supported publication surface includes both the Jakarta Webapp classes JAR and the Webjar required by the upstream Spring Boot Webapp starter. Camunda Run is not the production runtime.

See:

- [`docs/ADR-8037-MODULE-SCOPE.md`](docs/ADR-8037-MODULE-SCOPE.md) for the architectural decision and audit evidence;
- [`docs/MODULE-SCOPE.md`](docs/MODULE-SCOPE.md) for source, build, and support boundaries;
- [`docs/PUBLICATION-SCOPE.md`](docs/PUBLICATION-SCOPE.md) for the exact publication policy;
- [`docs/VERSIONING.md`](docs/VERSIONING.md) for the fork versioning rules;
- [`docs/MAVEN-PUBLICATION.md`](docs/MAVEN-PUBLICATION.md) for the future protected release procedure.

This preparation does not publish Maven artifacts or Docker images and does not claim PostgreSQL 16 compatibility.
