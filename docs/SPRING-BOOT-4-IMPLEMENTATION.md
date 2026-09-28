# Spring Boot 4 implementation evidence

Date: 2026-09-18. Source version: `7.24.0-unibpm.2`.
Branch: `feature/spring-boot-4-assessment`.
Base: local `development` at `ab65b56a680956f0bfcc141decbfd6ded055e812`.
The remote branch was not refreshed because the configured GitLab remote
requires unavailable HTTPS credentials. No GitHub account access was used.

This is historical evidence for the initial port. The subsequent Keycloak
extension increases the current publication to 44 coordinates (30 runtime);
see [its build and test instructions](../extensions/keycloak-spring-7/README.md).

## Implemented scope

- Added `camunda-engine-spring-7` and four separate Boot 4 starters for core,
  REST, Webapp core and packaged Webapps. Shared engine/starter sources remain
  the source of truth; overrides adapt relocated Boot APIs.
- Boot 4.0.8 / Framework 7.0.9, Java 17 and Jackson 2 compatibility. Existing
  Boot 3.5.5 / Framework 6.2.10 integration remains available.
- Updated the BOM, release version, allowlist, publication order, closure
  checks, dependency policy and CI to 29 runtime + 14 supporting coordinates.
- Added full application and minimal JDBC consumer tests. The full test covers
  Spin JSON persistence, rollback, REQUIRES_NEW, async jobs, task history,
  engine REST, health, Webapp HTML and cookie/CSRF-authenticated login.
- Added separate Boot 3/4 SBOM generation and a checked release-inventory merge.
  The license inventory includes CC0-1.0 declared by Micrometer dependencies
  HdrHistogram and LatencyUtils; existing labels remain required.
- Corrected Checkstyle invocation to actually check test sources, including
  uncommitted/untracked files. The three existing fork-modified Connect tests
  received formatting/Javadoc changes only. The narrow `*IT` naming exception
  preserves upstream names and Maven Failsafe discovery.

## Local verification

Java: Microsoft OpenJDK 17.0.20. Maven Wrapper: 3.8.8.
Tests used the fork artifacts built from this working tree; no artifact was
uploaded to an external repository.

| Check | Result |
| --- | --- |
| Spring 7 engine unit/integration-style tests | 75 tests, no failures/errors/skips |
| Boot 4 starter units and integration tests, including REST/Webapps | 333 unique test cases, no failures/errors/skips |
| Spring 6 and Boot 3 regression tests | 404 unique test cases, no failures/errors/skips |
| Isolated publication consumers | Full and minimal Boot 3/4 applications passed; 43 staged coordinates, separate empty Maven caches |
| Release SBOM and licenses | 235 components, all 29 fork runtime artifacts, exactly 18 approved license labels |
| Full Boot 4 application on PostgreSQL | Passed on PostgreSQL 16.9, fresh ephemeral database |
| Java Checkstyle | 24 fork-modified/new Java files, including tests; zero violations |
| Release-tool Python tests | 84 tests passed |
| Compatibility checks | Package, XML namespace, REST, database and retained-module checks passed |
| Dependency policy and publication manifest | Existing versions preserved; Boot 4 declarations match policy; 43 coordinates |

Unique cases are identified by `(classname, name)` in Surefire/Failsafe XML.
Counts use the individual `testcase` elements: Boot 4's context-cache suite XML
contains 24 cases while its `tests` attribute reports five child groups. All
404 unique cases in the selected Boot 3 modules also appear in the selected
Boot 4 modules, which add four cases (408 total).
The full application test was separately repeated against PostgreSQL; its
result is not counted as an additional unique case.

The frontend was built and the Jakarta Webapp classes and Webjar were packaged
before the application tests. These implementation-stage Webapp checks exercise
HTTP resources and login. The subsequent review adds a bounded browser scenario
covering login, Cockpit, task completion in Tasklist and Admin user listing.

Reproducible entry points:

```bash
# Full supported reactor, including the unchanged engine suite, for CI acceptance:
./scripts/verify-supported-scope.sh

# Targeted Boot 4 checks, after reactor dependencies have been built/installed:
./mvnw -pl :camunda-engine-spring-7,:camunda-bpm-spring-boot-starter-4,:camunda-bpm-spring-boot-starter-4-rest,:camunda-bpm-spring-boot-starter-4-webapp-core,:camunda-bpm-spring-boot-starter-4-webapp verify -Duser.timezone=Europe/Berlin

# Explicit Boot 3 IT regression check (its original parent does not bind Failsafe):
./mvnw -pl :camunda-bpm-spring-boot-starter,:camunda-bpm-spring-boot-starter-rest,:camunda-bpm-spring-boot-starter-webapp-core org.apache.maven.plugins:maven-failsafe-plugin:3.5.6:integration-test org.apache.maven.plugins:maven-failsafe-plugin:3.5.6:verify -Duser.timezone=Europe/Berlin

# Isolated publication consumers, SBOM and license checks:
./scripts/ci/generate-release-sbom.sh
./scripts/ci/verify-fork-java-style.sh
python3 -B -m unittest discover -s scripts/tests
```

## Remaining acceptance and publication

Subsequent checks covered the full supported reactor run, PostgreSQL,
negative controls, browser verification and dependency scanning.
`build/reports/verification-reactor.txt` now describes this
Boot 4 working tree: 57 successful modules and 22,011 test cases, with no test
failures/errors and 108 conditional skips. It replaces the historical report.
The review identified Tomcat dependency advisories. A subsequent focused fix
originally pinned Boot 4 Tomcat to 11.0.25. The 18 September scan reported
zero Boot 4 findings at that time; it predates the 23 September advisories.
Current Tomcat versions and refreshed verification results are recorded in
[Tomcat security evidence](research/spring-boot-4-tomcat-fix.json).
GitLab CI must still run the checks for the eventual reviewed commit.

The PostgreSQL check above proves startup and the tested operations against a
new database; it does not prove upgrading existing production data. The actual
UniBPM consumer repository, its security extensions, custom plugins, Jib image
and dev/stage deployment were not changed or tested here. Follow the
[consumer migration instructions](SPRING-BOOT-4-MIGRATION.md).

The changes are prepared for an MR; GitLab access is still required to refresh
the base and push the feature branch. This task has not externally published
version 2 or created a release tag.
Publication remains a separate protected-development release action.
