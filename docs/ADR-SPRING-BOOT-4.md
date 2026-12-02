# ADR for Spring Boot 4 integration

The first public release uses Spring Boot 4.1 and Spring Framework 7 for the
starters and Run. Earlier starter and Run modules are retired from this
product line. Consumers with an existing application migrate using the
[integration guide](INTEGRATION.md) and [starter migration guide](SPRING-BOOT-4-MIGRATION.md).

## Maven integration

`engine-spring/core-7` builds the Spring integration from the existing engine
source with the Jakarta transformer. The Boot 4 starters own their production
sources and tests. The port retains the original license headers. Its structure
was informed by the public [CIB seven PR #287](https://github.com/cibseven/cibseven/pull/287).

The platform uses Boot 4.1.3, Framework 7.0.11, Tomcat 11.0.29, HttpClient 5.6.5
and HttpCore 5.4.4. Engine REST and Spin JSON retain Jackson 2 compatibility.
The consumer BOM and application parent both supply the supported stack. The
parent sets Tomcat and HTTP version properties because inherited dependency
management takes precedence over a BOM imported by the application.

The Maven allowlist includes the opt-in Spring 7 Keycloak provider, Connect
core and the HTTP and SOAP providers, the Connect engine plugin and Spin Jakarta
XML. The core starter keeps Connect optional. The Spin XML POM supplies the
Jakarta Bind API and JAXB runtime for embedded Java consumers.
The [coordinate map](../ci/public-maven-coordinate-map.txt) defines the public
names. The test starter and Run assembly modules are build inputs.

## Compatibility and verification

The baseline is Camunda Platform 7.24.0. Java packages, BPMN and DMN namespaces,
REST contracts and the PostgreSQL and H2 schemas remain compatible with that
baseline. Compatibility checks compare relocated starter SQL fixtures and
Java packages with their original baseline sources.

Dependency declaration checks compare existing modules with the upstream
baseline and enforce the reviewed overrides. New integration modules must
match [the Boot 4 dependency policy](../ci/spring-boot-4-dependencies.json).
Fresh Maven applications verify the public POMs and runtime classpaths for
standalone Java, the Boot 4 BOM and the Boot 4 parent. PostgreSQL CI exercises
the engine and the Boot 4 application against PostgreSQL 16.

## Standalone Run

`distro/run-4` builds the ZIP and TAR.GZ archives. Its core, security and
Invoice modules own the sources adapted for Boot 4. The OAuth2 setup reads the
effective client registration repository after Boot has processed property-based
and programmatic registrations.

The packaged smoke matrix uses Java 17–27. GitHub Releases receives the exact
archives from the verification build with SHA-256 checksums and release notes.
[Build and launch guide](BUILDING.md).
