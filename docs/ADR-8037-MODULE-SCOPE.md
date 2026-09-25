# ADR-8037: First UniBPM fork module scope

- Status: Accepted for `7.24.0-unibpm.1`
- Date: 2026-08-06
- Baseline: Camunda Platform `7.24.0`, commit `2d8b7ed86ba912991613a99eea25ce7c486604d9`

## Context

The preliminary scope assumed that Camunda Run, Connect, Spin, app-server distributions, and unused integration modules could all be excluded from the UniBPM fork release. That assumption was tested against the actual UniBPM consumer rather than inferred from the upstream distribution layout.

The consumer audit established that production is a custom Spring Boot application in the separate UniBPM repository. Its image is assembled there with Jib. It embeds the engine, Spring Boot integration, Jakarta REST, Jakarta Webapps, Cockpit, Admin, combined Webapp resources containing Tasklist, and explicit Spin JSON support. It does not launch Camunda Run.

The consumer directly declares `camunda-spin-dataformat-json-jackson` and `camunda-engine-plugin-spin`, and it uses JSON object-variable serialization. Spin core and the Scala FEEL bridge are also present on that dependency path. Therefore, the preliminary conclusion that Spin was unused was incorrect.

Connect is different. The consumer does not directly declare Connect. Upstream's core Spring Boot starter retains an optional Connect engine-plugin dependency, but Maven optional dependencies do not propagate to downstream consumers. The declaration remains byte-for-byte equivalent apart from internal fork versioning because changing it is outside this release's compatibility scope. Connect is absent from both the supported BOM and publication allowlist.

## Decision

The first release separates three concerns:

1. **Source retention:** all imported modules remain in the repository.
2. **Supported verification:** Maven builds the six roots in `ci/maven-verify-roots.txt` with `-am`, allowing additional source-donor and test modules into the verification reactor.
3. **Publication:** only the exact 24 runtime artifacts and 13 supporting POM artifacts in `ci/maven-publication-allowlist.txt` may be uploaded.

Physical deletion is deferred. Removing modules now would make rebases and security backports harder, obscure upstream provenance, and create a much larger compatibility risk without reducing the allowlisted publication surface. Retained modules are not an assertion of support.

Camunda Run is not added to the runtime because UniBPM already owns application assembly, configuration, and container creation in its consumer repository. Publishing Run or app-server distributions would create a second, unused deployment model.

Spin JSON, Spin core, and the Spin engine plugin are supported and publishable. Spin XML/all-formats artifacts may be built as test/source-donor dependencies but are not publishable.

Connect, CDI, Java EE/EJB, WildFly, WildFly 26, JBoss, standalone Tomcat distributions, Quarkus, Camunda Run, official External Task clients, examples, QA projects, test utilities, legacy Javax REST/Webapps, and Enterprise Edition artifacts remain in source but are excluded from the supported publication surface.

The second fork release extends this decision with the separate Boot 4 line
in [ADR-SPRING-BOOT-4.md](ADR-SPRING-BOOT-4.md). The counts and unchanged-dependency
statements below describe the original first-release decision.

## Compatibility surface

The first UniBPM fork release preserves Camunda Platform 7.24.0
compatibility for the Maven artifacts, APIs, REST contracts, Webapps,
serialization formats and database schema used by the UniBPM runtime.

Concretely, the supported surface is the 24 runtime coordinates in the allowlist, including the `classes` JAR classifier of `camunda-webapp-jakarta` and `camunda-webapp-webjar`. It includes existing `org.camunda.*` Java packages, public APIs used through those artifacts, Jakarta REST paths and DTO contracts, BPMN/DMN namespaces, serialization formats, and the unchanged Camunda 7.24.0 database schema and `ACT_*` structures.

The earlier 23-coordinate assumption was incomplete: the upstream `camunda-bpm-spring-boot-starter-webapp` has a non-optional compile dependency on `org.camunda.bpm.webapp:camunda-webapp-webjar`. The Webjar packages the embedded Webapp static resources required by UniBPM. Its published parent (`camunda-parent`) and its only propagating fork dependency (`camunda-webapp-jakarta:jar:classes`) are already in the approved closure, so adding it requires no additional supporting POM or runtime coordinate. The Jakarta WAR used to build the Webjar remains build-only and is not published.

No compatibility claim is made for unpublished app-server distributions,
excluded integrations, or Enterprise Edition artifacts. PostgreSQL 16 is a
separate operational compatibility claim governed by the mandatory real
`fork:postgresql16` integration job; it does not expand the Maven publication
surface decided here.

## Consequences

- The consumer receives a small, explicit BOM instead of the broad upstream BOM.
- Each allowlisted root POM that previously imported the unpublished internal-dependencies catalog now carries that complete upstream 7.24.0 constraint catalog locally. The global parent retains only the shared constraints required by the reduced reactor, so it does not override child BOMs such as Spring Boot. No third-party version is upgraded.
- Additional modules in a successful `-am` reactor do not become publishable.
- The main `camunda-webapp-jakarta` WAR is excluded. Its `classes` JAR and the derived Webjar are supported.
- Publication requires an exact manifest and explicit file-by-file upload from
  a protected `development` commit before consumer migration. The non-secret
  receipt binds the later final tag to that exact source commit; tag pipelines
  never publish Maven again.
- Any future need to remove optional Connect metadata, add a coordinate, publish a distribution, or change the compatibility surface requires a new architectural decision.

## Subsequent distribution extension (2026-09-22)

The original UniBPM consumer architecture above remains unchanged. A separate
Boot 3 and Boot 4 Camunda BPM Run ZIP/TAR.GZ are now built for other projects. This extends
the standalone distribution scope, without publishing its internal modules as
Maven libraries or adding a Docker image. See [BUILDING.md](BUILDING.md) and the
[Boot 4 decision follow-up](ADR-SPRING-BOOT-4.md#follow-up-restore-standalone-run-2026-09-22).
