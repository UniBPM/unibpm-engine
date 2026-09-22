# UniBPM module scope

## Supported Maven runtime artifacts

The authoritative ordered list is the 29 `runtime` entries in `ci/maven-publication-allowlist.txt`. It covers:

- Spring Boot 3 and Boot 4 core, REST, and Webapp starters;
- Spring Framework 6 and 7 engine integration and the process engine;
- BPMN, CMMN, DMN, and XML model APIs;
- JUEL, DMN, JUEL FEEL, and Scala FEEL;
- Commons logging, utilities, and typed values;
- Jakarta REST core;
- Jakarta Webapps through `camunda-webapp-jakarta:jar:classes` and the `camunda-webapp-webjar` required by the upstream Webapp starter; the primary WAR remains build-only;
- Spin core, Spin JSON/Jackson, and the Spin engine plugin.

## Supporting POMs

Fourteen parent/BOM POMs are published solely to make the runtime artifacts and supported BOM resolvable: `camunda-root`, `camunda-parent`, `camunda-database-settings`, `camunda-model-apis`, `camunda-commons-root`, `camunda-engine-dmn-root`, `camunda-engine-plugins`, `camunda-engine-rest-root`, `camunda-spin-root`, `camunda-bpm-spring-boot-starter-root`, `camunda-webapp-root`, `camunda-bom-root`, `camunda-bom`, and `camunda-bpm-spring-boot-4-starter-root`.

## Standalone Camunda BPM Run

`distro/run-4` builds the supported Boot 4 ZIP/TAR.GZ distribution. It includes
REST, Webapps, optional OAuth2, Invoice, Connect, LDAP and Spin JSON/Jakarta XML.
These components are supported within Run; their otherwise excluded Maven
coordinates are not public fork libraries. `distro/run` remains the retained
Boot 3 source baseline. See [BUILDING.md](BUILDING.md) for build/run commands.

## Kept in source, not published

Outside the Run distribution described above, Connect, CDI, Java EE/EJB, WildFly, WildFly 26, JBoss, standalone Tomcat distributions, Quarkus, legacy Boot 3 Run, official External Task clients, examples, QA projects, test utilities, legacy Javax REST/Webapps, Spin XML/all-formats, and Enterprise Edition artifacts remain in the repository. They may appear in an `-am` verification reactor as test dependencies or source donors. That does not confer support or permission to publish.

No module or source directory is removed for the first fork release. `scripts/compatibility/verify-no-module-removal.sh` enforces this against `upstream/7.24`.

## Verification roots

The supported build starts from the nine selectors in `ci/maven-verify-roots.txt` and runs `clean verify` with Java 17, the Maven 3.8.8 Wrapper, tests enabled, and the `Europe/Berlin` timezone. Maven may expand the reactor through `-am`; publication remains independently allowlisted.
