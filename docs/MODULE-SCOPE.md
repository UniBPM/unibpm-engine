# UniBPM module scope

## Supported Maven runtime artifacts

The [Maven allowlist](../ci/maven-publication-allowlist.txt) defines the reactor artifacts covered by the release. The [coordinate map](../ci/public-maven-coordinate-map.txt) defines their published Maven coordinates.

- Spring Boot 4 core, REST, and Webapp starters;
- Spring Framework 7 engine integration and the process engine;
- the patched MyBatis runtime pulled in by the engine;
- BPMN, CMMN, DMN, and XML model APIs;
- JUEL, DMN, JUEL FEEL, and Scala FEEL;
- Commons logging, utilities, and typed values;
- Jakarta REST core;
- Jakarta Webapps through the primary JAR `unibpm-engine-webapp-jakarta-classes` and the `unibpm-engine-webapp-webjar` required by the Webapp starter;
- Spin core, Spin JSON/Jackson, Spin Jakarta XML, and the Spin engine plugin;
- Connect core, HTTP and SOAP providers, and the optional Connect engine plugin;
- the Spring 7 Keycloak identity provider (explicit opt-in; not bundled in Run).

## Supporting POMs

Both Maven registries publish the same two consumer BOMs and Boot 4 application parent. The internal GitLab Registry also publishes the build POMs listed in the [Maven allowlist](../ci/maven-publication-allowlist.txt).

## Standalone UniBPM Engine Run

`distro/run-4` builds ZIP and TAR.GZ archives with REST, Webapps, optional
OAuth2, Invoice, Connect, LDAP, Spin JSON and Spin Jakarta XML. CI exercises
the same archives that go to GitHub Releases. [Build and launch guide](BUILDING.md).

## Kept in source, not published

CDI, Java EE/EJB, External Task clients, examples, QA projects, test utilities, legacy Javax REST/Webapps, the legacy Javax Spin XML and Spin all-formats bundles, and Enterprise Edition artifacts remain in the repository. They may appear in an `-am` verification reactor as test dependencies or source donors. Maven publication follows the release allowlist.

The source and build omit Quarkus, WildFly, JBoss and standalone Tomcat, including standalone REST WAR variants and their dedicated build profiles. The REST classes remain available to embedded consumers. External Task Client integration tests start embedded Tomcat with a test servlet descriptor. Use the packaged Run smoke test for end-to-end webapp verification. `scripts/compatibility/verify-no-module-removal.sh` checks the remaining modules against `upstream/7.24`.

## СУБД

PostgreSQL — основная СУБД. H2 используется для тестов, демонстрации и
локального запуска Run. Из движка, SQL-дистрибутива и тестовых профилей
удалены Oracle Database, IBM Db2, Microsoft SQL Server, MySQL и MariaDB.

## Verification roots

The supported build starts from the selectors in `ci/maven-verify-roots.txt` and runs `clean verify` with Java 17, the Maven 3.8.8 Wrapper, tests enabled, and the `Europe/Berlin` timezone. The External Task Client runs its integration suite on embedded Tomcat. Maven may expand the reactor through `-am`. The release allowlist defines the artifacts eligible for publication.
