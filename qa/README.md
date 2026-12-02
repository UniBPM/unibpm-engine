# Integration tests

Use the Maven Wrapper from the repository root on JDK 17.

- `./scripts/verify-supported-scope.sh` runs the supported Maven reactor, including tests for Spring Boot and External Task Client.
- `./mvnw -pl :camunda-external-task-client -am verify` runs the Java client tests against embedded Tomcat. The test process application uses the second process engine.
- `./scripts/build-camunda-run.sh --boot 4` builds Run. Use the [Run smoke tests](../docs/BUILDING.md) to exercise REST, Cockpit, Tasklist and Admin.
- `./scripts/ci/run-postgresql16-upgrade.sh` verifies migration against a disposable PostgreSQL 16 instance. Set `PGHOST`, `PGPORT`, `PGUSER` and `PGDATABASE` for the test instance before running it.

The shared Webapp suite is used by the Run and Spring Boot integration test modules.
