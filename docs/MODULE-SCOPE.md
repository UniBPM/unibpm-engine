# UniBPM module scope

## Supported Maven runtime artifacts

The authoritative ordered list is the 31 `runtime` entries in `ci/maven-publication-allowlist.txt`. It covers:

- Spring Boot 3 and Boot 4 core, REST, and Webapp starters;
- Spring Framework 6 and 7 engine integration and the process engine;
- the patched MyBatis runtime pulled in by the engine;
- BPMN, CMMN, DMN, and XML model APIs;
- JUEL, DMN, JUEL FEEL, and Scala FEEL;
- Commons logging, utilities, and typed values;
- Jakarta REST core;
- Jakarta Webapps through `camunda-webapp-jakarta:jar:classes` and the `camunda-webapp-webjar` required by the upstream Webapp starter; the primary WAR remains build-only;
- Spin core, Spin JSON/Jackson, and the Spin engine plugin;
- the Spring 7 Keycloak identity provider (explicit opt-in; not bundled in Run).

## Supporting POMs

Sixteen parent/BOM POMs are published solely to make the runtime artifacts and supported BOM resolvable: `camunda-root`, `camunda-parent`, `camunda-database-settings`, `camunda-model-apis`, `camunda-commons-root`, `camunda-engine-dmn-root`, `camunda-engine-plugins`, `camunda-engine-rest-root`, `camunda-spin-root`, `camunda-bpm-spring-boot-starter-root`, `camunda-webapp-root`, `camunda-bom-root`, `camunda-bom`, `camunda-bpm-spring-boot-4-starter-root`, `camunda-bom-spring-boot-4`, and `camunda-spring-boot-4-parent`.

## Standalone Camunda BPM Run

`distro/run` and `distro/run-4` build the supported Boot 3 and Boot 4 ZIP/TAR.GZ
distributions. Boot 4 is the default; `--boot 3` selects the compatibility line.
Both include REST, Webapps, optional OAuth2, Invoice, Connect, LDAP and Spin
JSON/XML (all-formats in Boot 3, separate JSON/Jakarta XML modules in Boot 4).
These components are supported within Run; their otherwise excluded Maven
coordinates are not public fork libraries. Both variants are built and
exercised in CI. See [BUILDING.md](BUILDING.md) for build/run commands.

## Kept in source, not published

Outside the Run distribution described above, Connect, CDI, Java EE/EJB, External Task clients, examples, QA projects, test utilities, legacy Javax REST/Webapps, Spin XML/all-formats, and Enterprise Edition artifacts remain in the repository. They may appear in an `-am` verification reactor as test dependencies or source donors. Maven publication follows the release allowlist.

The source and build omit Quarkus, WildFly, JBoss and standalone Tomcat, including standalone REST WAR variants and their dedicated build profiles. The REST classes remain available to embedded consumers. External Task Client integration tests start embedded Tomcat with a test servlet descriptor. Use the packaged Run smoke test for end-to-end webapp verification. `scripts/compatibility/verify-no-module-removal.sh` checks the remaining modules against `upstream/7.24`.

## СУБД

PostgreSQL — основная СУБД. H2 используется для тестов, демонстрации и
локального запуска Run. Поддержка редакций Postgres Pro требует отдельных
интеграционных испытаний. Из движка, SQL-дистрибутива и тестовых профилей
удалены Oracle Database, IBM Db2, Microsoft SQL Server, MySQL и MariaDB.

## Verification roots

The supported build starts from the selectors in `ci/maven-verify-roots.txt` and runs `clean verify` with Java 17, the Maven 3.8.8 Wrapper, tests enabled, and the `Europe/Berlin` timezone. The External Task Client runs its integration suite on embedded Tomcat. Maven may expand the reactor through `-am`. The release allowlist defines the artifacts eligible for publication.
