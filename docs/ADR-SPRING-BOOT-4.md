# ADR: separate Spring Boot 4 integration

Status: accepted for implementation on 2026-09-18.

## Context

UniBPM needs Spring Boot 4 for its embedded engine application. The existing
Boot 3 users must remain supported. The upstream baseline and the engine's
database, REST and serialization contracts remain Camunda 7.24.0.

This decision extends ADR-8037-MODULE-SCOPE. Its
source retention, immutable upstream baseline, publication controls and
excluded integrations remain in force for Maven publication. The subsequent
Run distribution extension is described below.

## Decision

Add `camunda-engine-spring-7` and four separate starters:
`camunda-bpm-spring-boot-starter-4`, `…-4-rest`, `…-4-webapp-core`, `…-4-webapp`.
Their parent is `camunda-bpm-spring-boot-4-starter-root`.
The opt-in `camunda-platform-7-keycloak-spring-7` extension reuses this parent
and adds the community Keycloak identity provider compiled against Spring 7.
It is not a transitive dependency of the starters or a bundled Run module.
The resulting publication is exactly 30 runtime artifacts and 16 supporting
POMs. The Boot 4 test helper is build-only. No Run, security starter, External
Task client, Connect, CDI, XML Spin or application-server coordinate is added
to the public Maven surface.

Boot 4 uses 4.1.2 dependency management, including Framework 7.0.10 and Jackson
2 compatibility through `spring-boot-jackson2`. Jakarta EE 11 supplies APIs
not managed by Boot. Boot 3 keeps its existing 3.5.5 / Framework 6.2.10 baseline.
Consumers select exactly one starter line. Boot 4 uses the public
`camunda-bom-spring-boot-4`, which imports the supported fork catalogue and
Boot 4.1.2 and directly manages Tomcat 11.0.27 and the fixed HTTP transport
(HttpClient 5.6.5, HttpCore 5.4.4). The starter parent imports the same platform.
Consumers need no copied overrides. A separately retained Boot BOM must follow
this platform import; explicit application management still has Maven precedence.
Applications that inherit the Boot starter parent use the public
`camunda-spring-boot-4-parent` instead. It retains Boot build defaults, imports
the platform BOM and overrides Boot's HTTP/Tomcat version properties; otherwise
inherited dependency management takes precedence over an imported BOM. The fresh
consumer checks both supported variants and rejects an explicitly downgraded
Tomcat property inherited from the original Boot parent, independently of Boot's defaults.
Both lines expose `org.camunda.*` APIs. The shared fork BOM's runtime catalogue
and public Boot 3 dependency-management contract remain unchanged.
Run 3 alone overrides the same seven Tomcat coordinates to 10.1.60 in
`distro/run/pom.xml`; its archive is verified separately from public consumers.
Publication consumers verify resolved Tomcat versions for both lines.

Spring 7 reuses the existing Spring engine source with the existing Jakarta
transformer. Boot 4 reuses shared starter production/test source, excluding
the explicitly maintained overrides for relocated APIs. The public CIB seven
[PR #287](https://github.com/cibseven/cibseven/pull/287) and release v2.2.0
informed this structure. New overrides are derived from this fork's own
Camunda source; the CIB frontend and Enterprise implementation are not imported.
Original source license headers are retained.

The old-module third-party version check permits only the exact Run 3 Tomcat
overrides above; all other existing declarations are compared with upstream.
New-module dependency declarations must exactly match `ci/spring-boot-4-dependencies.json`. Changes
to that file require review alongside the corresponding POM changes. This
policy governs explicit declarations; dependency trees and runtime tests
verify the effective classpath supplied by the imported BOMs.

New fork-owned modules participate in the same parent/dependency publication
closure checks as legacy modules. The package compatibility gate preserves
all baseline packages and checks new overrides against their original source.
SQL resources, BPMN/DMN namespaces and REST contracts remain unchanged.

## Verification and release

The verification reactor includes both starter lines. Boot 4 runs existing
unit and integration tests, with adaptations for moved Boot APIs, test HTTP
client configuration, error properties and JSON field order.

Publication verification stages only the 46 allowlisted coordinates and uses
separate empty Maven caches for Boot 3 and Boot 4 applications. Both execute
the same application test: engine startup, Spin JSON persistence, transaction
rollback and REQUIRES_NEW, async job execution, task history, REST, health,
Webapp HTML and authenticated login. A missing test fails the build. Separate minimal consumers check startup
without web, JPA, Actuator or Spin classes.

The release SBOM is the union of separately resolved deployment variants;
it is not the classpath of one application. Dependency scanning therefore sees
both Framework lines and their dependencies. The component identities and
dependency references are checked during the merge.

The PostgreSQL 16 CI job retains the engine persistence suite and additionally
executes the Boot 4 application test against its ephemeral database. The
application's actual security extensions, deployment environment and Jib image
remain consumer-repository acceptance work.

Release version 1 must not be overwritten. Publishing version 2 remains a
manual protected-development action. This implementation does not publish
artifacts, create a release tag or change production deployments.

## Follow-up: restore standalone Run (2026-09-22)

Projects also need a standalone engine with Camunda Webapps. `distro/run-4`
therefore builds a Boot 4 Run ZIP/TAR.GZ from the retained Run, security and
Invoice sources. Only Boot 4 API adaptations are overridden; the Boot 3 source
line is retained. Security selects OAuth2 from the actual client registration repository bean,
after Boot has processed both property-based and programmatic registrations.
Run's internal modules and bundled Connect/LDAP/Spin XML dependencies do not
extend the public 46-coordinate Maven allowlist.

The distribution is built by the verification reactor and exercised after
extraction by `fork:camunda-run` on `ci-build`. Its local defaults bind to
loopback and use H2; project deployment requires explicit database and access
configuration. This adds no Docker image. See [BUILDING.md](BUILDING.md).

### Build selection for the transition release

Both `distro/run` (Boot 3) and `distro/run-4` (Boot 4) are supported standalone
archives in this release. `scripts/build-camunda-run.sh --boot 3|4` chooses the
reactor root; Boot 4 is the default. Each archive carries one dependency stack.
Both roots run in Maven verification and share the packaged acceptance suite,
with separate reports. Local binding/CORS defaults and POSIX launch behavior
are aligned. This does not expand the public Maven allowlist or change public Boot 3 starter
dependency versions; Run 3 has the distribution-only Tomcat override described above. Removing Boot 3 support requires a later release decision.
